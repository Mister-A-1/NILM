"""Summarise r4_<FAM>.csv files: outcomes, statuses, bad Verified rows, wrong-sign rows, extras."""
import sys, glob, pandas as pd
pd.set_option("display.width", 250); pd.set_option("display.max_colwidth", 140); pd.set_option("display.max_rows", 400)
for f in sorted(glob.glob(sys.argv[1] + "/r4_*.csv")):
    d = pd.read_csv(f); fam = d.fam.iloc[0]; T = d[d.kind == "truth"].copy(); X = d[d.kind == "extra"]
    print(f"\n######## {fam}: runs={d.case.nunique()} truths={len(T)}")
    print("truth outcomes:", T.outcome.value_counts().to_dict())
    F = T[T.outcome != "lost"]
    print("found status:", F.status.str.split(":").str[0].value_counts().to_dict(), "wrong sign:", int((F.sign_ok == False).sum()))
    bad = d[d.outcome.str.startswith("V_")]
    print("bad Verified rows:", len(bad), "of Verified", int((d.status == "Verified").sum()))
    if len(bad): print(bad[["case", "t", "dp", "outcome"]].to_string())
    ws = F[F.sign_ok == False]
    if len(ws): print("wrong-sign truths:\n" + ws[["case", "true_dp", "dp", "status"]].to_string())
    print("extras:", len(X), X.status.str.split(":").str[0].value_counts().to_dict())
