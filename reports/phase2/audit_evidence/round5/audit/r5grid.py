"""Final-audit fresh grid (new parameters: 127 V, 60.05 / 49.97 Hz, Q loads, new noise levels and sizes).
Usage: r5grid.py OUTDIR FAMILY  -> r5_<FAMILY>.csv
FLOOR : white noise; steps sized k * sigma_hat (sigma_hat from the detector on the same scene without the step), k = 6..16,
        bases 50/300/1000/3000, 2 noise levels -> detection vs k (significance rule check).
ABS   : absolute steps 10/15/20/30/40/60 W on white-noise bases 50-3000 W.
MILDW : steps 20-200 W during mild wander (0.05 / 0.1 / 0.2 % rms, tau 0.4 s) on bases 500/2000 W.
VSCENE: random multi-switch scenes (2-4 well-separated switches, 15-1500 W, P and Q, optional slow ramp 0-0.4 W/cycle,
        optional inrush) -> every Verified row checked (sign, |dP err| <= max(3 W, 10 %), single switch)."""
import sys, csv, itertools
import numpy as np
from pathlib import Path
D0 = Path(sys.argv[1]); FAM = sys.argv[2]
exec(open(str(D0 / "r4rerun" / "r4grid.py"), encoding="utf-8").read().split("NZ = (")[0].replace('D0 = Path(sys.argv[1]); FAM = sys.argv[2]; OUT = D0 / f"tmp_{FAM}.xlsx"', 'OUT = D0 / f"tmp5_{FAM}.xlsx"').replace('R = np.random.default_rng({"RAMPJ": 1, "HOLD": 2, "PAIR": 3, "SLOWN": 4, "SOFT": 5, "SOFT2": 6}[FAM] + 4040)', ''))
R = np.random.default_rng({"FLOOR": 51, "ABS": 52, "MILDW": 53, "VSCENE": 54}[FAM])
V5 = 127.0
def sig_hat(**kw):
    v, i, fs = make(**kw); return disaggregate(v, i, fs, OUT)["cusum"]["sigma_w"]
if FAM == "FLOOR":
    for k, (base, nl, f) in enumerate(itertools.product((50, 300, 1000, 3000), (1.0, 3.0), (60.05, 49.97))):
        s0 = sig_hat(f=f, V=V5, base=base, noise="white", nlev=nl, seed=900 + k)
        for mult, sgn, rep in itertools.product((6, 8, 9, 10, 11, 12, 14, 16), (1, -1), range(3)):
            D = mult * s0; ts = float(R.uniform(1.5, 4.5))
            load = (D, 0, ts, None) if sgn > 0 else (D, 0, 0, ts)
            run(f"FLOOR base={base} nl={nl} f={f} sigma={s0:.3f} mult={mult} D={sgn*D:.2f} rep={rep}", [(ts, sgn * D)], f=f, V=V5, base=base,
                loads=[load], noise="white", nlev=nl, seed=1000 * k + 10 * mult + rep + (sgn > 0))
elif FAM == "ABS":
    for k, (base, D, sgn, nl, f) in enumerate(itertools.product((50, 300, 1000, 3000), (10, 15, 20, 30, 40, 60), (1, -1), (1.0, 2.0), (60.05, 49.97))):
        ts = float(R.uniform(1.5, 4.5)); load = (D, 0.2 * D, ts, None) if sgn > 0 else (D, 0.2 * D, 0, ts)
        run(f"ABS base={base} D={sgn*D} nl={nl} f={f}", [(ts, sgn * D)], f=f, V=V5, base=base, loads=[load], noise="white", nlev=nl, seed=k)
elif FAM == "MILDW":
    for k, (base, lev, D, sgn, f) in enumerate(itertools.product((500, 2000), (0.125, 0.25, 0.5), (20, 50, 100, 200), (1, -1), (60.05, 49.97))):
        for rep in range(2):
            ts = float(R.uniform(1.5, 4.5)); load = (D, 0, ts, None) if sgn > 0 else (D, 0, 0, ts)
            run(f"MILDW base={base} wander={0.4*lev:.2f}% D={sgn*D} f={f} rep={rep}", [(ts, sgn * D)], f=f, V=V5, base=base, loads=[load],
                noise="flicker+white", nlev=lev, seed=100 * k + rep)
elif FAM == "VSCENE":
    for k in range(300):
        f = (60.05, 49.97)[k % 2]; base = float(R.choice([40, 250, 900, 2200])); n_sw = int(R.integers(2, 5))
        times = np.sort(R.uniform(1.0, 5.5, n_sw))
        while np.any(np.diff(times) < 0.6): times = np.sort(R.uniform(1.0, 5.5, n_sw))
        loads, truth = [], []
        for t0 in times:
            D = float(R.choice([1, -1]) * np.exp(R.uniform(np.log(15), np.log(1500)))); Q = float(R.uniform(-0.3, 0.8)) * abs(D)
            loads.append((abs(D), Q, t0, None) if D > 0 else (abs(D), Q, 0, t0)); truth.append((float(t0), D))
        sl = float(R.choice([0, 0, 0.1, 0.25, 0.4])) * float(R.choice([1, -1])) * f
        env = (lambda t, a=sl * 6: np.interp(t, [0.0, 6.0], [0, a]) - min(a, 0)) if sl else None
        nz = ("none", "white", "white", "flicker+white")[k % 4]
        run(f"VSCENE {k} base={base} f={f} slope={sl/f:+.2f}W/cyc nz={nz}", truth, f=f, V=V5, base=base, loads=loads, env=env,
            noise=nz, nlev=(0.25 if nz == "flicker+white" else 1.0), seed=k)
OUT.unlink(missing_ok=True)
with open(D0 / f"r5_{FAM}.csv", "w", newline="", encoding="utf-8") as fh:
    wr = csv.DictWriter(fh, fieldnames=list(ROWS[0].keys())); wr.writeheader(); wr.writerows(ROWS)
print(FAM, len(ROWS))
