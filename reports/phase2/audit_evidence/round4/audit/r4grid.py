"""Audit R4 independent grid (new parameters/conditions). Usage: r4grid.py OUTDIR FAMILY -> r4_<FAMILY>.csv
Generator: V = 120 or 240 Vrms, f = 59.98/60.02/50.03 Hz (non-integer samples per cycle -> 499/501 alternation),
random phase; loads (P, Q, on, off); envelope env(t) of extra resistive W; noise: white current/voltage,
'flicker' = AR(1) multiplicative fluctuation of the base load (per-cycle correlated), 'lf' = 2.3 Hz + 0.7 Hz modulation."""
import sys, csv, itertools
import numpy as np
from pathlib import Path
from phase2.disaggregation import disaggregate
D0 = Path(sys.argv[1]); FAM = sys.argv[2]; OUT = D0 / f"tmp_{FAM}.xlsx"
R = np.random.default_rng({"RAMPJ": 1, "HOLD": 2, "PAIR": 3, "SLOWN": 4, "SOFT": 5, "SOFT2": 6}[FAM] + 4040)

def make(T=6.0, f=59.98, V=120.0, fs=30000.0, base=0.0, loads=(), env=None, noise="none", seed=0, nlev=1.0):
    rng = np.random.default_rng(seed)
    t = np.arange(int(T * fs)) / fs; w = 2 * np.pi * f; th = rng.uniform(0, 2 * np.pi)
    u = np.sin(w * t + th); v = np.sqrt(2) * V * u
    env_b = np.full(t.size, base)
    if noise in ("flicker", "flicker+white"):
        ncyc = int(T * f) + 2; a = np.exp(-1 / (0.4 * f)); e = np.zeros(ncyc); z = rng.normal(0, 1, ncyc)
        for k in range(1, ncyc): e[k] = a * e[k - 1] + np.sqrt(1 - a * a) * z[k]
        env_b = base * (1 + 0.004 * nlev * np.interp(t * f, np.arange(ncyc), e))
    if noise == "lf":
        env_b = base * (1 + 0.003 * nlev * (np.sin(2 * np.pi * 2.3 * t) + 0.6 * np.sin(2 * np.pi * 0.7 * t + 1)))
    i = np.sqrt(2) * env_b / V * u
    for P, Q, on, off in loads:
        m = (t >= on) & (t < (off if off is not None else np.inf))
        i += m * np.sqrt(2) * np.hypot(P, Q) / V * np.sin(w * t + th - np.arctan2(Q, P))
    if env is not None: i += np.sqrt(2) * env(t) / V * u
    if noise in ("white", "flicker+white"):
        i += rng.normal(0, 0.04 * nlev * 120 / V, t.size); v = v + rng.normal(0, 0.25 * nlev * V / 120, t.size)
    return v, i, fs

ROWS = []
def run(case, truth, f=59.98, soft_dur=None, **kw):
    """truth: list of (t, dP). A truth is 'found' by an unused listed row within 3 cycles (soft: [t0-3, t0+dur+3] cycles)
    with the same sign; 'late' if only within 6 cycles."""
    v, i, fs = make(f=f, **kw)
    ev = disaggregate(v, i, fs, OUT)["events"]; L = ev[~ev["status"].str.startswith("Rejected")].reset_index(drop=True)
    used = set()
    for t0, dp in truth:
        lo, hi = (t0 - 3 / f, t0 + (soft_dur or 0) + 3 / f)
        cand = [j for j, e in L.iterrows() if j not in used and lo <= e.time_s <= hi]
        out = "found" if cand else "lost"
        if not cand:
            cand = [j for j, e in L.iterrows() if j not in used and abs(e.time_s - t0) <= 6 / f]; out = "late" if cand else "lost"
        if cand:
            j = min(cand, key=lambda j: abs(L.time_s[j] - t0)); used.add(j); e = L.loc[j]
            ROWS.append(dict(fam=FAM, case=case, kind="truth", t=t0, true_dp=dp, outcome=out, dp=e.dp_w, sign_ok=(e.event == "ON") == (dp > 0),
                             status=e.status))
        else:
            ROWS.append(dict(fam=FAM, case=case, kind="truth", t=t0, true_dp=dp, outcome="lost", dp=np.nan, sign_ok=np.nan, status=""))
    for j, e in L.iterrows():
        bad = ""
        if e.status == "Verified":
            near = [(t0, dp) for t0, dp in truth if -3 / f <= e.time_s - t0 <= (soft_dur or 0) + 3 / f]
            other = [(t0, dp) for t0, dp in truth if 3 / f < abs(e.time_s - t0) <= 10 / f]
            if not near: bad = "V_no_switch"
            elif (e.event == "ON") != (near[0][1] > 0): bad = "V_wrong_sign"
            elif abs(e.dp_w - near[0][1]) > max(3.0, 0.1 * abs(near[0][1])): bad = "V_dp_err"
            elif other: bad = "V_other_switch_within_10cyc"
        ROWS.append(dict(fam=FAM, case=case, kind="row" if j in used else "extra", t=e.time_s, true_dp=np.nan, outcome=bad or "ok",
                         dp=e.dp_w, sign_ok=np.nan, status=e.status))

