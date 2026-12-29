"""Re-audit: independent generator (cosine convention), ramps, soft starts, inrush, drift, early events."""
import sys, numpy as np
from pathlib import Path
from openpyxl import load_workbook
from phase2.disaggregation import disaggregate
OUT = Path(sys.argv[1]); VR = 120.0

def make(loads=(), T=6.0, f=60.0, fs=30000.0, th0=1.234, si=0.0, sv=0.0, wander=0.0, seed=0,
         ramps=(), soft=(), inrush=(), drift=None):
    """loads (P,Q,on,off); ramps (P0,P1,t0,t1) resistive; soft (P,t0,rise_s) resistive linear rise;
    inrush (P_final, t0, mult, tau) resistive with exponentially decaying extra current; drift W/s resistive from 0."""
    rng = np.random.default_rng(seed)
    n = int(T*fs); t = np.arange(n)/fs; w = 2*np.pi*f
    v = np.sqrt(2)*VR*np.cos(w*t + th0); u = np.cos(w*t+th0)
    i = np.zeros(n)
    for P, Q, on, off in loads:
        I = np.hypot(P, Q)/VR; phi = np.arctan2(Q, P)
        m = (t >= on) & (t < (off if off is not None else np.inf))
        i += m*np.sqrt(2)*I*np.cos(w*t + th0 - phi)
    for p0, p1, t0, t1 in ramps:
        i += np.sqrt(2)*(np.interp(t, [t0, t1], [p0, p1])/VR)*u
    for P, t0, rise in soft:
        i += np.sqrt(2)*(P*np.clip((t-t0)/rise, 0, 1)/VR)*u
    for P, t0, mult, tau in inrush:
        a = (t >= t0)*(1 + (mult-1)*np.exp(-(t-t0)/tau))
        i += np.sqrt(2)*(P/VR)*a*u
    if drift: i += np.sqrt(2)*(drift*t/VR)*u + np.sqrt(2)*(50/VR)*u
    if wander: i *= 1 + wander*np.convolve(rng.normal(size=n), np.ones(3000)/np.sqrt(3000), "same")
    if si: i += rng.normal(0, si, n)
    if sv: v += rng.normal(0, sv, n)
    return v, i, fs

NZ = dict(si=0.05, sv=0.3)
def run(name, expect=(), f=60.0, show_rej=True, **kw):
    """expect: list of (t_true, dP_true). Prints all events incl. rejected."""
    v, i, fs = make(f=f, **kw)
    r = disaggregate(v, i, fs, OUT/"b_synth.xlsx", recording_id=name)
    ev = r["events"]; shown = ev[~ev["status"].str.startswith("Rejected")]
    summ = {a: b for a, b, _ in r["summary_rows"]}
    print(f"{name}: cands={r['cusum']['n_candidates']} shown={len(shown)} rej={r['verification']['n_rejected']} "
          f"sigma={r['cusum']['sigma_w']:.3f} initref='{summ['Initial reference start']}' notmon={summ['Cycles not monitored (settling after alarms)']}")
    used = set()
    for t0, dp in expect:
        hit = None
        for j, e in shown.iterrows():
            if j not in used and abs(e["time_s"]-t0) <= 3/f:
                hit = j; break
        if hit is None:
            print(f"    TRUE t={t0:.4f} dP={dp:+.1f}: MISSED")
        else:
            used.add(hit); e = shown.loc[hit]
            print(f"    TRUE t={t0:.4f} dP={dp:+.1f}: {e['event']} t_err={(e['time_s']-t0)*f:+.2f}cyc dP_err={e['dp_w']-dp:+.2f} J={e['abrupt_dp_w']:+.2f} [{e['status']}]")
    for j, e in ev.iterrows():
        if j in used: continue
        tag = "rejected" if e["status"].startswith("Rejected") else "EXTRA"
        if tag == "rejected" and not show_rej: continue
        print(f"    {tag}: t={e['time_s']:.4f} cusum_cyc={e['cusum_change_cycle']} cyc={e['change_cycle']} {e['event']} dP={e['dp_w']:+.2f} J={e['abrupt_dp_w']:+.2f} [{e['status']}]")
    return r

