"""Independent auditor synthetic generator (cosine convention, arbitrary freq/phase, optional harmonics)."""
import sys, numpy as np, warnings
from pathlib import Path
from phase2.disaggregation import disaggregate
OUT = Path(sys.argv[1])
VR = 120.0

def make(loads, T=6.0, f=60.0, fs=30000.0, th0=1.234, si=0.0, sv=0.0, wander=0.0, seed=0, ramp=None):
    """loads: list of (P_W, Q_var, t_on, t_off, h3_frac). Current phasor from P,Q at VR."""
    rng = np.random.default_rng(seed)
    n = int(T*fs); t = np.arange(n)/fs; w = 2*np.pi*f
    v = np.sqrt(2)*VR*np.cos(w*t + th0)
    i = np.zeros(n)
    for P, Q, on, off, h3 in loads:
        S = np.hypot(P, Q); I = S/VR; phi = np.arctan2(Q, P)
        m = (t >= on) & (t < (off if off is not None else np.inf))
        i += m*np.sqrt(2)*I*(np.cos(w*t + th0 - phi) + h3*np.cos(3*(w*t+th0)+0.7))
    if ramp is not None:  # (P_start, P_end, t0, t1) resistive ramp
        p0, p1, t0, t1 = ramp
        Pr = np.interp(t, [t0, t1], [p0, p1])
        i += np.sqrt(2)*(Pr/VR)*np.cos(w*t+th0)
    if wander:
        i *= 1 + wander*np.convolve(rng.normal(size=n), np.ones(3000)/np.sqrt(3000), "same")
    if si: i += rng.normal(0, si, n)
    if sv: v += rng.normal(0, sv, n)
    return v, i, fs

def truth_state(loads, tt):
    Ph = 0j; P = Q = 0.0; h3 = 0.0
    for p, q, on, off, h in loads:
        if on <= tt < (off if off is not None else np.inf):
            I = np.hypot(p, q)/VR; phi = np.arctan2(q, p)
            Ph += I*np.exp(-1j*phi); P += p; Q += q; h3 += I*h  # same-phase 3rd harmonics add linearly
    return P, Q, np.sqrt(abs(Ph)**2 + h3**2)

def true_events(loads, T):
    ev = []
    for p, q, on, off, h in loads:
        if on > 0: ev.append((on, +1))
        if off is not None and off < T: ev.append((off, -1))
    out = []
    for te, _ in sorted(ev):
        a = truth_state(loads, te - 1e-6); b = truth_state(loads, te + 1e-6)
        out.append((te, b[0]-a[0], b[1]-a[1], b[2]-a[2]))
    return out

rows = []
def run(name, loads, T=6.0, f=60.0, **kw):
    v, i, fs = make(loads, T=T, f=f, **kw)
    r = disaggregate(v, i, fs, OUT/"synth.xlsx", recording_id=name)
    ev = r["events"]; shown = ev[~ev["status"].str.startswith("Rejected")]
    te = true_events(loads, T)
    matched = set(); lines = []
    for t0, dp, dq, di in te:
        if len(shown):
            j = int(np.argmin(np.abs(shown["time_s"].to_numpy() - t0)))
            e = shown.iloc[j]
            if abs(e["time_s"] - t0) <= 3/f:
                matched.add(j)
                lines.append(f"   true t={t0:.4f} dP={dp:+.1f} dQ={dq:+.1f} dI={di:+.4f} | got {e['event']} t_err={(e['time_s']-t0)*f:+.2f}cyc "
                             f"dP_err={e['dp_w']-dp:+.2f} dQ_err={(e['dq_var']-dq):+.2f} dI_err={e['dirms_a']-di:+.4f} [{e['status']}]")
                continue
        lines.append(f"   true t={t0:.4f} dP={dp:+.1f}  MISSED")
    extras = [shown.iloc[j] for j in range(len(shown)) if j not in matched]
    for e in extras:
        lines.append(f"   EXTRA t={e['time_s']:.4f} {e['event']} dP={e['dp_w']:+.2f} [{e['status']}]")
    sig = r["cusum"]["sigma_w"]
    print(f"{name}: true={len(te)} cands={r['cusum']['n_candidates']} shown={len(shown)} rejected={r['verification']['n_rejected']} "
          f"missed={sum('MISSED' in l for l in lines)} extra={len(extras)} sigma={sig:.3f} f_est={r['windowing']['estimated_frequency_hz']:.3f} winPASS={r['windowing']['consistent']}")
    for l in lines: print(l)
    return r, len(extras), sum('MISSED' in l for l in lines)

