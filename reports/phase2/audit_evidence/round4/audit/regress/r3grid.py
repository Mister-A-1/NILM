"""Audit R3: NEW cases (not the engineer's grid): other slopes/sizes/bases/phases/seeds/Q, S-shaped and
cosine soft starts, triangle/clipped oscillations, other inrush shapes, 3-7 cycle pairs. Writes r3grid.csv."""
import sys, csv, itertools
import numpy as np
from pathlib import Path
from phase2.disaggregation import disaggregate
D0 = Path(sys.argv[1]); OUT = D0 / "r3.xlsx"; VR = 120.0
rng0 = np.random.default_rng(12345)

def make(T=6.0, f=60.0, fs=30000.0, th0=0.3, si=0.0, sv=0.0, seed=0, loads=(), env=None):
    """loads (P,Q,on,off) sinusoidal; env(t) -> extra resistive watts."""
    rng = np.random.default_rng(seed)
    t = np.arange(int(T*fs))/fs; w = 2*np.pi*f; u = np.cos(w*t+th0); v = np.sqrt(2)*VR*u; i = np.zeros_like(t)
    for P, Q, on, off in loads:
        m = (t >= on) & (t < (off if off is not None else np.inf))
        i += m*np.sqrt(2)*np.hypot(P, Q)/VR*np.cos(w*t+th0-np.arctan2(Q, P))
    if env is not None: i += np.sqrt(2)*env(t)/VR*u
    if si: i += rng.normal(0, si, t.size)
    if sv: v = v + rng.normal(0, sv, t.size)
    return v, i, fs

ROWS = []
def run(case, family, truth, f=60.0, **kw):
    """truth: list of (t, dP) genuine switches (|dP|). Classifies outcome per truth and per listed row."""
    v, i, fs = make(f=f, **kw)
    r = disaggregate(v, i, fs, OUT)
    ev = r["events"]; L = ev[~ev["status"].str.startswith("Rejected")].reset_index(drop=True)
    used = set(); cyc = 1/f
    for t0, dp in truth:
        cand = [(abs(e.time_s - t0)/cyc, j) for j, e in L.iterrows() if j not in used and abs(e.time_s - t0)/cyc <= 2.5]
        if cand:
            _, j = min(cand); used.add(j); e = L.loc[j]
            ok_dir = (e.event == "ON") == (dp > 0)
            ROWS.append(dict(case=case, family=family, kind="truth", t=t0, true_dp=dp, outcome="found", t_err_cyc=(e.time_s - t0)/cyc,
                             dp=e.dp_w, dir_ok=ok_dir, status=e.status))
        else:
            flag = any(abs(e.time_s - t0)/cyc <= 40 and any(s in e.status for s in ("transient", "multiple", "merged", "split", "closely")) for _, e in L.iterrows())
            ROWS.append(dict(case=case, family=family, kind="truth", t=t0, true_dp=dp, outcome="lost_flagged" if flag else "lost_silent",
                             t_err_cyc=np.nan, dp=np.nan, dir_ok=np.nan, status=""))
    for j, e in L.iterrows():
        near = [(t0, dp) for t0, dp in truth if abs(e.time_s - t0)/cyc <= 2.5]
        others = [(t0, dp) for t0, dp in truth if 2.5 < abs(e.time_s - t0)/cyc <= 20]
        bad = ""
        if e.status == "Verified":
            if not near: bad = "Verified_without_switch"
            elif not (abs(e.dp_w - near[0][1]) <= max(3.0, 0.1*abs(near[0][1]))): bad = "Verified_dP_mismatch"
            elif (e.event == "ON") != (near[0][1] > 0): bad = "Verified_wrong_dir"
            elif others: bad = "Verified_with_other_switch_within_20cyc"
        ROWS.append(dict(case=case, family=family, kind="row" if j in used else "extra", t=e.time_s, true_dp=np.nan, outcome=bad or "ok",
                         t_err_cyc=np.nan, dp=e.dp_w, dir_ok=np.nan, status=e.status))