NZ = ("none", "white", "flicker+white", "lf")
if FAM == "RAMPJ":  # e: steps on ramps
    for k, (sl, D, base, sgn, f) in enumerate(itertools.product((0.3, 0.6, 1.0, 1.5, 2.0), (15, 40, 120, 500), (50, 600, 1500, 3000), (1, -1), (59.98, 50.03))):
        ts = float(R.uniform(1.6, 3.8)); s = sl * f * (1 if k % 2 else -1); mag = abs(s) * 4.0  # W over 4 s ramp 0.8-4.8 s
        env = (lambda t, a=mag, s=s: np.interp(t, [0.8, 4.8], [0, a] if s > 0 else [a, 0]))
        load = (D, 0.3 * D * (k % 3 == 0), ts, None) if sgn > 0 else (D, 0.3 * D * (k % 3 == 0), 0, ts)
        nz = NZ[k % 4]
        run(f"RAMPJ slope={sl}x{'+' if s > 0 else '-'} D={sgn*D} base={base} f={f} nz={nz} ts={ts:.3f}", [(ts, sgn * D)], f=f, base=base,
            loads=[load], env=env, noise=nz, seed=k, V=240.0 if k % 5 == 0 else 120.0)
elif FAM == "HOLD":  # b: genuine switch followed by a later real change 0.1-0.5 s later
    for k, (D, sgn, lag, kind) in enumerate(itertools.product((30, 100, 400), (1, -1), (0.1, 0.2, 0.33, 0.5), ("step_opp", "step_same", "ramp", "expo", "none"))):
        t1 = 2.0 + float(R.uniform(0, 0.02)); t2 = t1 + lag; base = 700.0
        load = (D, 0, t1, None) if sgn > 0 else (D, 0, 0, t1)
        loads = [load]; env = None; truth = [(t1, sgn * D)]
        d2 = 0.25 * D
        if kind == "step_opp": loads.append((d2, 0, 0, t2) if sgn > 0 else (d2, 0, t2, None)); truth.append((t2, -sgn * d2))
        if kind == "step_same": loads.append((d2, 0, t2, None) if sgn > 0 else (d2, 0, 0, t2)); truth.append((t2, sgn * d2))
        if kind == "ramp": env = (lambda t, a=0.2 * D, t2=t2: np.interp(t, [t2, t2 + 0.8], [0, a]))
        if kind == "expo": env = (lambda t, a=0.15 * D, t2=t2: (t >= t2) * a * (1 - np.exp(-np.clip(t - t2, 0, None) / 0.3)))
        for nz in ("none", "white"):
            run(f"HOLD D={sgn*D} then {kind} at +{lag}s nz={nz}", truth, base=base, loads=loads, env=env, noise=nz, seed=k)