NZ = dict(si=0.05, sv=0.3)
run("S1 +500W step (Q=200)", [(100, 0, 0, None, 0), (500, 200, 2.0137, None, 0)])
run("S2 -800W step (Q=-150 capacitive)", [(100, 0, 0, None, 0), (800, -150, 0, 3.3011, 0)])
for dp in (6, 10, 12, 15, 20):
    run(f"S3 small +{dp}W ON/OFF clean", [(300, 50, 0, None, 0), (dp, 0, 2.0071, 4.0119, 0)])
for dp in (10, 15, 20):
    for seed in (0, 1, 2):
        run(f"S4 small {dp}W noisy seed{seed}", [(300, 50, 0, None, 0), (dp, 0, 2.0071, 4.0119, 0)], seed=seed, **NZ)
run("S6 multiple 6 events noisy", [(80, 0, 0, None, 0), (1200, 300, 0.7, 4.1, 0), (60, 25, 1.5, 3.3, 0.3), (400, 0, 2.4, 5.2, 0)], seed=3, **NZ)
run("S6b harmonic load ON/OFF", [(150, 0, 0, None, 0), (200, 80, 1.5, 4.0, 0.4)])
for tb in (0.05, 0.15, 0.30, 0.45):
    run(f"S7 boundary start t={tb}", [(100, 0, 0, None, 0), (300, 0, tb, None, 0)])
for tb in (5.95, 5.90, 5.80):
    run(f"S7 boundary end t={tb}", [(100, 0, 0, None, 0), (300, 0, tb, None, 0)])
for nc in (1, 3, 8):
    run(f"S8 spike {nc} cycles 900W", [(200, 0, 0, None, 0), (900, 0, 2.0, 2.0 + nc/60, 0)])
for gap in (3, 8, 15, 17, 20, 25, 30, 45, 70):
    run(f"S9 two ON steps gap {gap} cyc", [(100, 0, 0, None, 0), (300, 0, 2.0, None, 0), (200, 0, 2.0 + gap/60, None, 0)])
run("S9b ON then OFF of same load 20 cyc apart", [(100, 0, 0, None, 0), (300, 0, 2.0, 2.0 + 20/60, 0)])
run("S10 59.95 Hz", [(100, 0, 0, None, 0), (400, 100, 2.0, 4.0, 0)], f=59.95)
run("S10 50 Hz", [(100, 0, 0, None, 0), (400, 100, 2.0, 4.0, 0)], f=50.0)
run("S11 slow ramp 120->90 W over 3 s (no switching)", [(5, 0, 0, None, 0)], ramp=(120, 90, 1.5, 4.5))
run("S11b slow ramp 0->40 W over 2 s (no switching)", [(50, 0, 0, None, 0)], ramp=(0, 40, 2.0, 4.0))

print("\n== False alarms on long flat signals (60 s each)")
tot = {}
for label, kw in (("white noise si=0.05 sv=0.3", NZ), ("white si=0.2", dict(si=0.2)), ("wander 0.3% + white", dict(wander=0.003, **NZ)), ("clean", {})):
    fa_c = fa_s = 0
    for seed in range(5):
        v, i, fs = make([(400, 120, 0, None, 0)], T=60.0, seed=seed, **kw)
        r = disaggregate(v, i, fs, OUT/"flat.xlsx")
        ev = r["events"]
        fa_c += r["cusum"]["n_candidates"]; fa_s += int((~ev["status"].str.startswith("Rejected")).sum()) if len(ev) else 0
    print(f"  {label}: 5 x 60 s = 18000 cycles -> CUSUM candidates={fa_c}, reported events={fa_s}, sigma(last)={r['cusum']['sigma_w']:.3f}")
