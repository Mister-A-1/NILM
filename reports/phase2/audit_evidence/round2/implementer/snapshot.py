import sys
from pathlib import Path
import pandas as pd
from phase2.dataset_loader import load_aggregate_recording
from phase2.disaggregation import disaggregate
out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
for rid in (1877, 1878, 2000, 2200, 2452):
    v, i, fs = load_aggregate_recording(rid)
    r = disaggregate(v, i, fs, out / f"recording_{rid}.xlsx", recording_id=rid)
    r["events"].to_csv(out / f"events_{rid}.csv", index=False)
    pd.DataFrame(r["summary_rows"], columns=["field", "value", "unit"]).to_csv(out / f"summary_{rid}.csv", index=False)
    print(rid, len(r["events"]), r["verification"]["n_verified"], r["verification"]["n_uncertain"], r["verification"]["n_rejected"])
