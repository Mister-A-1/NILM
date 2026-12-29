"""Soft-start rejection evidence: sigma_hat vs true per-cycle spread and share of 10-cycle blocks failing the 6-sigma ptp test."""
import sys, numpy as np
sys.argv = [sys.argv[0], r"C:/Users/Lenovo/AppData/Local/Temp/claude/7e41250e0cd34b5a/f0fd9a93-af73-4fa3-ab03-372e95ef93cc/scratchpad/engineer_r4/audit_before"]
exec(open(r"C:/Users/Lenovo/AppData/Local/Temp/claude/7e41250e0cd34b5a/f0fd9a93-af73-4fa3-ab03-372e95ef93cc/scratchpad/engineer_r4/audit_before/r3grid.py", encoding="utf-8").read().split("NZ = dict(si=0.05")[0])
for base in (30, 200, 500, 800, 1200, 2000):
  for seed in (7, 8):
    v, i, fs = make(loads=[(base,0,0,None)], si=0.05, sv=0.3, seed=seed); r = disaggregate(v, i, fs, OUT)
    p = r["features"]["p_w"].to_numpy(); s = r["cusum"]["sigma_w"]; tol = max(3, 6*s)
    blocks = [np.ptp(p[j:j+10]) for j in range(10, p.size-10, 10)]
    d = np.diff(p); ac = np.corrcoef(p[:-1]-p.mean(), p[1:]-p.mean())[0,1]
    print(f"base {base} seed {seed}: sigma_hat {s:.3f} std {p.std():.3f} lag1 autocorr {ac:+.2f} tol {tol:.2f} frac 10-cycle blocks ptp>tol {np.mean(np.array(blocks)>tol):.3f}")
