"""Evaluation-side check of the markers: the level change of P at each valid marker of the given
recordings (median of cycles [c+3, c+13) minus median of [c-13, c-3), c = marker cycle), with the
recording's detector min dP. Classifies the GT errors of cause_analysis.csv. Usage: gt_marker_step.py GT_DIR."""
import sys, numpy as np, pandas as pd
from phase2.dataset_loader import load_aggregate_recording
from phase2.features import cycle_features
from phase2.cusum import detect_changes
from phase2_eval.ground_truth import load_markers, open_master
D = sys.argv[1]
c = pd.read_csv(f"{D}/cause_analysis.csv"); c = c[(c.set == "listed")]
pr = pd.read_csv(f"{D}/per_recording.csv")
recs = sorted(set(c.recording))
out = []
with open_master("c:/Users/Lenovo/Documents/uni/fyp/NILM/datasets/processed/nilm_master.h5") as ds:
    for r in ([] if len(sys.argv) > 2 else recs):
        v, i, fs = load_aggregate_recording(int(r)); f, _ = cycle_features(v, i, fs); p = f.p_w.to_numpy()
        st = f.start_sample.to_numpy(); sig = detect_changes(p)[1]["sigma_w"]; mind = max(5.0, 8 * sig)
        mk, _ = load_markers(ds, int(r))
        for _, m in mk[mk.valid].iterrows():
            k = int(np.searchsorted(st, m["sample"], side="right") - 1)
            if k - 13 < 0 or k + 13 > p.size: step = np.nan
            else: step = float(np.median(p[k + 3:k + 13]) - np.median(p[k - 13:k - 3]))
            out.append(dict(recording=r, t=round(m.time_s, 6), event=m.event, label=m.label, step_w=step, min_dp_w=mind))
s = pd.DataFrame(out)
if len(sys.argv) > 2: s = pd.read_csv(f"{D}/marker_steps.csv")
s.to_csv(f"{D}/marker_steps.csv", index=False)
fn = c[c.kind == "FN"].merge(s, on=["recording", "event", "label"], how="left")
fn = fn[(fn.t_x - fn.t_y).abs() < 1e-5]
def why(r):
    if not np.isfinite(r.step_w): return "marker at recording edge"
    if np.sign(r.step_w) != (1 if r.event == "ON" else -1) or abs(r.step_w) < r.min_dp_w:
        return "no level change of the marked direction >= min dP at the marker"
    return "level change present (detector miss or offset)"
fn["reason"] = fn.apply(why, axis=1)
fn.to_csv(f"{D}/fn_marker_steps.csv", index=False)
pd.set_option("display.width", 250)
print(pd.crosstab([fn.flag_group == "no_flags", fn.reason], fn.cls).to_string())
ok = s.merge(c[c.kind == "FN"][["recording", "t"]], on=["recording", "t"], how="left", indicator=True)
flagged = set(pr[pr.marker_flags.fillna("") != ""].recording)
s["flagged"] = s.recording.isin(flagged)
s["consistent"] = s.apply(lambda r: np.isfinite(r.step_w) and np.sign(r.step_w) == (1 if r.event == "ON" else -1) and abs(r.step_w) >= r.min_dp_w, axis=1)
print("markers with a level change of the marked direction >= min dP (recordings with any error):")
print(s.groupby("flagged").consistent.agg(["mean", "size"]).to_string())
x = fn[(fn.flag_group == "no_flags") & (fn.reason.str.startswith("level"))]
print("clean-recording FN with a real level change: |step| quantiles", x.step_w.abs().quantile([.1, .5, .9]).round(1).to_dict())
print(x.groupby(["label", "cls"]).size().sort_values(ascending=False).head(10).to_string())
# slow changes: level 30-60 cycles after vs 60-30 cycles before the marker, for the clean-recording
# FN without a step in the short window (soft or slow loads vs no change at all)
y = fn[(fn.flag_group == "no_flags") & fn.reason.str.startswith("no level")].copy()
long = []
for r, g in y.groupby("recording"):
    v, i, fs = load_aggregate_recording(int(r)); f, _ = cycle_features(v, i, fs); p = f.p_w.to_numpy(); st = f.start_sample.to_numpy()
    for _, row in g.iterrows():
        k = int(np.searchsorted(st, row.t_x * fs, side="right") - 1)
        ok = k - 60 >= 0 and k + 60 <= p.size
        long.append(float(np.median(p[k + 30:k + 60]) - np.median(p[k - 60:k - 30])) if ok else np.nan)
y["step_long_w"] = long
sgn = np.where(y.event == "ON", 1, -1)
y["long_class"] = np.where(~np.isfinite(y.step_long_w), "edge", np.where((np.sign(y.step_long_w) == sgn) & (y.step_long_w.abs() >= y.min_dp_w), "slow/soft change of the marked direction (0.5-1 s)", "no change of the marked direction within 1 s"))
y.to_csv(f"{D}/fn_clean_long_window.csv", index=False)
print(pd.crosstab([y.label, y.event], y.long_class).to_string())
print(pd.crosstab(y.long_class, y.cls).to_string())
print("|short step| quantiles of these FN:", y.step_w.abs().quantile([.5, .9]).round(2).to_dict(), "min dP median", round(y.min_dp_w.median(), 2))