NZ = dict(si=0.05, sv=0.3); NZ3 = dict(si=0.1, sv=0.4)
# ---- H1': steps on ramps, other slopes/sizes/bases/phase/Q/seeds, random positions
for k, (D, sl, base, q) in enumerate(itertools.product((15, -15, 25, -25, 50, -50, 200, -200), (0.3, -0.3, 0.75, -0.75, 1.0, -1.0), (30, 150, 800), (0, 1))):
    ts = float(rng0.uniform(1.4, 3.6)) + 0.0037
    mag = abs(sl)*180
    env = (lambda t, a=mag, s=sl: np.interp(t, [1.0, 4.0], [0, a] if s > 0 else [a, 0]))
    load = (abs(D), 0.4*abs(D)*q, ts, None) if D > 0 else (abs(D), 0.4*abs(D)*q, 0, ts)
    nz = dict(seed=k % 7, **(NZ if k % 3 else NZ3)) if k % 2 else {}
    run(f"H1p D={D} slope={sl} base={base} q={q} ts={ts:.3f} nz={'y' if nz else 'n'}", "H1p", [(ts, D)], loads=[(base, 0, 0, None), load], env=env, **nz)
# ---- H1' at 50 Hz (subset)
for D, sl in itertools.product((20, -20, 100, -100), (0.5, -0.5, 1.0)):
    env = (lambda t, a=abs(sl)*150, s=sl: np.interp(t, [1.0, 4.0], [0, a] if s > 0 else [a, 0]))
    load = (abs(D), 0, 2.3037, None) if D > 0 else (abs(D), 0, 0, 2.3037)
    run(f"H1p50 D={D} slope50={sl}", "H1p50", [(2.3037, D)], f=50.0, loads=[(100, 0, 0, None), load], env=env, seed=3, **NZ)
# ---- M3': other inrush shapes + second switch
for (P1, mult, tau), D2, gap, nz in itertools.product(((150, 3, 0.05), (1000, 8, 0.2), (500, 4, 0.15)), (20, -20, 50, -50, 200, -200), (6, 12, 20, 30, 45), (0, 1)):
    t1, t2 = 1.8037, 1.8037 + gap/60
    env = (lambda t, P=P1, m=mult, ta=tau, t0=t1: (t >= t0)*P*(1 + (m-1)*np.exp(-np.clip(t-t0, 0, None)/ta)))
    load = (abs(D2), 0, t2, None) if D2 > 0 else (abs(D2), 0, 0, t2)
    run(f"M3p P={P1} x{mult} tau={tau} D2={D2} gap={gap} nz={nz}", "M3p", [(t1, P1), (t2, D2)], loads=[(250, 0, 0, None), load], env=env, **(dict(seed=4, **NZ) if nz else {}))
# ---- M4': OFF at various points in a tail, and OFF of the inrush load itself
for (P1, tau), toff, nz in itertools.product(((300, 0.25), (800, 0.35), (150, 0.4)), (0.15, 0.5, 0.9), (0, 1)):
    t1 = 1.5037
    env = (lambda t, P=P1, ta=tau, t0=t1: (t >= t0)*P*(1 + 3*np.exp(-np.clip(t-t0, 0, None)/ta)))
    run(f"M4p P={P1} tau={tau} OFF60 at +{toff}s nz={nz}", "M4p", [(t1, P1), (t1+toff, -60)], loads=[(60, 0, 0, t1+toff), (100, 0, 0, None)], env=env, **(dict(seed=5, **NZ) if nz else {}))
    env2 = (lambda t, P=P1, ta=tau, t0=t1, te=t1+toff: (t >= t0)*(t < te)*P*(1 + 3*np.exp(-np.clip(t-t0, 0, None)/ta)))
    run(f"M4p P={P1} tau={tau} same-load OFF at +{toff}s nz={nz}", "M4p", [(t1, P1)], loads=[(100, 0, 0, None)], env=env2, **(dict(seed=5, **NZ) if nz else {}))
