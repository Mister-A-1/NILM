"""Row-by-row comparison of the real-recording event rows: Round 4 (auditor CSV) vs Round 5.
Usage: compare_real.py R4_CSV R5_CSV OUT_CSV. Rows are paired per recording by nearest timestamp
(within 0.05 s, same direction); unpaired rows are listed as only_r4 / only_r5."""
import sys
import pandas as pd

a, b = pd.read_csv(sys.argv[1]), pd.read_csv(sys.argv[2])
out, used = [], set()
for _, r in a.iterrows():
    c = b[(b.recording == r.recording) & ~b.index.isin(used)]
    c = c[(c["Timestamp (s)"] - r["Timestamp (s)"]).abs() <= 0.05]
    c = c.loc[(c["Timestamp (s)"] - r["Timestamp (s)"]).abs().sort_values().index]
    if len(c):
        m = c.iloc[0]; used.add(c.index[0])
        out.append(dict(recording=r.recording, kind="paired", t_r4=r["Timestamp (s)"], t_r5=m["Timestamp (s)"],
                        event_r4=r.Event, event_r5=m.Event, dp_r4=r["dP (W)"], dp_r5=m["dP (W)"],
                        d_dp=m["dP (W)"] - r["dP (W)"], dq_r4=r["dQ (var)"], dq_r5=m["dQ (var)"],
                        dirms_r4=r["dIrms (A)"], dirms_r5=m["dIrms (A)"], status_r4=r.Status, status_r5=m.Status,
                        same_status=(r.Status == m.Status) or (pd.isna(r.Status) and pd.isna(m.Status))))
    else:
        out.append(dict(recording=r.recording, kind="only_r4", t_r4=r["Timestamp (s)"], event_r4=r.Event,
                        dp_r4=r["dP (W)"], status_r4=r.Status))
for k, m in b[~b.index.isin(used)].iterrows():
    out.append(dict(recording=m.recording, kind="only_r5", t_r5=m["Timestamp (s)"], event_r5=m.Event,
                    dp_r5=m["dP (W)"], status_r5=m.Status))
o = pd.DataFrame(out).sort_values(["recording", "t_r4"]).reset_index(drop=True)
o.to_csv(sys.argv[3], index=False)
p = o[o.kind == "paired"]
print(f"rows r4 {len(a)}, r5 {len(b)}; paired {len(p)}, only_r4 {sum(o.kind == 'only_r4')}, only_r5 {sum(o.kind == 'only_r5')}")
print(f"direction changes {int((p.event_r4 != p.event_r5).sum())}; status changes {int((~p.same_status).sum())}; "
      f"max |d dP| {p.d_dp.abs().max():.2f} W; max |dt| {(p.t_r5 - p.t_r4).abs().max():.4f} s")
print(f"Verified r4 {int((a.Status == 'Verified').sum())}, r5 {int((b.Status == 'Verified').sum())}")
for _, r in o[(o.kind != "paired") | ~o.same_status.fillna(False).astype(bool) | (o.d_dp.abs() > 0.5)].iterrows():
    print(r.recording, r.kind, r.get("t_r4"), r.get("t_r5"), r.get("dp_r4"), r.get("dp_r5"), "|", r.get("status_r4"), "->", r.get("status_r5"))
