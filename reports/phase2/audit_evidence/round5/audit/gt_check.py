"""Independent check of the ground-truth evaluation (read-only; outputs to OUTDIR).
1. Markers re-read directly with the Phase 1 NILMDataset (own code, not phase2_eval) for all 575 recordings ->
   valid/invalid counts vs per_recording.csv.
2. Sample of recordings (seeded; flagged + unflagged): detector rerun, my own maximum-cardinality one-to-one
   same-direction matching (augmenting paths), my own mains-frequency estimate -> TP/FP/FN vs per_recording.csv.
3. Every FN marker (listed set, 3 cycles) and every FP row: per-cycle P level change at the marker / row
   (median of cycles c+3..c+12 minus c-12..c-3) and the largest such change within +-1 s.
Usage: gt_check.py OUTDIR EVALDIR"""
import sys, json
from pathlib import Path
import numpy as np, pandas as pd
sys.path.append("C:/Users/Lenovo/Documents/uni/fyp/NILM/src")
from nilm_data.loader import NILMDataset
from phase2.features import cycle_features
from phase2.disaggregation import disaggregate
OUT, EV = Path(sys.argv[1]), Path(sys.argv[2]); MASTER = Path("C:/Users/Lenovo/Documents/uni/fyp/NILM/datasets/processed/nilm_master.h5")
pr = pd.read_csv(EV / "per_recording.csv"); pr3 = pr[pr.tol_cycles == 3]; mt = pd.read_csv(EV / "matches.csv")
mt3 = mt[(mt.tol_cycles == 3) & (mt.set == "listed")]
def markers(ds, rid):
    name = f"recording_{rid:04d}"; meta = ds.metadata(name); n, fs = int(meta["n_samples"]), float(meta["sampling_rate_hz"])
    out = []
    for k, a in enumerate(ds.appliances(name)):
        for ev, idx in (("ON", a.on_indices), ("OFF", a.off_indices)):
            for x in np.asarray(idx).tolist(): out.append((x / fs, ev, 0 <= x < n, k, x))
    return out, n, fs, meta
def max_match(gt, det, tol):
    """Maximum-cardinality bipartite matching (Kuhn) between gt and det with same direction and |dt| <= tol."""
    adj = [[d for d, (td, ed) in enumerate(det) if ed == eg and abs(td - tg) <= tol] for tg, eg in gt]
    mate = {}
    def aug(g, seen):
        for d in adj[g]:
            if d in seen: continue
            seen.add(d)
            if d not in mate or aug(mate[d], seen): mate[d] = g; return True
        return False
    return sum(aug(g, set()) for g in range(len(gt)))