print("=== R1 ramps (old: 120->90/3s gave 2 Uncertain OFF; 0->40/2s gave 2 Uncertain ON)")
run("ramp 120->90 W over 3 s", loads=[(5,0,0,None)], ramps=[(120, 90, 1.5, 4.5)])
run("ramp 0->40 W over 2 s", loads=[(50,0,0,None)], ramps=[(0, 40, 2.0, 4.0)])
for dP in (40, -40):
    for dur in (5.0, 2.0, 1.0, 0.5, 0.33, 0.25, 0.2, 0.15):
        base = 100 if dP > 0 else 60
        run(f"ramp {dP:+d} W over {dur}s ({dur*60:.0f} cyc, {abs(dP)/(dur*60):.2f} W/cyc)",
            loads=[(base,0,0,None)], ramps=[(0 if dP>0 else 40, 40 if dP>0 else 0, 2.0, 2.0+dur)], show_rej=False)
for seed in range(3):
    run(f"ramp 0->40/2s noisy seed{seed}", loads=[(100,0,0,None)], ramps=[(0,40,2.0,4.0)], seed=seed, **NZ, show_rej=False)
run("ramp -10 W over 5 s", loads=[(100,0,0,None)], ramps=[(10, 0, 0.5, 5.5)])

print("\n=== R2 ramp then genuine step")
run("ramp -30/2s then OFF 15W at 4.0", expect=[(4.0071, -15)], loads=[(100,0,0,None),(15,0,0,4.0071)], ramps=[(30,0,1.0,3.0)])
run("ramp +40/2s then ON 20W 0.3s after end", expect=[(3.3071, 20)], loads=[(100,0,0,None),(20,0,3.3071,None)], ramps=[(0,40,1.0,3.0)])
run("ramp +40/2s then ON 8W 0.5s after end", expect=[(3.5071, 8)], loads=[(100,0,0,None),(8,0,3.5071,None)], ramps=[(0,40,1.0,3.0)])
print("\n=== R3 step during ramp")
run("+30W step at 2.5 in 0->60/3s ramp", expect=[(2.5071, 30)], loads=[(100,0,0,None),(30,0,2.5071,None)], ramps=[(0,60,1.0,4.0)])
run("-30W step at 2.5 in 0->60/3s ramp", expect=[(2.5071, -30)], loads=[(100,0,0,None),(30,0,0,2.5071)], ramps=[(0,60,1.0,4.0)])
run("+10W step at 2.5 in 0->60/3s ramp", expect=[(2.5071, 10)], loads=[(100,0,0,None),(10,0,2.5071,None)], ramps=[(0,60,1.0,4.0)])
run("+300W step at 2.5 in 0->60/3s ramp", expect=[(2.5071, 300)], loads=[(100,0,0,None),(300,0,2.5071,None)], ramps=[(0,60,1.0,4.0)])

print("\n=== E early switching")
for t0 in (0.001, 0.01, 0.02, 3/60+0.003, 6/60+0.003, 9/60+0.003, 0.5):
    run(f"ON 300W at t={t0:.3f}", expect=[(t0, 300)], loads=[(100,0,0,None),(300,0,t0,None)])
for t0 in (0.01, 6/60+0.003):
    run(f"OFF 300W at t={t0:.3f}", expect=[(t0, -300)], loads=[(100,0,0,None),(300,0,0,t0)])
run("ON 12W at cycle 6", expect=[(6/60+0.003, 12)], loads=[(100,0,0,None),(12,0,6/60+0.003,None)])
run("ON 6W at cycle 6", expect=[(6/60+0.003, 6)], loads=[(100,0,0,None),(6,0,6/60+0.003,None)])
run("two early steps cycles 2 and 7 (+200,+100)", expect=[(2/60+0.003,200),(7/60+0.003,100)], loads=[(100,0,0,None),(200,0,2/60+0.003,None),(100,0,7/60+0.003,None)])
run("early ON cycle 4 noisy", expect=[(4/60+0.003, 50)], loads=[(100,0,0,None),(50,0,4/60+0.003,None)], seed=1, **NZ)
run("recording starts in inrush tail (no switch)", inrush=[(300, 0.0, 4, 0.1)], loads=[(100,0,0,None)])

