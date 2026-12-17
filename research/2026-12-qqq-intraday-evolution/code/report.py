import pickle, json, numpy as np, pandas as pd
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt, matplotlib.dates as mdates
import engine
from engine import *

M = load(); D = M["D"]
P = pickle.load(open("results/final_pop.pkl", "rb")); CUT = P["cut"]
IS, OOS, ALL = slice(0, CUT), slice(CUT, D), slice(0, D)
days = pd.to_datetime(M["days"]); rf = M["rf"]
log = json.load(open("results/ga_log.json"))

def run(fam, g, cost=0.0001):
    engine.COST = cost
    eq, tr = simulate(M, fam, g, record_trades=True)
    engine.COST = 0.0001
    return eq, tr

def trade_stats(tr, sl):
    r = np.array([t[5] for t in tr if sl.start <= t[0] < sl.stop])
    if len(r) == 0: return {}
    w, l_ = r[r > 0], r[r <= 0]
    t = r.mean() / (r.std(ddof=1) / np.sqrt(len(r))) if len(r) > 1 else np.nan
    mins = sum((t_[2] - t_[1]) * 5 for t_ in tr if sl.start <= t_[0] < sl.stop)
    sess = sum(M["nb"][sl]) * 5
    return dict(trades=len(r), hit=float((r > 0).mean()), avg_win=float(w.mean()) if len(w) else 0, avg_loss=float(l_.mean()) if len(l_) else 0,
                pf=float(w.sum() / -l_.sum()) if l_.sum() < 0 else np.inf, worst=float(r.min()), mean=float(r.mean()), t=float(t),
                time_in_mkt=mins / sess)

# ---------------- benchmarks
I = M["ind"]; first = M["first"]
dcl = pd.read_pickle("data/qqq_daily.pkl").set_index("date").c
close = np.array([dcl[d] for d in M["days"]])
p0 = I["o"][first[0]] * (1 + 0.0001)
sh = np.floor(START / p0 * 1e6) / 1e6
bh = START - sh * p0 + sh * close                     # QQQ buy & hold (price return)

rows = []; curves = {}
final = P["final"]
for p in final:
    eq, tr = run(p["fam"], p["g"])
    curves[p["id"]] = eq
    mi, mo, ma = metrics(eq, rf, IS), metrics(eq, rf, OOS), metrics(eq, rf, ALL)
    cs = {f"total_{bp}bp": run(p["fam"], p["g"], bp / 1e4)[0][-1] / START - 1 for bp in (0, 1, 2, 5)}
    rows.append(dict(id=p["id"], family=FAMILY_NAMES[p["fam"]], born_gen=p["born"], parents="+".join(p["parents"]), rule=describe(p["fam"], p["g"]),
                     IS_sharpe=mi["sharpe"], IS_total=mi["total"], IS_ann=mi["ann"], IS_maxdd=mi["maxdd"], IS_sortino=mi["sortino"],
                     OOS_sharpe=mo["sharpe"], OOS_total=mo["total"], OOS_ann=mo["ann"], OOS_maxdd=mo["maxdd"],
                     ALL_total=ma["total"], ALL_ann=ma["ann"], ALL_maxdd=ma["maxdd"], ALL_vol=ma["vol"],
                     **{f"IS_{k}": v for k, v in trade_stats(tr, IS).items()}, **{f"OOS_{k}": v for k, v in trade_stats(tr, OOS).items()}, **cs))
bm = dict(id="QQQ B&H", family="Benchmark: QQQ buy & hold (price return)")
for nm, sl in (("IS", IS), ("OOS", OOS), ("ALL", ALL)):
    m = metrics(bh, rf, sl); bm.update({f"{nm}_sharpe": m["sharpe"], f"{nm}_total": m["total"], f"{nm}_ann": m["ann"], f"{nm}_maxdd": m["maxdd"]})
res = pd.DataFrame(rows).sort_values("IS_sharpe", ascending=False)
res.to_csv("results/final_population_metrics.csv", index=False)

# ---------------- best variant per family over the whole search (by IS Sharpe)
fam_best = []
seen = {}
for fam, g, fit in P["archive"]:
    if fam not in seen or fit > seen[fam][1]: seen[fam] = (g, fit)