elif FAM == "PAIR":  # c: unequal / opposite / cancelling pairs 3-10 cycles
    for k, ((a, b), gap, nz) in enumerate(itertools.product(((30, 150), (150, 30), (200, -60), (-60, 200), (500, -500), (80, -80), (-300, 100), (250, 250), (-120, -40)),
                                                           (3, 4, 5, 6, 7, 8, 10), ("none", "white", "flicker+white"))):
        t1 = 2.4 + float(R.uniform(0, 0.016)); t2 = t1 + gap / 59.98; base = 900.0
        la = (abs(a), 0, t1, None) if a > 0 else (abs(a), 0, 0, t1)
        if b == -a: lb = None; la = (abs(a), 0, t1, t2) if a > 0 else (abs(a), 0, 0, t1)
        else: lb = (abs(b), 0, t2, None) if b > 0 else (abs(b), 0, 0, t2)
        if b == -a and a < 0: la = None; lb = None; loads = [(abs(a), 0, 0, t1), (abs(a), 0, t2, None)]
        else: loads = [x for x in (la, lb) if x]
        run(f"PAIR {a}/{b} gap={gap} nz={nz}", [(t1, a), (t2, b)], base=base, loads=loads, noise=nz, seed=k)
elif FAM == "SLOWN":  # d: slow-varying noise without and with a switch
    for k, (base, lev, nz, D) in enumerate(itertools.product((300, 1500, 3000), (0.5, 1.0, 2.0), ("flicker", "lf", "flicker+white"), (0, 40, -150))):
        ts = float(R.uniform(2.0, 4.0))
        loads = [] if D == 0 else ([(D, 0, ts, None)] if D > 0 else [(-D, 0, 0, ts)])
        run(f"SLOWN base={base} lev={lev} nz={nz} D={D}", [] if D == 0 else [(ts, D)], base=base, loads=loads, noise=nz, nlev=lev, seed=k, T=7.0)
elif FAM == "SOFT":  # f: soft starts on unseen bases
    for k, (base, dur, P, shape, nz) in enumerate(itertools.product((1200, 2500, 3500), (0.12, 0.2, 0.3, 0.4, 0.5), (30, 150, 600), ("lin", "smooth", "cos"), ("white", "flicker+white"))):
        t0 = 2.2 + float(R.uniform(0, 0.3)); sgn = -1 if k % 4 == 3 else 1
        if shape == "lin": sh = lambda x: x
        elif shape == "smooth": sh = lambda x: x * x * (3 - 2 * x)
        else: sh = lambda x: 0.5 * (1 - np.cos(np.pi * x))
        if sgn > 0: env = (lambda t, P=P, d=dur, sh=sh, t0=t0: P * sh(np.clip((t - t0) / d, 0, 1)))
        else: env = (lambda t, P=P, d=dur, sh=sh, t0=t0: P * (1 - sh(np.clip((t - t0) / d, 0, 1))))
        run(f"SOFT base={base} dur={dur} P={sgn*P} {shape} nz={nz}", [(t0, sgn * P)], soft_dur=dur, base=base, env=env, noise=nz, seed=k, T=6.5)
elif FAM == "SOFT2":  # f (supplement): OFF soft starts in white noise; ON soft starts in weak flicker (0.1 % of base)
    for k, (base, dur, P, shape, mode) in enumerate(itertools.product((1200, 2500, 3500), (0.12, 0.2, 0.3, 0.4, 0.5), (30, 150, 600), ("lin", "smooth"), ("off_white", "on_weakflicker"))):
        t0 = 2.2 + float(R.uniform(0, 0.3)); sgn = -1 if mode == "off_white" else 1
        sh = (lambda x: x) if shape == "lin" else (lambda x: x * x * (3 - 2 * x))
        if sgn > 0: env = (lambda t, P=P, d=dur, sh=sh, t0=t0: P * sh(np.clip((t - t0) / d, 0, 1)))
        else: env = (lambda t, P=P, d=dur, sh=sh, t0=t0: P * (1 - sh(np.clip((t - t0) / d, 0, 1))))
        nz, lev = ("white", 1.0) if mode == "off_white" else ("flicker+white", 0.25)
        run(f"SOFT2 base={base} dur={dur} P={sgn*P} {shape} mode={mode}", [(t0, sgn * P)], soft_dur=dur, base=base, env=env, noise=nz, nlev=lev, seed=k, T=6.5)
OUT.unlink(missing_ok=True)
with open(D0 / f"r4_{FAM}.csv", "w", newline="", encoding="utf-8") as fh:
    wr = csv.DictWriter(fh, fieldnames=list(ROWS[0].keys())); wr.writeheader(); wr.writerows(ROWS)
print(FAM, len(ROWS))