res = {}
with NILMDataset(MASTER) as ds:
    # 1. marker counts
    bad = []
    for rid in range(1878, 2453):
        m, n, fs, meta = markers(ds, rid); row = pr3[(pr3.recording == rid) & (pr3.set == "listed")].iloc[0]
        nv, ni = sum(x[2] for x in m), sum(not x[2] for x in m)
        if (nv, ni) != (row.n_gt_valid, row.n_gt_invalid) or fs != 30000.0: bad.append((rid, nv, ni, int(row.n_gt_valid), int(row.n_gt_invalid), fs))
        flags = [f for f in meta.get("quality_flags", []) if f in ("on_off_index_out_of_range", "empty_on_marker", "empty_off_marker", "status_event_count_mismatch")]
        if ";".join(flags) != (row.marker_flags if isinstance(row.marker_flags, str) else ""): bad.append((rid, "flags", flags, row.marker_flags))
    res["marker_count_or_flag_mismatches"] = bad
    # 2. sample rerun with own matching
    rng = np.random.default_rng(2029)
    flagged = sorted(set(pr3[pr3.marker_flags.fillna("") != ""].recording)); clean = sorted(set(pr3[pr3.marker_flags.fillna("") == ""].recording))
    sample = sorted(rng.choice(flagged, 20, replace=False).tolist() + rng.choice(clean, 25, replace=False).tolist())
    cmp_rows = []
    for rid in sample:
        name = f"recording_{rid:04d}"; v, i = ds.waveforms(name); v, i = np.asarray(v), np.asarray(i)
        r = disaggregate(v, i, 30000.0, OUT / "tmp_gt.xlsx", recording_id=rid); sh = pd.read_excel(OUT / "tmp_gt.xlsx", sheet_name="Appliance Events")  # read back from the workbook
        feats = r["features"]; f_own = (feats.shape[0]) / ((feats.start_sample.iloc[-1] - feats.start_sample.iloc[0]) / 30000.0 + feats.n_samples.iloc[-1] / 30000.0)
        m, n, fs, meta = markers(ds, rid); gt = [(t, e) for t, e, ok, _, _ in m if ok]
        for setname in ("listed", "verified"):
            det = [(t, e) for t, e, s in zip(sh.iloc[:, 1], sh.iloc[:, 2], sh.iloc[:, 6]) if setname == "listed" or s == "Verified"]
            tp = max_match(gt, det, 3 / f_own); row = pr3[(pr3.recording == rid) & (pr3.set == setname)].iloc[0]
            cmp_rows.append(dict(recording=rid, set=setname, flagged=rid in flagged, f_own=round(f_own, 4), f_eval=row.f_meas_hz, n_det=len(det), n_det_eval=int(row.n_det),
                                 tp_own=tp, tp_eval=int(row.tp), fp_own=len(det) - tp, fp_eval=int(row.fp), fn_own=len(gt) - tp, fn_eval=int(row.fn)))
    (OUT / "tmp_gt.xlsx").unlink(missing_ok=True)
    c = pd.DataFrame(cmp_rows); c.to_csv(OUT / "gt_check_rerun.csv", index=False)
    res["rerun_sample_recordings"] = len(sample); res["rerun_rows_disagreeing"] = int(((c.tp_own != c.tp_eval) | (c.fp_own != c.fp_eval) | (c.fn_own != c.fn_eval) | (c.n_det != c.n_det_eval)).sum())
    # 3. level change at every FN marker and FP row
    lv = []
    for rid, g in mt3[mt3.kind.isin(["FN", "FP"])].groupby("recording"):
        v, i = ds.waveforms(f"recording_{rid:04d}"); f, _ = cycle_features(np.asarray(v), np.asarray(i), 30000.0)
        p = f.p_w.to_numpy(); t = (f.start_sample.to_numpy() / 30000.0)
        fq = 1 / np.median(np.diff(t)); dps = np.array([np.median(p[c + 3:c + 13]) - np.median(p[max(c - 12, 0):max(c - 2, 1)]) if 12 <= c < p.size - 13 else np.nan for c in range(p.size)])
        for row in g.itertuples():
            tt = row.gt_time_s if row.kind == "FN" else row.det_time_s; c = int(np.searchsorted(t, tt) - 1)
            win = dps[max(c - int(fq), 0): c + int(fq) + 1]
            j = int(np.nanargmax(np.abs(win))) if np.isfinite(win).any() else 0
            lv.append(dict(recording=rid, kind=row.kind, flagged=isinstance(row.marker_flags, str), time_s=tt, event=row.gt_event if row.kind == "FN" else row.det_event,
                           label=row.gt_label if row.kind == "FN" else "", det_status=row.det_status if row.kind == "FP" else "",
                           dp_at=dps[c] if 0 <= c < dps.size else np.nan, maxabs_dp_1s=win[j] if win.size else np.nan, offset_of_max_s=(j - min(c, int(fq))) / fq))
    L = pd.DataFrame(lv); L.to_csv(OUT / "gt_check_levels.csv", index=False)
json.dump(res, open(OUT / "gt_check_summary.json", "w"), indent=1, default=str); print(json.dumps(res, indent=1, default=str)[:3000])
