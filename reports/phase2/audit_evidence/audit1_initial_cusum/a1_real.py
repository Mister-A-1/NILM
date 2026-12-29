import sys, math
from pathlib import Path
import numpy as np, h5py
from openpyxl import load_workbook
OUT = Path(sys.argv[1]); ROOT = Path(sys.argv[2])
from phase2.dataset_loader import load_aggregate_recording, MASTER_PATH
from phase2 import disaggregation as D
from nilm_data.loader import NILMDataset
print("MASTER_PATH", MASTER_PATH, MASTER_PATH.resolve() == (ROOT/"datasets/processed/nilm_master.h5").resolve())

# 1. loader bit-exact vs phase1 loader + h5 access recording
accessed = []
orig_getitem = h5py.Group.__getitem__
def spy(self, name):
    accessed.append((self.name, name)); return orig_getitem(self, name)
h5py.Group.__getitem__ = spy
data = {}
for rid in (1877, 1878, 2000, 2200, 2452):
    accessed.clear()
    v, i, fs = load_aggregate_recording(rid)
    acc = sorted(set(accessed))
    h5py.Group.__getitem__ = orig_getitem
    with NILMDataset(MASTER_PATH) as ds:
        vr, ir = ds.waveforms(f"recording_{rid}")
    h5py.Group.__getitem__ = spy
    print(rid, "bitexact", v.tobytes()==vr.tobytes(), i.tobytes()==ir.tobytes(), v.dtype, fs, v.size, "accessed:", acc)
    data[rid] = (v, i, fs)
h5py.Group.__getitem__ = orig_getitem
# subset checks
for bad in (1876, 2453, 1):
    try: load_aggregate_recording(bad); print("NOT REJECTED", bad)
    except ValueError as e: print("rejected", bad, e)

# 2. runtime leakage check: h5py.File raises during disaggregate; also builtins.open
import builtins
real_File, real_open = h5py.File, builtins.open
class Boom(Exception): pass
def no_h5(*a, **k): raise Boom(f"h5py.File called {a}")
opened = []
def spy_open(f, mode="r", *a, **k):
    opened.append((str(f), mode)); return real_open(f, mode, *a, **k)
h5py.File = no_h5; builtins.open = spy_open
import phase2.dataset_loader as DL; DL.h5py.File = no_h5
res = {}
try:
    for rid,(v,i,fs) in data.items():
        v0, i0 = v.copy(), i.copy()
        res[rid] = D.disaggregate(v, i, fs, OUT/f"rec_{rid}.xlsx", recording_id=rid)
        assert np.array_equal(v, v0) and np.array_equal(i, i0)
    print("leakage runtime check: disaggregate ran with h5py.File disabled; open() calls:", sorted(set(o for o in opened if 'nilm' in o[0].lower() or o[0].endswith('.h5'))))
finally:
    h5py.File = real_File; builtins.open = real_open; DL.h5py.File = real_File

# 3. Compare with saved reports
def sheet(p):
    wb = load_workbook(p)
    names = wb.sheetnames
    summ = [r for r in wb[names[0]].iter_rows(values_only=True)]
    ev = [r for r in wb[names[1]].iter_rows(values_only=True)] if len(names)>1 else []
    return names, summ, ev
for rid in data:
    sn, ss, se = sheet(ROOT/f"reports/phase2/recording_{rid}.xlsx")
    mn, ms, me = sheet(OUT/f"rec_{rid}.xlsx")
    print(f"\n== {rid} sheets={sn} identical_summary={ss==ms} identical_events={se==me}")
    if ss!=ms:
        for a,b in zip(ss,ms):
            if a!=b: print("  DIFF", a, b)
    hdr, body = se[0], se[1:]
    print("  header", hdr)
    S = {r[0]: r[1] for r in ss[1:]}
    for r in ss[1:]: print("   ", r)
    for r in body: print("  ", r)
    ids = set(r[0] for r in body)
    sign_ok = all((r[2]=="ON") == (r[3]>0) for r in body)
    nver = sum(r[6]=="Verified" for r in body); nunc = sum(str(r[6]).startswith("Uncertain") for r in body)
    ev = res[rid]["events"]
    print(f"  ids={ids} sign_ok={sign_ok} rows={len(body)} DetectedEvents={S['Detected events']} V/U={S['Verified / Uncertain events']} counted={nver}/{nunc} rejected={S['Rejected candidates (not listed)']} cands={S['CUSUM candidates']} events_tbl_total={len(ev)} merged_n={int(ev['n_merged'].sum()) if len(ev) else 0}")
    print(ev[["change_cycle","alarm_cycle"]].to_string() if "alarm_cycle" in ev else "", )
    print(res[rid]["candidates"].to_string())
    print(ev.drop(columns=["dq_var"]).to_string())
np.save(OUT/"v1877.npy", data[1877][0]); np.save(OUT/"i1877.npy", data[1877][1])
