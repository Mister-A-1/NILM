import sys
import pandas as pd
from phase2.dataset_loader import load_aggregate_recording
from phase2.disaggregation import disaggregate
import os; from pathlib import Path; from phase2.run import REPORTS_DIR; REPORTS_DIR = Path(os.environ.get("OUT_DIR", REPORTS_DIR))
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 20); pd.set_option("display.max_colwidth", 70)
for rid in map(int, sys.argv[1:]):
    v, i, fs = load_aggregate_recording(rid)
    r = disaggregate(v, i, fs, REPORTS_DIR / f"recording_{rid:04d}.xlsx", recording_id=rid)
    print(f"===== {rid}")
    for field, value, unit in r["summary_rows"]:
        print(f"  {field:45s} {value} {unit}")
    e = r["events"]
    cols = ["change_cycle", "cusum_change_cycle", "n_merged", "time_s", "event", "dp_w", "dq_var", "dirms_a", "abrupt_dp_w", "pre_start", "post_start", "status"]
    print(e[cols].round(3).to_string())
