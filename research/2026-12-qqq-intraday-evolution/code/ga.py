"""8-generation evolutionary search over IRRM QQQ intraday long-only rule sets.

Each generation:
  1. LEARN    - score every gene value seen so far (archive of all evaluated variants) by its mean
                in-sample Sharpe rank; mutations then favour values that have worked.
  2. REFACTOR - every living strategy tries K_REFINE mutations; it adopts the best one if that raises
                its in-sample Sharpe by at least MIN_GAIN.
  3. SELECT   - rank by in-sample Sharpe. Deaths: the bottom 2, plus any with Sharpe < 0 or
                in-sample max drawdown worse than -30%. The top 2 (elite) never die.
  4. REPLACE  - each dead slot is filled at once by the best of K_CHILD children bred from the current
                leaders (top 3 survivors): mutation of a leader, or crossover (entry rule from one leader,
                filters/exits mixed with another leader of the same or different family).
Fitness uses in-sample days only (first 70%). Out-of-sample days are never looked at by the search.
"""
import json, random, copy, time, sys
import numpy as np
from engine import *

SEED = 20261217
random.seed(SEED); np.random.seed(SEED)
GENS = 8
K_REFINE = 16
K_CHILD = 32
MIN_GAIN = 0.02
MIN_TRADES_IS = 40
DD_LIMIT = -0.30

M = load()
D = M["D"]; CUT = int(round(D * 0.7))
IS, OOS = slice(0, CUT), slice(CUT, D)
ARCHIVE = []  # (fam, genes, is_sharpe)
N_EVALS = 0
_cache = {}

def key(fam, g): return fam + json.dumps(g, sort_keys=True, default=str)

def evaluate(fam, g):
    global N_EVALS
    k = key(fam, g)
    if k in _cache: return _cache[k]
    N_EVALS += 1
    eq, trd = simulate(M, fam, g, record_trades=True)
    n_is = sum(1 for t in trd if t[0] < CUT)
    mi = metrics(eq, M["rf"], IS); mo = metrics(eq, M["rf"], OOS)
    fit = mi["sharpe"] if n_is >= MIN_TRADES_IS else -5 + n_is / 100
    dr = eq / np.r_[START, eq[:-1]] - 1
    r = dict(fit=fit, n_is=n_is, n_oos=len(trd) - n_is, IS=mi, OOS=mo, dr_is=dr[IS])
    _cache[k] = r
    ARCHIVE.append((fam, copy.deepcopy(g), fit))
    return r

def space(fam):
    s = dict(SHARED); s.update(SPECIFIC[fam]); return s

def learned_weights(fam, gene, values):
    """Mean fitness-rank of each value of `gene` across the archive (same family for specific genes)."""
    rows = [(f, g, fit) for f, g, fit in ARCHIVE if gene in g and (gene in SHARED or f == fam)]
    if len(rows) < 20: return np.ones(len(values)) / len(values)
    fits = np.array([r[2] for r in rows]); ranks = fits.argsort().argsort() / (len(fits) - 1)
    sc = []
    for v in values:
        m = [ranks[i] for i, r in enumerate(rows) if r[1][gene] == v]
        sc.append(np.mean(m) if len(m) >= 3 else 0.5)
    w = np.exp(np.array(sc) * 4.0); return w / w.sum()

def mutate(fam, g, n=None):
    g = copy.deepcopy(g); sp = space(fam)
    genes = random.sample(list(sp), n or random.choice([1, 1, 2, 2, 3]))
    for gene in genes:
        vals = sp[gene]; cur = vals.index(g[gene]) if g[gene] in vals else 0
        r = random.random()
        if r < 0.45 and len(vals) > 1:   # local step
            j = min(max(cur + random.choice([-2, -1, 1, 2]), 0), len(vals) - 1)
        elif r < 0.85:                    # learned preference
            j = np.random.choice(len(vals), p=learned_weights(fam, gene, vals))
        else:                             # pure exploration
            j = random.randrange(len(vals))
        g[gene] = vals[j]
    return g

