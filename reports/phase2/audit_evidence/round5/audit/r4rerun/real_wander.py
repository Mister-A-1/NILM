"""Real-recording level wander: for every 60-cycle window with no jump (ptp of first differences small), the spread of its
six 10-cycle block medians, compared with the soft-start stability limit tol/2 (tol = max(3 W, 6 sigma, 6 local sigma))."""
import sys, numpy as np
from pathlib import Path
sys.path.append("C:/Users/Lenovo/Documents/uni/fyp/NILM/src")
from nilm_data.loader import NILMDataset
from phase2.features import cycle_features
from phase2.events import local_sigma
_length_normalised = lambda p, f: p  # R5: p_w already length-corrected
from phase2.cusum import detect_changes
with NILMDataset(Path("C:/Users/Lenovo/Documents/uni/fyp/NILM/datasets/processed/nilm_master.h5")) as ds:
    for rid in (1877, 1878, 2000, 2200, 2452):
        v, i = ds.waveforms(f"recording_{rid}"); f, _ = cycle_features(np.asarray(v), np.asarray(i), 30000.0)
        p = _length_normalised(f["p_w"].to_numpy(), f); sig = detect_changes(f["p_w"].to_numpy())[1]["sigma_w"]
        spreads, lims = [], []
        for a in range(0, p.size - 60, 10):
            w = p[a:a + 60]
            if np.max(np.abs(np.diff(w))) > 3: continue  # skip windows containing a change
            med = [np.median(w[j:j + 10]) for j in range(0, 60, 10)]
            spreads.append(np.ptp(med)); ls = local_sigma(p, a, a + 60); lims.append(max(3, 6 * sig, 6 * ls) / 2)
        spreads, lims = np.array(spreads), np.array(lims)
        print(f"{rid}: quiet 1-s windows {spreads.size}; block-median spread median {np.median(spreads):.3f} W, 95th pct {np.percentile(spreads,95):.3f} W, "
              f"max {spreads.max():.3f} W; limit tol/2 median {np.median(lims):.2f} W; windows failing {np.mean(spreads > lims):.3f}")
