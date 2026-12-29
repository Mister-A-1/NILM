"""FP/FN cause analysis of the GT evaluation (tolerance 3 cycles, listed and verified sets).
Usage: gt_analysis.py GT_DIR. Writes GT_DIR/cause_analysis.csv and prints tables. Classes (per error):
FN: 'det_other_dir_near' (a detection of the opposite direction within 3 cycles), 'det_same_dir_late'
(same direction 3 cycles - 1 s away, unmatched), 'no_det_within_1s'; FP: 'gt_other_dir_near',
'gt_same_dir_within_1s' (matched or not), 'no_gt_within_1s'."""
import sys, numpy as np, pandas as pd
D = sys.argv[1]
m = pd.read_csv(f"{D}/matches.csv"); pr = pd.read_csv(f"{D}/per_recording.csv")
m["marker_flags"] = m["marker_flags"].fillna(""); pr["marker_flags"] = pr["marker_flags"].fillna("")
def grp(f):
    if not f: return "no_flags"
    return "+".join(sorted(x.replace("on_off_index_out_of_range", "out_of_range").replace("status_event_count_mismatch", "status_mismatch") for x in f.split(";")))
rows = []
for name in ("listed", "verified"):
    a = m[(m.set == name) & (m.tol_cycles == 3)]
    for rec, g in a.groupby("recording"):
        f = pr[(pr.recording == rec)].f_meas_hz.iloc[0]; tol = 3 / f
        dets = g[g.kind != "FN"][["det_time_s", "det_event"]].dropna()
        gts = g[g.kind != "FP"][["gt_time_s", "gt_event"]].dropna()
        for _, r in g[g.kind == "FN"].iterrows():
            dt = dets.det_time_s - r.gt_time_s
            opp = dets[(dt.abs() <= tol) & (dets.det_event != r.gt_event)]
            same = g[(g.kind == "FP") & (g.det_event == r.gt_event) & ((g.det_time_s - r.gt_time_s).abs() <= 1.0)]
            cls = "det_other_dir_near" if len(opp) else ("det_same_dir_late" if len(same) else "no_det_within_1s")
            rows.append(dict(set=name, recording=rec, flag_group=grp(r.marker_flags), kind="FN", cls=cls, event=r.gt_event, label=r.gt_label, t=r.gt_time_s, status=""))
        for _, r in g[g.kind == "FP"].iterrows():
            dt = gts.gt_time_s - r.det_time_s
            opp = gts[(dt.abs() <= tol) & (gts.gt_event != r.det_event)]
            same = gts[(dt.abs() <= 1.0) & (gts.gt_event == r.det_event)]
            cls = "gt_other_dir_near" if len(opp) else ("gt_same_dir_within_1s" if len(same) else "no_gt_within_1s")
            st = str(r.det_status)
            st = "Verified" if st == "Verified" else ("cancel pair" if "cancelling ON/OFF" in st else ("soft" if "soft transition" in st else ("multi/close" if any(k in st for k in ("multiple", "closely", "split", "inside transition", "merged")) else ("transient" if "transient" in st else "other Uncertain"))))
            rows.append(dict(set=name, recording=rec, flag_group=grp(r.marker_flags), kind="FP", cls=cls, event=r.det_event, label="", t=r.det_time_s, status=st, dp=r.det_dp_w))
c = pd.DataFrame(rows); c.to_csv(f"{D}/cause_analysis.csv", index=False)
pd.set_option("display.width", 250)
p3 = pr[pr.tol_cycles == 3].assign(flag_group=lambda d: d.marker_flags.map(grp))
for name in ("listed", "verified"):
    q = p3[p3.set == name].groupby("flag_group")[["recording", "n_gt_valid", "n_det", "tp", "fp", "fn"]].agg({"recording": "count", "n_gt_valid": "sum", "n_det": "sum", "tp": "sum", "fp": "sum", "fn": "sum"})
    q["precision"] = (q.tp / (q.tp + q.fp)).round(3); q["recall"] = (q.tp / (q.tp + q.fn)).round(3)
    print(f"== {name}: by marker-flag group"); print(q.to_string())
    x = c[c.set == name]
    print(f"== {name}: FN classes (no_flags / flagged)"); print(pd.crosstab(x[x.kind == "FN"].cls, x[x.kind == "FN"].flag_group == "no_flags").to_string())
    print(f"== {name}: FP classes x status (no_flags only)"); y = x[(x.kind == "FP") & (x.flag_group == "no_flags")]; print(pd.crosstab(y.cls, y.status).to_string())
    z = x[(x.kind == "FN") & (x.flag_group == "no_flags")]
    print(f"== {name}: FN by label (no_flags), top"); print(z.groupby(["label", "event"]).size().sort_values(ascending=False).head(12).to_string())