print("\n=== F off-nominal frequency")
for f in (50.0, 59.95):
    run(f"{f} Hz multi-event noisy", f=f, expect=[(1.0, 400), (2.0, 60), (3.0, -400), (4.0, -60)],
        loads=[(100,0,0,None),(400,100,1.0,3.0),(60,30,2.0,4.0)], seed=2, **NZ)
    run(f"{f} Hz small 10 W", f=f, expect=[(2.0, 10), (4.0, -10)], loads=[(300,40,0,None),(10,0,2.0,4.0)], seed=0, **NZ)

print("\n=== S small switches")
for dp in (6, 8, 10, 15, 20):
    run(f"{dp} W clean", expect=[(2.0071, dp), (4.0119, -dp)], loads=[(300,50,0,None),(dp,0,2.0071,4.0119)], show_rej=False)
    for seed in range(5):
        run(f"{dp} W noisy seed{seed}", expect=[(2.0071, dp), (4.0119, -dp)], loads=[(300,50,0,None),(dp,0,2.0071,4.0119)], seed=seed, **NZ, show_rej=False)

print("\n=== I inrush / soft start / drifting background")
for P, mult, tau in ((400, 5, 0.05), (400, 5, 0.15), (400, 3, 0.4), (50, 3, 0.1), (20, 4, 0.03), (1000, 6, 0.2)):
    run(f"inrush ON {P}W x{mult} tau={tau}", expect=[(2.0071, P)], loads=[(100,0,0,None)], inrush=[(P, 2.0071, mult, tau)])
run("inrush 400W x5 tau .15 then OFF at 4.0", expect=[(2.0071, 400), (4.0071, -400)], T=6.0, loads=[(100,0,0,None),(-400,0,4.0071,None)], inrush=[(400, 2.0071, 5, 0.15)])
for P in (10, 50, 300):
    for cyc in (2, 3, 5, 8, 10, 20):
        run(f"soft start {P}W over {cyc} cycles", expect=[(2.0071, P)], loads=[(100,0,0,None)], soft=[(P, 2.0071, cyc/60)], show_rej=True)
for drift in (3.0, 6.0, -3.0):
    for dp in (10, 20):
        run(f"step +{dp}W on drift {drift} W/s ({drift/60:.3f} W/cyc)", expect=[(3.0071, dp)], drift=drift,
            loads=[(dp,0,3.0071,None)], show_rej=True)

print("\n=== RA re-anchoring cannot move onto wrong event")
run("8W at 2.0 + 300W at 2.25 (15 cyc)", expect=[(2.0071, 8), (2.2571, 300)], loads=[(100,0,0,None),(8,0,2.0071,None),(300,0,2.2571,None)])
run("8W at 2.0 + 300W at 2.4 (24 cyc)", expect=[(2.0071, 8), (2.4071, 300)], loads=[(100,0,0,None),(8,0,2.0071,None),(300,0,2.4071,None)])
run("300W ON at 2.0 (inrush) + 30W at 2.3 (18 cyc, during settling)", expect=[(2.0071, 300), (2.3071, 30)], loads=[(100,0,0,None),(30,0,2.3071,None)], inrush=[(300, 2.0071, 5, 0.1)])
run("drift then 40W at 3.0 then 25W at 3.3", expect=[(3.0071, 40), (3.3071, 25)], drift=6.0, loads=[(40,0,3.0071,None),(25,0,3.3071,None)])
run("ramp 1-2.9s then -200W OFF at 3.0, +200W at 3.2", expect=[(3.0071, -200), (3.2071, 200)], loads=[(100,0,0,None),(200,0,0,3.0071),(200,0,3.2071,None)], ramps=[(0,30,1.0,2.9)])

print("\n=== False alarms flat 5 x 60 s")
for label, kw in (("white", NZ), ("wander 0.3%", dict(wander=0.003, **NZ)), ("clean", {})):
    c = s = 0
    for seed in range(5):
        v, i, fs = make([(400,120,0,None)], T=60.0, seed=seed, **kw)
        r = disaggregate(v, i, fs, OUT/"b_flat.xlsx"); ev = r["events"]
        c += r["cusum"]["n_candidates"]; s += int((~ev["status"].str.startswith("Rejected")).sum()) if len(ev) else 0
    print(f"  {label}: candidates={c} reported={s}")