for fam in FAMILIES:
    g, fit = seen[fam]; eq, tr = run(fam, g)
    mi, mo = metrics(eq, rf, IS), metrics(eq, rf, OOS)
    fam_best.append(dict(family=FAMILY_NAMES[fam], IS_sharpe=mi["sharpe"], IS_total=mi["total"], OOS_sharpe=mo["sharpe"], OOS_total=mo["total"],
                         IS_trades=trade_stats(tr, IS).get("trades", 0), rule=describe(fam, g)))
    curves["best_" + fam] = eq
fam_best = pd.DataFrame(fam_best).sort_values("IS_sharpe", ascending=False)
fam_best.to_csv("results/best_per_family.csv", index=False)
pickle.dump(dict(curves=curves, bh=bh, days=M["days"], cut=CUT), open("results/curves.pkl", "wb"))

# ---------------- generation table
gen_rows = []
for G in log["generations"]:
    s = [r["is_sharpe"] for r in G["population"]]; o = [r["oos_sharpe"] for r in G["population"]]
    fams = sorted({r["fam"] for r in G["population"]})
    gen_rows.append(dict(gen=G["gen"], best_IS=max(s), median_IS=float(np.median(s)), worst_IS=min(s), best_OOS_of_IS_leader=G["population"][0]["oos_sharpe"],
                         median_OOS=float(np.median(o)), families=len(fams), variants=G["evals_so_far"],
                         deaths=sum(e.startswith("death") for e in G["events"]), refactors=sum(e.startswith("refactor") for e in G["events"])))
gens = pd.DataFrame(gen_rows); gens.to_csv("results/generations.csv", index=False)

# ---------------- chart 1: % return of each final strategy, in-sample shaded
SER = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
TXT, TXT2, GRID = "#191919", "#666666", "#e6e6e6"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10, "axes.edgecolor": GRID, "axes.labelcolor": TXT2,
                     "xtick.color": TXT2, "ytick.color": TXT2, "axes.titlecolor": TXT})
