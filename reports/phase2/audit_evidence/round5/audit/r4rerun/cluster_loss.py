"""F1 residual: large steps on steep ramps where CUSUM re-alarms every 12-15 cycles (one candidate cluster).
Sweep step time in fine steps; count steps >= 100 W with no listed row within 6 cycles.
Mode 2 (argv: two): a second 80 W OFF 1.9 s after the first step on the same ramp."""
import sys, numpy as np, itertools
TWO = len(sys.argv) > 1 and sys.argv[1] == "two"
sys.argv = [sys.argv[0], r"C:/Users/Lenovo/AppData/Local/Temp/claude/7e41250e0cd34b5a/f0fd9a93-af73-4fa3-ab03-372e95ef93cc/scratchpad/audit_r5/r4rerun", "HOLD"]
exec(open(r"C:/Users/Lenovo/AppData/Local/Temp/claude/7e41250e0cd34b5a/f0fd9a93-af73-4fa3-ab03-372e95ef93cc/scratchpad/audit_r5/r4rerun/r4grid.py", encoding="utf-8").read().split("NZ = (")[0])
OUT = Path(r"C:/Users/Lenovo/AppData/Local/Temp/claude/7e41250e0cd34b5a/f0fd9a93-af73-4fa3-ab03-372e95ef93cc/scratchpad/audit_r5/r4rerun") / "tmp_cluster_loss.xlsx"  # unique temp workbook (parallel runs)
tot = lost = 0; L_ = []
for k, (rate, D, nz, ts) in enumerate(itertools.product((-72.7, 72.7, -110.0), (-435, 150, -150), ("none", "flicker+white"), np.arange(1.50, 1.90, 0.0137))):
    env = (lambda t, a=rate * 4: np.interp(t, [0.8, 4.8], [0, a]) - min(a, 0))
    load = (abs(D), 0, ts, None) if D > 0 else (abs(D), 0, 0, ts)
    extra = [(80, 0, 0, ts + 1.9)] if TWO else []
    v, i, fs = make(f=59.98, base=400, loads=[load] + extra, env=env, noise=nz, nlev=0.5, seed=k)
    ev = disaggregate(v, i, fs, OUT)["events"]; L = ev[~ev.status.str.startswith("Rejected")]
    ok = ((L.time_s - ts).abs() * 59.98 <= 6).any(); tot += 1; lost += (not ok)
    if not ok: L_.append(f"rate={rate} W/s D={D} nz={nz} ts={ts:.4f}")
OUT.unlink(missing_ok=True)
print(f"steps with no listed row: {lost}/{tot}"); print("\n".join(L_))
