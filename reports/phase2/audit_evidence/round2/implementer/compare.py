import sys
import pandas as pd
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 20); pd.set_option("display.max_colwidth", 75)
base, new = sys.argv[1], sys.argv[2]
cols = ["cusum_change_cycle", "change_cycle", "time_s", "event", "dp_w", "abrupt_dp_w", "status"]
for rid in (1877, 1878, 2000, 2200, 2452):
    a = pd.read_csv(f"{base}/events_{rid}.csv")[cols]; b = pd.read_csv(f"{new}/events_{rid}.csv")[cols]
    print(f"===== {rid}  BEFORE"); print(a.round(3).to_string()); print(f"----- {rid}  AFTER"); print(b.round(3).to_string())
