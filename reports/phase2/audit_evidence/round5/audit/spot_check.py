"""Hand spot-check of matches.csv on 10 recordings: raw markers (Phase 1 reader, sample index -> s), listed detections
(matches.csv TP/FP rows) and per-cycle P medians 0.2 s before / after each marker."""
import sys
import numpy as np, pandas as pd
sys.path.append("C:/Users/Lenovo/Documents/uni/fyp/NILM/src")
from nilm_data.loader import NILMDataset
from phase2.features import cycle_features
EV = sys.argv[1]; m = pd.read_csv(EV + "/matches.csv"); m = m[(m.set == "listed") & (m.tol_cycles == 3)]
RIDS = [1880, 1937, 1994, 2051, 2120, 2300, 1934, 2010, 2232, 2401]
with NILMDataset("C:/Users/Lenovo/Documents/uni/fyp/NILM/datasets/processed/nilm_master.h5") as ds:
    for rid in RIDS:
        name = f"recording_{rid:04d}"; meta = ds.metadata(name); v, i = ds.waveforms(name)
        f, _ = cycle_features(np.asarray(v), np.asarray(i), 30000.0); p = f.p_w.to_numpy(); t = f.start_sample.to_numpy() / 30000.0
        g = m[m.recording == rid]; fl = [x for x in meta.get("quality_flags", []) if "marker" in x or "status" in x or "range" in x]
        print(f"\n### {rid} n={meta['n_samples']} fs={meta['sampling_rate_hz']} flags={fl} labels={meta.get('labels')}")
        for k, a in enumerate(ds.appliances(name)):
            for ev, idx in (("ON", a.on_indices), ("OFF", a.off_indices)):
                for x in np.asarray(idx).tolist():
                    ts = x / 30000.0; c = int(np.searchsorted(t, ts)) - 1
                    pre = np.median(p[max(c - 13, 0):max(c - 1, 1)]) if c > 1 else np.nan; post = np.median(p[c + 2:c + 14]) if c + 14 < p.size else np.nan
                    hit = g[(g.kind != "FP") & (g.gt_appliance == k) & (g.gt_event == ev) & ((g.gt_time_s - ts).abs() < 1e-5)]
                    tag = "INVALID(out of range)" if not (0 <= x < meta["n_samples"]) else (hit.kind.iloc[0] + (f" det {hit.det_time_s.iloc[0]:.4f} {hit.det_event.iloc[0]} {hit.det_dp_w.iloc[0]:+.1f} [{str(hit.det_status.iloc[0])[:40]}] dt={hit.dt_ms.iloc[0]:+.1f} ms" if hit.kind.iloc[0] == "TP" else "") if len(hit) else "NOT IN matches.csv")
                    print(f"  marker app{k} {a.attrs.get('type','')[:18]:18s} {ev:3s} sample {x:7d} t={ts:8.4f}  P pre {pre:8.1f} post {post:8.1f} dP {post-pre:+8.1f}  -> {tag}")
        for r in g[g.kind == "FP"].itertuples():
            c = int(np.searchsorted(t, r.det_time_s)) - 1; dp = np.median(p[c + 2:c + 14]) - np.median(p[max(c - 13, 0):max(c - 1, 1)])
            print(f"  FP det {r.det_time_s:.4f} {r.det_event} {r.det_dp_w:+.1f} [{str(r.det_status)[:45]}] measured dP {dp:+.1f}")
