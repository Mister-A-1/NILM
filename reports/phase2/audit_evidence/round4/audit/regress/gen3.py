"""Audit-3 independent generator + runner (cosine convention; not derived from p2_steps.py)."""
import numpy as np
from pathlib import Path
from phase2.disaggregation import disaggregate
VR = 120.0

def make(loads=(), T=5.0, f=60.0, fs=30000.0, th0=1.234, si=0.0, sv=0.0, seed=0,
         ramps=(), soft=(), inrush=(), expo=(), wobble=(), drift=None):
    """loads (P,Q,on,off); ramps (P0,P1,t0,t1); soft (P,t0,rise_s); inrush (P,t0,mult,tau,off_t|None);
    expo (D,t0,tau) resistive exponential approach D*(1-exp(-(t-t0)/tau)); wobble (A,period_s,t0,t1);
    drift W/s (resistive, plus 50 W base)."""
    rng = np.random.default_rng(seed)
    n = int(T*fs); t = np.arange(n)/fs; w = 2*np.pi*f
    u = np.cos(w*t + th0); v = np.sqrt(2)*VR*u
    i = np.zeros(n); k = np.sqrt(2)/VR
    for P, Q, on, off in loads:
        I = np.hypot(P, Q)/VR; phi = np.arctan2(Q, P)
        m = (t >= on) & (t < (off if off is not None else np.inf))
        i += m*np.sqrt(2)*I*np.cos(w*t + th0 - phi)
    for p0, p1, t0, t1 in ramps: i += k*np.interp(t, [t0, t1], [p0, p1])*u
    for P, t0, rise in soft: i += k*P*np.clip((t-t0)/rise, 0, 1)*u
    for inr in inrush:
        P, t0, mult, tau = inr[:4]; off = inr[4] if len(inr) > 4 else None
        a = (t >= t0)*(t < (off if off is not None else np.inf))*(1 + (mult-1)*np.exp(-np.clip(t-t0, 0, None)/tau))
        i += k*P*a*u
    for D, t0, tau in expo: i += k*D*(t >= t0)*(1-np.exp(-np.clip(t-t0, 0, None)/tau))*u
    for A, per, t0, t1 in wobble: i += k*A*((t >= t0) & (t < t1))*np.sin(2*np.pi*(t-t0)/per)*u
    if drift is not None: i += k*(50 + drift*t)*u
    if si: i += rng.normal(0, si, n)
    if sv: v = v + rng.normal(0, sv, n)
    return v, i, fs

def run(out, expect=(), f=60.0, tol_cyc=2.0, **kw):
    """expect: list of (t_true, dP_true). Returns dict with per-true-event outcome and extras."""
    v, i, fs = make(f=f, **kw)
    r = disaggregate(v, i, fs, out, recording_id="synthetic")
    ev = r["events"]; shown = ev[~ev["status"].str.startswith("Rejected")].reset_index(drop=True)
    summ = {a: b for a, b, _ in r["summary_rows"]}
    used, res = set(), []
    for t0, dp in expect:
        best = None
        for j, e in shown.iterrows():
            if j in used: continue
            err = (e["time_s"] - t0)*f
            if abs(err) <= tol_cyc + 1e-9 and (best is None or abs(err) < abs(best[1])):
                best = (j, err)
        if best is None:
            near = ev[(ev["time_s"] - t0).abs()*f <= 3]
            res.append(dict(t=t0, dp=dp, found=False, why="; ".join(near["status"]) or "no candidate"))
        else:
            j, err = best; used.add(j); e = shown.loc[j]
            res.append(dict(t=t0, dp=dp, found=True, t_err=err, dp_got=e["dp_w"], dir_ok=(np.sign(e["dp_w"]) == np.sign(dp)) if np.isfinite(e["dp_w"]) else (e["event"] == ("ON" if dp > 0 else "OFF")),
                            event=e["event"], status=e["status"]))
    extras = [dict(t=e["time_s"], event=e["event"], dp=e["dp_w"], status=e["status"]) for j, e in shown.iterrows() if j not in used]
    c = r["candidates"]
    pause = int(sum(max(0, int(x.resume_cycle) - int(x.alarm_cycle) - 1) for x in c.itertuples() if x.backward == 0 and x.resume_cycle < len(r["features"])))
    rows_ok = summ["Detected events"] == len(shown) and int(summ["Rejected candidates (not listed)"]) == len(ev) - len(shown)
    return dict(res=res, extras=extras, ev=ev, summ=summ, pause_actual=pause,
                pause_reported=summ["Cycles not monitored (settling after alarms)"], rows_ok=rows_ok, sigma=r["cusum"]["sigma_w"])

def fmt(name, r):
    s = [f"{name}"]
    for x in r["res"]:
        if x["found"]:
            s.append(f"  [{x['dp']:+.0f}W@{x['t']:.3f}] {x['event']} terr={x['t_err']:+.2f} dP={x['dp_got']:+.2f} {'' if x['dir_ok'] else 'WRONG-DIR '}<{x['status']}>")
        else:
            s.append(f"  [{x['dp']:+.0f}W@{x['t']:.3f}] MISSED <{x['why']}>")
    for e in r["extras"]:
        s.append(f"  EXTRA t={e['t']:.3f} {e['event']} dP={e['dp']:+.2f} <{e['status']}>")
    if r["pause_actual"] != r["pause_reported"] or not r["rows_ok"]:
        s.append(f"  SUMMARY-MISMATCH pause actual={r['pause_actual']} reported={r['pause_reported']} rows_ok={r['rows_ok']}")
    return "\n".join(s)
