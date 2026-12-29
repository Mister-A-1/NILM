import pandas as pd, sys
d = pd.read_csv("r3grid.csv")
T = d[d.kind == "truth"].copy(); R = d[d.kind != "truth"]
T["st"] = T.status.fillna("").str.split(":").str[0]
print("== truth outcomes by family"); print(pd.crosstab(T.family, T.outcome))
print("== found status by family"); print(pd.crosstab(T[T.outcome=="found"].family, T[T.outcome=="found"].st))
print("== wrong dir"); print(T[(T.outcome=="found") & (T.dir_ok==False)][["case","dp","status"]].to_string())
print("== |t_err|>2"); print(T[(T.outcome=="found") & (T.t_err_cyc.abs()>2)][["case","t_err_cyc","status"]].to_string())
T["dperr"] = (T.dp - T.true_dp).abs()
big = T[(T.outcome=="found") & (T.dperr > T.true_dp.abs().clip(lower=0)*0.1 + 3)]
print("== dP err > 3W+10% (found)", len(big)); print(big[["case","true_dp","dp","status"]].to_string())
L = T[T.outcome.str.startswith("lost")]
print("== lost truths", len(L)); print(L[["case","t","true_dp","outcome"]].to_string())
print("== bad Verified rows"); print(R[R.outcome!="ok"][["case","t","dp","outcome","status"]].to_string())
X = R[R.kind=="extra"]; X = X.assign(st=X.status.str.split(":").str[0])
print("== extras by family/status"); print(pd.crosstab(X.family, X.st))
print("== Verified extras"); print(X[X.st=="Verified"][["case","t","dp","status"]].to_string())