# ---- close pairs 3-7 cycles, varied sizes/directions
for (a, b), gap, nz in itertools.product(((50, 30), (200, -50), (20, -20), (100, 100), (-150, 60), (40, 40)), (3, 4, 5, 6, 7), (0, 1)):
    t1, t2 = 2.2037, 2.2037 + gap/60
    la = (abs(a), 0, t1, None) if a > 0 else (abs(a), 0, 0, t1)
    lb = (abs(b), 0, t2, None) if b > 0 else (abs(b), 0, 0, t2)
    run(f"PAIR {a}/{b} gap={gap} nz={nz}", "PAIR", [(t1, a), (t2, b)], loads=[(200, 0, 0, None), la, lb], **(dict(seed=6, **NZ) if nz else {}))
# ---- soft starts: linear and cosine-S, bases 30..2000, 0.2-0.5 s, clean/noisy (genuine switches)
for P, dur, base, shape, nz in itertools.product((20, 80, 400), (0.2, 0.35, 0.5), (30, 800, 2000), ("lin", "cos"), (0, 1)):
    t0 = 2.0037
    if shape == "lin": env = (lambda t, P=P, d=dur: P*np.clip((t-t0)/d, 0, 1))
    else: env = (lambda t, P=P, d=dur: P*0.5*(1 - np.cos(np.pi*np.clip((t-t0)/d, 0, 1))))
    run(f"SOFT P={P} dur={dur} base={base} {shape} nz={nz}", "SOFT", [(t0, P)], loads=[(base, 0, 0, None)], env=env, **(dict(seed=7, **NZ) if nz else {}))
# ---- non-switch shapes: triangle / clipped-sine oscillations, exponentials, ramps 0.6-1.0 s, drift
for A, per, kind, nz in itertools.product((15, 40, 120), (0.6, 1.0, 1.5, 2.5), ("tri", "clip", "am"), (0, 1)):
    t0, t1 = 1.0, 1.0 + 2*per*int(np.ceil(2.0/per))/2  # integer number of periods, ends at zero
    t1 = 1.0 + per*int(np.ceil(3.0/per))
    if kind == "tri": env = (lambda t, A=A, p=per: ((t >= t0) & (t < t1))*A*(2/np.pi)*np.arcsin(np.sin(2*np.pi*(t-t0)/p)))
    elif kind == "clip": env = (lambda t, A=A, p=per: ((t >= t0) & (t < t1))*A*np.clip(1.5*np.sin(2*np.pi*(t-t0)/p), -1, 1))
    else: env = (lambda t, A=A, p=per: ((t >= t0) & (t < t1))*A*np.sin(np.pi*(t-t0)/(t1-t0))*np.sin(2*np.pi*(t-t0)/p))
    run(f"OSC {kind} A={A} per={per} nz={nz}", "OSC", [], loads=[(300, 0, 0, None)], env=env, **(dict(seed=8, **NZ) if nz else {}))
for D, tau, nz in itertools.product((20, 100, 500, -100), (0.03, 0.08, 0.15, 0.3), (0, 1)):
    env = (lambda t, D=D, ta=tau: (t >= 2.0037)*D*(1 - np.exp(-np.clip(t-2.0037, 0, None)/ta)))
    run(f"EXPO D={D} tau={tau} nz={nz}", "EXPO", [], loads=[(400, 0, 0, None)], env=env, **(dict(seed=9, **NZ) if nz else {}))
for D, dur, nz in itertools.product((20, 100, 400, -100), (0.6, 0.8, 1.0, 2.0), (0, 1)):
    env = (lambda t, D=D, d=dur: np.interp(t, [2.0, 2.0+d], [0, D]) - (min(D, 0)))
    run(f"RAMP D={D} dur={dur} nz={nz}", "RAMP", [], loads=[(400, 0, 0, None)], env=env, **(dict(seed=10, **NZ) if nz else {}))
for rate, nz in itertools.product((0.02, 0.1, 0.3, -0.1, -0.3), (0, 1)):
    env = (lambda t, r=rate: 60 + r*60*t)
    run(f"DRIFT rate={rate} W/cyc nz={nz}", "DRIFT", [], T=8.0, loads=[(300, 0, 0, None)], env=env, **(dict(seed=11, **NZ) if nz else {}))
keys = list(ROWS[0].keys())
with open(D0 / "r3grid.csv", "w", newline="", encoding="utf-8") as fh:
    wr = csv.DictWriter(fh, fieldnames=keys); wr.writeheader(); wr.writerows(ROWS)
print("rows", len(ROWS))