fig, ax = plt.subplots(figsize=(13, 7.2), dpi=160)
ax.axvspan(days[0], days[CUT - 1], color="#eef3fb", zorder=0)
ax.text(days[CUT // 2], 0.985, "IN-SAMPLE  (fitness: Sharpe)", transform=ax.get_xaxis_transform(), ha="center", va="top", color=TXT2, fontsize=10, fontweight="bold")
ax.text(days[CUT + (D - CUT) // 2], 0.985, "OUT-OF-SAMPLE", transform=ax.get_xaxis_transform(), ha="center", va="top", color=TXT2, fontsize=10, fontweight="bold")
ax.axhline(0, color="#bbbbbb", lw=1, zorder=1)
ax.plot(days, (bh / START - 1) * 100, color="#9a9a9a", lw=1.6, ls=(0, (4, 3)), zorder=2, label=f"QQQ buy & hold  (IS Sharpe {bm['IS_sharpe']:.2f} | OOS {bm['OOS_sharpe']:.2f})")
for i, r in enumerate(res.itertuples()):
    eq = curves[r.id]
    ax.plot(days, (eq / START - 1) * 100, color=SER[i], lw=2 if i == 0 else 1.5, zorder=3 + (8 - i),
            label=f"#{i+1} {r.id}  IS Sharpe {r.IS_sharpe:.2f} | OOS {r.OOS_sharpe:+.2f}   ({r.ALL_total:+.0%} total)")
ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:+.0f}%"))
ax.grid(axis="y", color=GRID, lw=0.8); ax.set_axisbelow(True)
for s in ("top", "right"): ax.spines[s].set_visible(False)
ax.xaxis.set_major_locator(mdates.YearLocator()); ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
ax.set_xlim(days[0], days[-1]); ax.set_ylabel("Cumulative return on $5.00 start (1 bp/side costs)")
ax.set_title("QQQ intraday long-only strategies after 8 generations — cumulative % return", loc="left", fontsize=14, fontweight="bold", pad=24)
ax.text(0, 1.015, f"Final population ranked by in-sample Sharpe. In-sample {M['days'][0]} → {M['days'][CUT-1]} (shaded), out-of-sample {M['days'][CUT]} → {M['days'][-1]}. "
        f"{log['meta']['variants_evaluated']} variants evaluated.", transform=ax.transAxes, color=TXT2, fontsize=9)
ax.legend(loc="upper left", bbox_to_anchor=(0.005, 0.94), frameon=False, fontsize=8.6, labelcolor=TXT)
fig.tight_layout(); fig.savefig("results/strategy_returns.png"); plt.close(fig)

# ---------------- chart 2: best variant per family (diversity view), same shading
fig, ax = plt.subplots(figsize=(13, 6.4), dpi=160)
ax.axvspan(days[0], days[CUT - 1], color="#eef3fb", zorder=0)
ax.text(days[CUT // 2], 0.985, "IN-SAMPLE", transform=ax.get_xaxis_transform(), ha="center", va="top", color=TXT2, fontsize=10, fontweight="bold")
ax.text(days[CUT + (D - CUT) // 2], 0.985, "OUT-OF-SAMPLE", transform=ax.get_xaxis_transform(), ha="center", va="top", color=TXT2, fontsize=10, fontweight="bold")
ax.axhline(0, color="#bbbbbb", lw=1)
ax.plot(days, (bh / START - 1) * 100, color="#9a9a9a", lw=1.6, ls=(0, (4, 3)), label="QQQ buy & hold")
inv = {v: k for k, v in FAMILY_NAMES.items()}
for i, r in enumerate(fam_best.itertuples()):
    eq = curves["best_" + inv[r.family]]
    ax.plot(days, (eq / START - 1) * 100, color=SER[i], lw=1.6, label=f"{r.family}  IS Sharpe {r.IS_sharpe:.2f} | OOS {r.OOS_sharpe:+.2f}")
ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:+.0f}%"))
ax.grid(axis="y", color=GRID, lw=0.8); ax.set_axisbelow(True)
for s in ("top", "right"): ax.spines[s].set_visible(False)
ax.xaxis.set_major_locator(mdates.YearLocator()); ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
ax.set_xlim(days[0], days[-1]); ax.set_ylabel("Cumulative return on $5.00 start")
ax.set_title("Best variant found for each of the 8 starting strategy families", loc="left", fontsize=14, fontweight="bold", pad=12)
ax.legend(loc="upper left", bbox_to_anchor=(0.005, 0.94), frameon=False, fontsize=8.6)
fig.tight_layout(); fig.savefig("results/best_per_family_returns.png"); plt.close(fig)

# ---------------- chart 3: Sharpe by generation (two panels, shared scale - no dual axis)
fig, ax = plt.subplots(figsize=(10, 4.6), dpi=160)
ax.plot(gens.gen, gens.best_IS, color=SER[0], lw=2, marker="o", ms=6, label="Best in-sample Sharpe")
ax.plot(gens.gen, gens.median_IS, color=SER[0], lw=1.5, ls=(0, (3, 2)), marker="o", ms=5, label="Median in-sample Sharpe")
ax.plot(gens.gen, gens.best_OOS_of_IS_leader, color=SER[1], lw=2, marker="s", ms=6, label="Out-of-sample Sharpe of the in-sample leader")
ax.plot(gens.gen, gens.median_OOS, color=SER[1], lw=1.5, ls=(0, (3, 2)), marker="s", ms=5, label="Median out-of-sample Sharpe")
ax.axhline(0, color="#bbbbbb", lw=1); ax.grid(axis="y", color=GRID); ax.set_axisbelow(True)
for s in ("top", "right"): ax.spines[s].set_visible(False)
ax.set_xlabel("Generation"); ax.set_ylabel("Annualized Sharpe (excess of T-bills)")
ax.set_title("Fitness by generation: in-sample gains did not carry out of sample", loc="left", fontsize=12, fontweight="bold")
ax.legend(frameon=False, fontsize=8.5, loc="lower right")
fig.tight_layout(); fig.savefig("results/generations.png"); plt.close(fig)

pd.set_option("display.width", 250); pd.set_option("display.max_colwidth", 200)
print(res[["id", "born_gen", "IS_sharpe", "IS_total", "IS_maxdd", "IS_trades", "IS_hit", "IS_t", "OOS_sharpe", "OOS_total", "OOS_maxdd", "OOS_trades", "ALL_total", "total_0bp", "total_2bp", "total_5bp", "IS_time_in_mkt"]].round(3).to_string())
print(); print(bm)
print(); print(fam_best[["family", "IS_sharpe", "IS_total", "OOS_sharpe", "OOS_total", "IS_trades"]].round(3).to_string())
print(); print(gens.round(2).to_string())
print();
for r in res.itertuples(): print(r.id, "|", r.rule)
print()
for r in fam_best.itertuples(): print(r.family, "|", r.rule)