CLONE_CORR = 0.95
def is_clone(r, others):
    a = r["dr_is"]
    if a.std() == 0: return False
    for q in others:
        b = q["r"]["dr_is"]
        if b.std() > 0 and np.corrcoef(a, b)[0, 1] >= CLONE_CORR: return True
    return False

def graft(leader, fam_new):
    """New strategy: a different family's entry rule (seed parameters), carrying the leader's
    filters, entry window and exits."""
    child = copy.deepcopy(SEEDS[fam_new])
    for gene in SHARED: child[gene] = leader["g"][gene]
    return fam_new, child

def crossover(fa, ga, fb, gb):
    child = copy.deepcopy(ga)
    for gene in SHARED:
        if random.random() < 0.5: child[gene] = gb[gene]
    if fa == fb:
        for gene in SPECIFIC[fa]:
            if random.random() < 0.5: child[gene] = gb[gene]
    return fa, child

# ---------------------------------------------------------------- run
uid = 0
def new_id():
    global uid; uid += 1; return f"S{uid:02d}"

pop = []
for fam, g in SEEDS.items():
    pop.append(dict(id=new_id(), fam=fam, g=copy.deepcopy(g), born=0, parents=["seed"], r=evaluate(fam, g), history=[]))

log = dict(meta=dict(seed=SEED, gens=GENS, K_REFINE=K_REFINE, K_CHILD=K_CHILD, MIN_GAIN=MIN_GAIN, MIN_TRADES_IS=MIN_TRADES_IS,
                     DD_LIMIT=DD_LIMIT, IS=[M["days"][0], M["days"][CUT - 1]], OOS=[M["days"][CUT], M["days"][-1]], cost_bp=1,
                     start_balance=START, cap=CAP), generations=[])

def snapshot(gen, events):
    rows = []
    for p in sorted(pop, key=lambda p: -p["r"]["fit"]):
        rows.append(dict(id=p["id"], fam=p["fam"], born=p["born"], parents=p["parents"], genes=p["g"], desc=describe(p["fam"], p["g"]),
                         is_sharpe=p["r"]["IS"]["sharpe"], is_total=p["r"]["IS"]["total"], is_dd=p["r"]["IS"]["maxdd"],
                         oos_sharpe=p["r"]["OOS"]["sharpe"], oos_total=p["r"]["OOS"]["total"], n_is=p["r"]["n_is"], n_oos=p["r"]["n_oos"]))
    log["generations"].append(dict(gen=gen, evals_so_far=N_EVALS, events=events, population=rows))
    print(f"\n=== generation {gen}  (variants evaluated so far: {N_EVALS})")
    for e in events: print("   ", e)
    for r in rows:
        print(f"  {r['id']} {r['fam']:8s} IS Sharpe {r['is_sharpe']:+.2f} tot {r['is_total']:+7.1%} dd {r['is_dd']:6.1%} n={r['n_is']:4d} | OOS Sharpe {r['oos_sharpe']:+.2f} tot {r['oos_total']:+6.1%}")

snapshot(0, ["8 seed strategies, one per family"])

