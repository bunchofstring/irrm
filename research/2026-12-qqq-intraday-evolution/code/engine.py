"""IRRM QQQ intraday backtest engine (long-only, shares, 5-minute bars).

Conventions (IRRM backtest conventions v2, with the departures listed in DEPARTURES):
- Decision at the close of 5-min bar i uses only completed bars; fill at open of bar i+1.
- Cost c = 1 bp per side (buy at px*(1+c), sell at px*(1-c)).
- Sizing: amount = min(balance, $100), shares rounded down to 6 decimals. Start $5.00.
- Stops: fill on first bar whose low <= trigger, at trigger (or the bar's open if it gapped below).
  If a stop and a target are both touched in one bar, the stop is assumed first (conservative).
- End of day: any open position is sold at the open of the 12:50 PT bar (09:50 on half days).
  No new entries from that bar onward. Nothing is held overnight.
- Daily equity = balance (always flat at the close). Daily return links geometrically.
- Sharpe = mean(daily excess return)/std * sqrt(252), risk-free = 3-month T-bill / 252.
"""
import numpy as np, pandas as pd, os

HERE = os.path.dirname(os.path.abspath(__file__))
COST = 0.0001
START = 5.00
CAP = 100.00

DEPARTURES = [
    "Checks every 5 minutes on 5-minute bars (IRRM live checks every 4 minutes on 1-minute data); stops are tested on 5-minute highs/lows.",
    "Fill = open of the next 5-minute bar after the signal bar (equivalent to the next 1-minute open).",
    "Peak price for trailing stops is updated with each completed bar's close, not the live bid.",
    "Dividends are ignored: no position is ever held at a close, so none are earned.",
]

