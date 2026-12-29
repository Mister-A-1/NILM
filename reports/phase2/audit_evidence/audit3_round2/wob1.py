import sys; sys.path.insert(0, sys.argv[1]); from gen3 import run
from pathlib import Path
import pandas as pd; pd.set_option("display.width", 250); pd.set_option("display.max_colwidth", 80)
r = run(Path(sys.argv[1]) / "w1.xlsx", T=6.0, loads=[(200, 0, 0, None)], wobble=[(10, 1.2, 1.0, 5.0)])
print(r["ev"][["cusum_change_cycle", "change_cycle", "time_s", "event", "dp_w", "abrupt_dp_w", "pre_start", "post_start", "status"]].to_string())