for gen in range(1, GENS + 1):
    ev = []
    # 2. refactor
    for p in pop:
        best_g, best_r = None, p["r"]
        for _ in range(K_REFINE):
            cg = mutate(p["fam"], p["g"]); cr = evaluate(p["fam"], cg)
            if cr["fit"] > best_r["fit"] and not is_clone(cr, [q for q in pop if q is not p]): best_g, best_r = cg, cr
        if best_g is not None and best_r["fit"] >= p["r"]["fit"] + MIN_GAIN:
            changed = [k for k in best_g if best_g[k] != p["g"][k]]
            ev.append(f"refactor {p['id']} ({p['fam']}): IS Sharpe {p['r']['fit']:+.2f} -> {best_r['fit']:+.2f} by changing {', '.join(f'{k}={best_g[k]}' for k in changed)}")
            p["history"].append(dict(gen=gen, changed={k: best_g[k] for k in changed}, before=p["r"]["fit"], after=best_r["fit"]))
            p["g"], p["r"] = best_g, best_r
    # 3. select
    pop.sort(key=lambda p: -p["r"]["fit"])
    dead = []
    for rank, p in enumerate(pop):
        if rank < 2: continue
        why = []
        if rank >= len(pop) - 2: why.append("bottom 2")
        if p["r"]["fit"] < 0: why.append("Sharpe<0")
        if p["r"]["IS"]["maxdd"] < DD_LIMIT: why.append("drawdown>30%")
        if why: dead.append((p, why))
    for p, why in dead:
        ev.append(f"death {p['id']} ({p['fam']}, IS Sharpe {p['r']['fit']:+.2f}): {', '.join(why)}")
    survivors = [p for p in pop if p not in [d[0] for d in dead]]
    leaders = survivors[:3]
    # 4. replace immediately, one at a time (a new child can become a leader for the next replacement)
    for p, why in dead:
        best = None
        for _ in range(K_CHILD):
            u = random.random()
            if u < 0.25:
                par = random.choice(leaders); fam, cg = graft(par, random.choice([f for f in FAMILIES if f != par["fam"]]))
                if random.random() < 0.7: cg = mutate(fam, cg, random.choice([1, 2]))
                parents = [par["id"] + "(graft)"]
            elif u < 0.65 or len(leaders) < 2:
                par = random.choice(leaders); fam = par["fam"]; cg = mutate(fam, par["g"], random.choice([1, 2, 3])); parents = [par["id"]]
            else:
                a, b = random.sample(leaders, 2); fam, cg = crossover(a["fam"], a["g"], b["fam"], b["g"])
                if random.random() < 0.5: cg = mutate(fam, cg, 1)
                parents = [a["id"], b["id"]]
            if key(fam, cg) in [key(q["fam"], q["g"]) for q in survivors]: continue  # no clones
            cr = evaluate(fam, cg)
            if is_clone(cr, survivors): continue
            if best is None or cr["fit"] > best[2]["fit"]: best = (fam, cg, cr, parents)
        if best is None:  # every candidate was a clone: fall back to an unconstrained graft search
            for _ in range(K_CHILD):
                par = random.choice(leaders); fam, cg = graft(par, random.choice(FAMILIES)); cg = mutate(fam, cg, 2)
                cr = evaluate(fam, cg)
                if is_clone(cr, survivors): continue
                if best is None or cr["fit"] > best[2]["fit"]: best = (fam, cg, cr, [par["id"] + "(graft)"])
        child = dict(id=new_id(), fam=best[0], g=best[1], born=gen, parents=best[3], r=best[2], history=[])
        ev.append(f"birth {child['id']} ({child['fam']}) from {'+'.join(best[3])}: IS Sharpe {child['r']['fit']:+.2f}")
        survivors.append(child)
        survivors.sort(key=lambda p: -p["r"]["fit"]); leaders = survivors[:3]
    pop = survivors
    snapshot(gen, ev)

log["meta"]["variants_evaluated"] = N_EVALS
for gg in log["generations"]: pass
json.dump(log, open("results/ga_log.json", "w"), indent=1, default=str)
import pickle
pickle.dump(dict(final=[dict(id=p["id"], fam=p["fam"], g=p["g"], born=p["born"], parents=p["parents"], history=p["history"]) for p in pop],
                 seeds=SEEDS, cut=CUT, archive=ARCHIVE), open("results/final_pop.pkl", "wb"))
# learned gene preferences (final)
prefs = {}
for gene, vals in SHARED.items():
    w = learned_weights("orb", gene, vals); prefs[gene] = {str(v): round(float(x), 3) for v, x in zip(vals, w)}
json.dump(prefs, open("results/learned_shared_gene_prefs.json", "w"), indent=1)
print("\nvariants evaluated:", N_EVALS)
