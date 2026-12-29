"""H1 boundary: slope 0.5 W/cycle (inside the engineer's grid range) at bases 300/500/800/1500, clean; counts truly lost switches (no row within 6 cycles)."""
import sys, numpy as np, itertools
sys.argv = [sys.argv[0], r"C:/Users/Lenovo/AppData/Local/Temp/claude/7e41250e0cd34b5a/f0fd9a93-af73-4fa3-ab03-372e95ef93cc/scratchpad/audit_r5/r4rerun/regress"]
exec(open(r"C:/Users/Lenovo/AppData/Local/Temp/claude/7e41250e0cd34b5a/f0fd9a93-af73-4fa3-ab03-372e95ef93cc/scratchpad/audit_r5/r4rerun/regress/r3grid.py", encoding="utf-8").read().split("NZ = dict(si=0.05")[0])
rng = np.random.default_rng(99); out = []
for base, sl in itertools.product((300, 500, 800, 1500), (0.5, -0.5)):
    lost = tot = 0
    for D in (25, -25, 200, -200):
        for _ in range(4):
            ts = float(rng.uniform(1.4, 3.6)); mag = abs(sl)*180
            env = (lambda t, a=mag, s=sl: np.interp(t, [1.0, 4.0], [0, a] if s > 0 else [a, 0]))
            load = (abs(D), 0, ts, None) if D > 0 else (abs(D), 0, 0, ts)
            v, i, fs = make(loads=[(base, 0, 0, None), load], env=env); ev = disaggregate(v, i, fs, OUT)["events"]
            L = ev[~ev.status.str.startswith("Rejected")]
            ok = ((L.time_s - ts).abs()*60 <= 6) & (np.sign(L.dp_w) == np.sign(D))
            tot += 1; lost += int(not ok.any())
    out.append(f"base={base} slope={sl:+.1f}: lost {lost}/{tot}")
open(r"C:/Users/Lenovo/AppData/Local/Temp/claude/7e41250e0cd34b5a/f0fd9a93-af73-4fa3-ab03-372e95ef93cc/scratchpad/audit_r5/r4rerun/regress/h1_base_out.txt", "w").write("\n".join(out)); print("\n".join(out))
