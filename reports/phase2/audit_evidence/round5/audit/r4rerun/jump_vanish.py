"""(e) Do significant, non-excluded jumps disappear? For random scenes (steps on ramps, pairs, inrush+step, slow noise),
recompute the significant jump set exactly as verify_events does and check that every one has a listed row within 5 cycles,
or a NOISE_JUMP/cancel status, or lies inside a listed soft transition."""
import sys, numpy as np
sys.argv = [sys.argv[0], r"C:/Users/Lenovo/AppData/Local/Temp/claude/7e41250e0cd34b5a/f0fd9a93-af73-4fa3-ab03-372e95ef93cc/scratchpad/audit_r5/r4rerun", "HOLD"]
exec(open(r"C:/Users/Lenovo/AppData/Local/Temp/claude/7e41250e0cd34b5a/f0fd9a93-af73-4fa3-ab03-372e95ef93cc/scratchpad/audit_r5/r4rerun/r4grid.py", encoding="utf-8").read().split("NZ = (")[0])
OUT = Path(r"C:/Users/Lenovo/AppData/Local/Temp/claude/7e41250e0cd34b5a/f0fd9a93-af73-4fa3-ab03-372e95ef93cc/scratchpad/audit_r5/r4rerun") / "tmp_jump_vanish.xlsx"  # unique temp workbook (parallel runs)
from phase2.jumps import jump_statistics, phantom_jumps
from phase2.events import VerifyConfig, local_sigma, LOCAL_NOISE_HALF, local_k_sd, K_WHITE_RATIO, WANDER_MARGIN
_length_normalised = lambda p, f: p  # R5: features.p_w is already length-corrected (features.length_corrected_power)
n_wander_ex = big_wander_ex = n_truth = 0; truth_lost = []
cfg = VerifyConfig(); rng = np.random.default_rng(777); tot = miss = 0; out = []
for k in range(240):
    f = (59.98, 50.03, 60.0)[k % 3]; base = float(rng.choice([80, 400, 1200, 2500])); sl = float(rng.uniform(-2, 2)) * f
    loads = []; truth = []
    for _ in range(int(rng.integers(1, 4))):
        ts = float(rng.uniform(1.0, 5.0)); D = float(rng.choice([1, -1]) * rng.uniform(15, 500))
        loads.append((abs(D), float(rng.uniform(0, 0.5)) * abs(D), ts, None) if D > 0 else (abs(D), 0, 0, ts))
    env = (lambda t, a=sl * 4: np.interp(t, [0.8, 4.8], [0, a]) - min(a, 0))
    if k % 4 == 0:
        P1 = float(rng.uniform(200, 1500)); t1 = float(rng.uniform(1.0, 4.0)); tau = float(rng.uniform(0.05, 0.3))
        env = (lambda t, P1=P1, t1=t1, tau=tau, e0=env: e0(t) + (t >= t1) * P1 * (1 + 4 * np.exp(-np.clip(t - t1, 0, None) / tau)))
    nz = ("none", "white", "flicker+white", "lf")[k % 4]
    v, i, fs = make(f=f, base=base, loads=loads, env=env, noise=nz, nlev=0.5, seed=k)
    r = disaggregate(v, i, fs, OUT); ev = r["events"]; feats = r["features"]
    L0 = ev[~ev.status.str.startswith('Rejected')]
    p = feats["p_w"].to_numpy(); pj = _length_normalised(p, feats); sig = r["cusum"]["sigma_w"]; mind = max(cfg.min_delta_p_w, cfg.min_delta_sigma * sig)
    K, S, G = jump_statistics(pj, cfg.fit_cycles, cfg.max_jump_gap, sig, cfg.curvature_gate)
    ex = phantom_jumps(pj, K, S, G, mind, cfg.fit_cycles)
    cyc = [x for x in np.flatnonzero(np.isfinite(S) & (S >= mind)) if not ex[x]]
    cyc = [x for x in cyc if not (np.isfinite(ls := local_sigma(pj, x - LOCAL_NOISE_HALF, x + LOCAL_NOISE_HALF + 1)) and S[x] < cfg.min_delta_sigma * ls)]
    sep = cfg.fit_cycles + cfg.max_jump_gap
    wex = [x for x in cyc if np.isfinite(ks := local_k_sd(K, x, LOCAL_NOISE_HALF, sep)) and S[x] < WANDER_MARGIN * cfg.min_delta_sigma / K_WHITE_RATIO * ks]
    n_wander_ex += len(wex); big_wander_ex += sum(abs(K[x]) >= 50 for x in wex)
    cyc = [x for x in cyc if x not in wex]
    # truth check: every load switch time must have a listed row within 6 cycles
    for P_, Q_, on_, off_ in loads:
        for tt in [x for x in (on_ if on_ > 0 else None, off_) if x is not None]:
            n_truth += 1; lost_t = not np.any(np.abs(L0.time_s.to_numpy() - tt) * f <= 6)
            if lost_t: truth_lost.append(f'run {k} f={f} base={base} nz={nz} P={P_:.0f} t={tt:.3f}')
    # local maxima (NMS within fit cycles)
    cyc.sort(key=lambda x: -S[x]); kept = []
    for x in cyc:
        if all(abs(x - y) > cfg.fit_cycles for y in kept): kept.append(x)
    L = ev[~ev.status.str.startswith("Rejected")]; lc = (L.time_s.to_numpy() * f)
    soft = [(row.change_cycle, row.post_start) for row in L.itertuples() if "soft transition" in row.status]
    for x in kept:
        tot += 1
        if np.any(np.abs(lc - x) <= 5) or any(a - 2 <= x <= b + 2 for a, b in soft): continue
        st = ev[(ev.change_cycle - x).abs() <= 5].status.tolist()
        miss += 1; out.append(f"run {k} f={f} base={base} nz={nz} jump cycle {x} K={K[x]:+.1f} S={S[x]:.1f} min_dp={mind:.1f}: no listed row; table statuses nearby: {st}")
OUT.unlink(missing_ok=True)
print(f"significant (non-excluded, NMS) jumps: {tot}; without a listed row within 5 cycles: {miss}"); print("\n".join(out))
print(f"jump cycles excluded by the R5 wander rule: {n_wander_ex} (|K| >= 50 W: {big_wander_ex})")
print(f"true load switches: {n_truth}; without a listed row within 6 cycles: {len(truth_lost)}"); print("\n".join(truth_lost))