# ---------------------------------------------------------------- data
def load():
    b = pd.read_pickle(f"{HERE}/data/qqq5.pkl").reset_index(drop=True)
    dd = pd.read_pickle(f"{HERE}/data/qqq_daily.pkl").sort_values("date").reset_index(drop=True)
    tb = pd.read_csv(f"{HERE}/data/tbill.csv" if os.path.exists(f"{HERE}/data/tbill.csv") else f"{HERE}/tbill.csv")
    days = np.array(sorted(b.date.unique()))
    D = len(days)
    o, h, l, c = (b[k].to_numpy(float) for k in "ohlc")
    tmin = b.t.astype(int).to_numpy()
    tmin = (tmin // 100) * 60 + tmin % 100 - 390  # minutes after 06:30 PT
    dix = pd.Series(np.arange(D), index=days)[b.date].to_numpy()
    first = np.r_[0, np.flatnonzero(np.diff(dix)) + 1]
    last = np.r_[first[1:] - 1, len(b) - 1]
    nb = last - first + 1
    # end-of-day liquidation bar: 12:50 (full day, minute 380) or 09:50 (half day, minute 200)
    eod = np.where(nb >= 78, first + 76, first + 40)

    # ------------------ continuous 5-min indicators (span sessions, as irrm-indicators defines)
    def ema(x, n):
        a = 2 / (n + 1); out = np.empty_like(x); out[0] = x[0]
        for i in range(1, len(x)): out[i] = out[i - 1] + a * (x[i] - out[i - 1])
        return out
    def rsi(x, n):
        d = np.diff(x, prepend=x[0]); g = np.clip(d, 0, None); s = np.clip(-d, 0, None)
        ag = np.empty_like(x); al = np.empty_like(x)
        ag[:n + 1] = g[1:n + 1].mean(); al[:n + 1] = s[1:n + 1].mean()
        for i in range(n + 1, len(x)):
            ag[i] = (ag[i - 1] * (n - 1) + g[i]) / n; al[i] = (al[i - 1] * (n - 1) + s[i]) / n
        with np.errstate(divide="ignore", invalid="ignore"):
            r = 100 - 100 / (1 + ag / al)
        return np.where(al == 0, 100.0, r)
    pc = np.r_[c[0], c[:-1]]
    tr = np.maximum(h - l, np.maximum(abs(h - pc), abs(l - pc)))
    atr = pd.Series(tr).rolling(14, min_periods=1).mean().to_numpy()
    ind = dict(o=o, h=h, l=l, c=c, tmin=tmin, dix=dix, atr=atr)
    ema_cache = {}
    def EMA(n):
        if n not in ema_cache: ema_cache[n] = ema(c, n)
        return ema_cache[n]
    ind["EMA"] = EMA
    rsi_cache = {}
    def RSI(n):
        if n not in rsi_cache: rsi_cache[n] = rsi(c, n)
        return rsi_cache[n]
    ind["RSI"] = RSI
    m = EMA(12) - EMA(26); sig = ema(m, 9)
    ind["macd"], ind["macds"] = m, sig
    cs = pd.Series(c)
    bb = {}
    def BB(n):
        if n not in bb:
            mu = cs.rolling(n, min_periods=n).mean().to_numpy(); sd = cs.rolling(n, min_periods=n).std(ddof=0).to_numpy()
            bw = 2 * 2 * sd / mu
            bb[n] = (mu, sd, bw)
        return bb[n]
    ind["BB"] = BB
    bwr = {}
    def BWRANK(n, L):
        k = (n, L)
        if k not in bwr:
            bw = pd.Series(BB(n)[2]); bwr[k] = bw.rolling(L, min_periods=L).rank(pct=True).to_numpy()
        return bwr[k]
    ind["BWRANK"] = BWRANK
    # intraday session values
    dopen = o[first]
    ind["dopen_bar"] = dopen[dix]
    # running session high (through bar i, inclusive)
    sh = np.empty_like(h); sl = np.empty_like(l)
    for d in range(D):
        a, z = first[d], last[d] + 1
        sh[a:z] = np.maximum.accumulate(h[a:z]); sl[a:z] = np.minimum.accumulate(l[a:z])
    ind["sess_hi"], ind["sess_lo"] = sh, sl
    ind["bar_in_day"] = np.arange(len(b)) - first[dix]

    # ------------------ daily features known before today's open (official daily bars)
    dd = dd.set_index("date")
    dc = dd.c
    alld = list(dc.index)
    pos = {d: alld.index(d) for d in days}
    prev_close = np.array([dc.iloc[pos[d] - 1] for d in days])
    gap = dopen / prev_close - 1
    def sma_prev(n):
        s = dc.rolling(n).mean().shift(1)
        return np.array([s.iloc[pos[d]] for d in days])
    sma = {n: sma_prev(n) for n in (5, 10, 20, 50, 100, 200)}
    ret1 = dc.pct_change()
    vol20 = ret1.rolling(20).std().shift(1)
    vol20 = np.array([vol20.iloc[pos[d]] for d in days])
    # Wilder RSI2 on daily closes up to previous close
    x = dc.to_numpy(); dlt = np.diff(x, prepend=x[0]); g = np.clip(dlt, 0, None); s_ = np.clip(-dlt, 0, None)
    ag = np.zeros_like(x); al = np.zeros_like(x); ag[2] = g[1:3].mean(); al[2] = s_[1:3].mean()
    for i in range(3, len(x)): ag[i] = (ag[i - 1] + g[i]) / 2; al[i] = (al[i - 1] + s_[i]) / 2
    with np.errstate(divide="ignore", invalid="ignore"):
        r2 = np.where(al == 0, 100, 100 - 100 / (1 + ag / al))
    rsi2_prev = np.array([r2[pos[d] - 1] for d in days])
    prev_ret = np.array([ret1.iloc[pos[d] - 1] for d in days])
    low5 = dd.l.rolling(5).min().shift(1)
    low5 = np.array([low5.iloc[pos[d]] for d in days])
    daily = dict(prev_close=prev_close, gap=gap, sma=sma, vol20=vol20, rsi2_prev=rsi2_prev,
                 prev_ret=prev_ret, low5=low5, prev_sma_close=prev_close)
    # risk-free per day
    tbm = dict(zip(tb.month, tb["yield"]))
    rf = np.array([tbm[d[:7]] / 100 / 252 for d in days])
    return dict(days=days, D=D, first=first, last=last, eod=eod, nb=nb, ind=ind, daily=daily, rf=rf, N=len(b))


# ---------------------------------------------------------------- strategy genes
FAMILIES = ["orb", "dip", "macd", "rsi", "gapfill", "pmmom", "squeeze", "dailydip"]
FAMILY_NAMES = {
    "orb": "Opening-range breakout", "dip": "EMA-stretch dip buy", "macd": "MACD momentum",
    "rsi": "Short RSI bounce", "gapfill": "Gap-down fill", "pmmom": "Afternoon trend-follow",
    "squeeze": "Bollinger squeeze breakout", "dailydip": "Daily-oversold open-to-close",
}

SHARED = {  # gene: allowed values
    "trend": [0, 5, 10, 20, 50, 100, 200],          # prev close > SMA_n of daily closes (0 = off)
    "trend_dir": [1, -1],                            # 1: require above SMA, -1: require below
    "vmax": [None, 0.010, 0.013, 0.016, 0.020, 0.025],  # 20-day daily vol must be below
    "vmin": [None, 0.006, 0.008, 0.010, 0.012],      # ... and above
    "win_start": [0, 5, 10, 15, 30, 45, 60, 90, 120, 180, 240, 300],  # minutes after open
    "win_len": [30, 60, 90, 120, 180, 240, 300, 380],
    "stop_atr": [None, 0.5, 1.0, 1.5, 2.0, 3.0, 4.0, 6.0],
    "target_atr": [None, 1.0, 1.5, 2.0, 3.0, 4.0, 6.0, 8.0],
    "trail_pct": [None, 0.002, 0.003, 0.005, 0.0075, 0.01, 0.015, 0.02],
    "max_trades": [1, 2, 3],
    "gap_lo": [None, -0.02, -0.01, -0.005, 0.0],     # require opening gap >= gap_lo
    "gap_hi": [None, 0.0, 0.005, 0.01, 0.02],        # require opening gap <= gap_hi
    "rsi2_max": [None, 10, 20, 35, 50, 70, 90],       # previous-session daily RSI2 must be below
}

SPECIFIC = {
    "orb": {"or_bars": [1, 2, 3, 6, 12], "buf_atr": [0.0, 0.1, 0.25, 0.5], "exit_below_or": [0, 1]},
    "dip": {"ema_n": [10, 20, 50, 100], "k_atr": [1.0, 1.5, 2.0, 2.5, 3.0, 4.0], "rsi_max": [20, 25, 30, 35, 50, 100], "exit_at_ema": [0, 1]},
    "macd": {"macd_min": [None, 0.0], "above_ema": [0, 50, 200], "exit_cross": [0, 1]},
    "rsi": {"rsi_n": [2, 3, 5, 14], "lo": [5, 10, 15, 20, 25, 30], "hi": [50, 60, 70, 80, 90]},
    "gapfill": {"min_gap": [-0.003, -0.005, -0.0075, -0.01, -0.015, -0.02], "fill_frac": [0.25, 0.5, 0.75, 1.0], "confirm": [0, 1]},
    "pmmom": {"t_check": [120, 180, 210, 240, 270, 300, 330], "thr": [-0.01, -0.005, 0.0, 0.0025, 0.005, 0.01], "above_hi_frac": [None, 0.5, 0.75, 0.9]},
    "squeeze": {"bb_n": [10, 20, 40], "lookback": [50, 100, 200], "q": [0.1, 0.2, 0.3, 0.5], "exit_mid": [0, 1]},
    "dailydip": {"rule": ["rsi2", "down1", "low5"], "th": [5, 10, 15, 25, 35], "down_min": [-0.005, -0.01, -0.015, -0.02]},
}

SEEDS = {  # generation-0: eight deliberately different ideas
    "orb": dict(or_bars=6, buf_atr=0.1, exit_below_or=1, trend=0, trend_dir=1, vmax=None, vmin=None, win_start=30, win_len=180, stop_atr=2.0, target_atr=None, trail_pct=0.01, max_trades=1, gap_lo=None, gap_hi=None, rsi2_max=None),
    "dip": dict(ema_n=20, k_atr=2.0, rsi_max=30, exit_at_ema=1, trend=50, trend_dir=1, vmax=None, vmin=None, win_start=15, win_len=360, stop_atr=3.0, target_atr=None, trail_pct=None, max_trades=3, gap_lo=None, gap_hi=None, rsi2_max=None),
    "macd": dict(macd_min=0.0, above_ema=200, exit_cross=0, trend=0, trend_dir=1, vmax=None, vmin=None, win_start=10, win_len=360, stop_atr=1.5, target_atr=None, trail_pct=0.005, max_trades=2, gap_lo=None, gap_hi=None, rsi2_max=None),
    "rsi": dict(rsi_n=2, lo=10, hi=70, trend=20, trend_dir=1, vmax=None, vmin=None, win_start=30, win_len=330, stop_atr=4.0, target_atr=None, trail_pct=None, max_trades=3, gap_lo=None, gap_hi=None, rsi2_max=None),
    "gapfill": dict(min_gap=-0.005, fill_frac=1.0, confirm=0, trend=0, trend_dir=1, vmax=None, vmin=None, win_start=0, win_len=60, stop_atr=4.0, target_atr=None, trail_pct=None, max_trades=1, gap_lo=None, gap_hi=None, rsi2_max=None),
    "pmmom": dict(t_check=270, thr=0.0025, above_hi_frac=None, trend=0, trend_dir=1, vmax=None, vmin=None, win_start=0, win_len=380, stop_atr=3.0, target_atr=None, trail_pct=None, max_trades=1, gap_lo=None, gap_hi=None, rsi2_max=None),
    "squeeze": dict(bb_n=20, lookback=100, q=0.2, exit_mid=1, trend=0, trend_dir=1, vmax=None, vmin=None, win_start=30, win_len=330, stop_atr=2.0, target_atr=4.0, trail_pct=None, max_trades=2, gap_lo=None, gap_hi=None, rsi2_max=None),
    "dailydip": dict(rule="rsi2", th=10, down_min=-0.01, trend=200, trend_dir=1, vmax=None, vmin=None, win_start=0, win_len=380, stop_atr=None, target_atr=None, trail_pct=None, max_trades=1, gap_lo=None, gap_hi=None, rsi2_max=None),
}


def describe(fam, g):
    s = {k: g[k] for k in SPECIFIC[fam]}
    if fam == "dailydip":  # only the parameter the chosen rule uses
        s = {"rule": g["rule"], **({"th": g["th"]} if g["rule"] == "rsi2" else {"down_min": g["down_min"]} if g["rule"] == "down1" else {})}
    parts = [FAMILY_NAMES[fam], ", ".join(f"{k}={v}" for k, v in s.items())]
    f = []
    if g["trend"]: f.append(f"prev close {'>' if g['trend_dir']==1 else '<'} SMA{g['trend']}")
    if g["vmax"]: f.append(f"vol20<{g['vmax']:.1%}")
    if g["vmin"]: f.append(f"vol20>{g['vmin']:.1%}")
    if g["gap_lo"] is not None: f.append(f"gap>={g['gap_lo']:+.1%}")
    if g["gap_hi"] is not None: f.append(f"gap<={g['gap_hi']:+.1%}")
    if g.get("rsi2_max") is not None: f.append(f"daily RSI2(prev)<{g['rsi2_max']}")
    f.append(f"entries {6*60+30+g['win_start']:d}")
    ws = 390 + g["win_start"]; we = min(390 + g["win_start"] + g["win_len"], 390 + 380)
    f[-1] = f"entries {ws//60:02d}:{ws%60:02d}-{we//60:02d}:{we%60:02d} PT"
    x = []
    if g["stop_atr"]: x.append(f"stop {g['stop_atr']}xATR")
    if g["target_atr"]: x.append(f"target {g['target_atr']}xATR")
    if g["trail_pct"]: x.append(f"trail {g['trail_pct']:.2%}")
    x.append(f"max {g['max_trades']}/day")
    return f"{parts[0]} [{parts[1]}] | filters: {'; '.join(f)} | exits: {', '.join(x)}, EOD flat"


# ---------------------------------------------------------------- signals
def signals(M, fam, g):
    I, Dly = M["ind"], M["daily"]
    c, o, h, l, atr, dix, tmin = I["c"], I["o"], I["h"], I["l"], I["atr"], I["dix"], I["tmin"]
    N = M["N"]
    entry = np.zeros(N, bool); xsig = np.zeros(N, bool)
    target_px = None  # optional absolute per-day target override
    stop_px = None
    if fam == "orb":
        k = g["or_bars"]; first = M["first"]
        orh = np.full(M["D"], np.nan); orl = np.full(M["D"], np.nan)
        for d in range(M["D"]):
            a = first[d]; orh[d] = h[a:a + k].max(); orl[d] = l[a:a + k].min()
        bid = I["bar_in_day"]
        entry = (bid >= k - 1) & (c > orh[dix] + g["buf_atr"] * atr)
        if g["exit_below_or"]: xsig = c < orl[dix]
    elif fam == "dip":
        e = I["EMA"](g["ema_n"])
        entry = (c < e - g["k_atr"] * atr) & (I["RSI"](14) <= g["rsi_max"])
        if g["exit_at_ema"]: xsig = c >= e
    elif fam == "macd":
        m, s = I["macd"], I["macds"]
        pm, ps = np.r_[m[0], m[:-1]], np.r_[s[0], s[:-1]]
        entry = (pm <= ps) & (m > s)
        if g["macd_min"] is not None: entry &= m > g["macd_min"]
        if g["above_ema"]: entry &= c > I["EMA"](g["above_ema"])
        if g["exit_cross"]: xsig = m < s
    elif fam == "rsi":
        r = I["RSI"](g["rsi_n"])
        entry = r < g["lo"]; xsig = r > g["hi"]
    elif fam == "gapfill":
        gp = Dly["gap"][dix]
        entry = gp <= g["min_gap"]
        if g["confirm"]: entry &= c > o  # first green bar
        tgt = I["dopen_bar"] + g["fill_frac"] * (Dly["prev_close"][dix] - I["dopen_bar"])
        target_px = tgt
    elif fam == "pmmom":
        rr = c / I["dopen_bar"] - 1
        entry = (tmin + 5 == g["t_check"]) & (rr > g["thr"])
        if g["above_hi_frac"] is not None:
            rng = I["sess_hi"] - I["sess_lo"]
            entry &= c >= I["sess_lo"] + g["above_hi_frac"] * rng
    elif fam == "squeeze":
        mu, sd, bw = I["BB"](g["bb_n"])
        rk = I["BWRANK"](g["bb_n"], g["lookback"])
        prk = np.r_[1.0, rk[:-1]]
        entry = (prk <= g["q"]) & (c > mu + 2 * sd)
        if g["exit_mid"]: xsig = c < mu
    elif fam == "dailydip":
        if g["rule"] == "rsi2": day_ok = Dly["rsi2_prev"] < g["th"]
        elif g["rule"] == "down1": day_ok = Dly["prev_ret"] <= g["down_min"]
        else: day_ok = Dly["prev_close"] <= Dly["low5"] * (1 + 0.002)
        entry = day_ok[dix] & (I["bar_in_day"] >= 0)
    # shared day-level filters
    dm = np.ones(M["D"], bool)
    if g["trend"]:
        sm = Dly["sma"][g["trend"]]
        dm &= (Dly["prev_close"] > sm) if g["trend_dir"] == 1 else (Dly["prev_close"] < sm)
    if g["vmax"] is not None: dm &= Dly["vol20"] < g["vmax"]
    if g["vmin"] is not None: dm &= Dly["vol20"] > g["vmin"]
    if g["gap_lo"] is not None: dm &= Dly["gap"] >= g["gap_lo"]
    if g["gap_hi"] is not None: dm &= Dly["gap"] <= g["gap_hi"]
    if g.get("rsi2_max") is not None: dm &= Dly["rsi2_prev"] < g["rsi2_max"]
    entry &= dm[dix]
    # time window applies to the FILL bar (signal bar + 1): fill minute = tmin + 5
    fm = tmin + 5
    entry &= (fm >= g["win_start"]) & (fm < g["win_start"] + g["win_len"])
    return entry, xsig, target_px


# ---------------------------------------------------------------- simulator
def simulate(M, fam, g, record_trades=False):
    entry, xsig, tpx = signals(M, fam, g)
    I = M["ind"]; o, h, l, c, atr = I["o"], I["h"], I["l"], I["c"], I["atr"]
    D, first, eod = M["D"], M["first"], M["eod"]
    bal = START; eq = np.empty(D); trades = []
    stop_k, tgt_k, trail = g["stop_atr"], g["target_atr"], g["trail_pct"]
    maxt = g["max_trades"]
    ent_idx = np.flatnonzero(entry)
    ptr = 0; nE = len(ent_idx)
    for d in range(D):
        a, z = first[d], eod[d]  # entries may fill at bars a+1 .. z-1 ; z = liquidation bar
        ntr = 0; i = a
        while ntr < maxt:
            while ptr < nE and ent_idx[ptr] < i: ptr += 1
            if ptr >= nE: break
            s = ent_idx[ptr]
            if s >= z - 1 or s < a: break  # fill bar s+1 must be < z
            j = s + 1
            px = o[j] * (1 + COST)
            amt = min(bal, CAP)
            sh = np.floor(amt / px * 1e6) / 1e6
            cost_basis = sh * px
            a_atr = atr[s]
            stop = o[j] - stop_k * a_atr if stop_k else -np.inf
            tgt = o[j] + tgt_k * a_atr if tgt_k else np.inf
            if tpx is not None: tgt = min(tgt, tpx[s]) if tpx[s] > o[j] else tgt
            peak = o[j]; exit_px = None; reason = None; k = j
            while k < z:
                ts = max(stop, peak * (1 - trail)) if trail else stop
                if l[k] <= ts:
                    exit_px = min(o[k], ts); reason = "stop"; break
                if h[k] >= tgt:
                    exit_px = max(o[k], tgt); reason = "target"; break
                peak = max(peak, c[k])
                if xsig[k] and k + 1 < z:
                    exit_px = o[k + 1]; reason = "signal"; k = k + 1; break
                k += 1
            if exit_px is None:
                exit_px = o[z]; reason = "eod"; k = z
            proceeds = sh * exit_px * (1 - COST)
            pnl = proceeds - cost_basis
            if record_trades:
                trades.append((d, j, k, o[j], exit_px, pnl / cost_basis, reason))
            else:
                trades.append(pnl / cost_basis)
            bal += pnl; ntr += 1
            i = k  # next entry signal may come from the exit bar's close onward
            if i >= z: break
        eq[d] = bal
    return eq, trades


def metrics(eq, rf, sl, trades=None):
    """Metrics over a slice of days `sl` (python slice); equity normalised at the slice start."""
    e = eq[sl]
    prev = np.r_[eq[sl.start - 1] if sl.start else START, e[:-1]]
    r = e / prev - 1
    ex = r - rf[sl]
    sd = ex.std(ddof=1)
    sharpe = ex.mean() / sd * np.sqrt(252) if sd > 0 else -9
    dn = ex[ex < 0]
    sortino = ex.mean() / np.sqrt((dn ** 2).mean()) * np.sqrt(252) if len(dn) else 0
    curve = np.r_[prev[0], e]
    pk = np.maximum.accumulate(curve); dd = (curve / pk - 1).min()
    tot = e[-1] / prev[0] - 1
    yrs = len(e) / 252
    ann = (1 + tot) ** (1 / yrs) - 1 if yrs >= 1 else np.nan
    return dict(sharpe=sharpe, sortino=sortino, maxdd=dd, total=tot, ann=ann, vol=r.std(ddof=1) * np.sqrt(252),
                active_days=float((r != 0).mean()))
