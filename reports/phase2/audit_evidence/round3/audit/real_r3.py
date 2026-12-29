"""Audit-R3 real-recording checks: loader, leakage (h5py + any file read blocked), regeneration, comparisons."""
import sys, builtins, io, os
from pathlib import Path
import numpy as np, pandas as pd, h5py
from openpyxl import load_workbook
OUT = Path(sys.argv[1]); ROOT = Path(sys.argv[2]); EV = ROOT / "reports/phase2/audit_evidence/round2/implementer"
from phase2.dataset_loader import load_aggregate_recording, MASTER_PATH
from nilm_data.loader import NILMDataset
import phase2.dataset_loader as DL, phase2.disaggregation as D
RIDS = (1877, 1878, 2000, 2200, 2452)
data = {}
for rid in RIDS:
    v, i, fs = load_aggregate_recording(rid)
    with NILMDataset(MASTER_PATH) as ds: vr, ir = ds.waveforms(f"recording_{rid}")
    print(rid, "bit-exact", v.tobytes() == vr.tobytes() and i.tobytes() == ir.tobytes(), fs, v.size)
    data[rid] = (v, i, fs)
for bad in (1876, 2453):
    try: load_aggregate_recording(bad); print("NOT REJECTED", bad)
    except ValueError: print("rejected", bad)

# ---- leakage: block h5py.File; log every builtins.open / io.open / os.open; block readers
log = []
real_open, real_ioopen, real_osopen, real_h5 = builtins.open, io.open, os.open, h5py.File
def spy_open(f, mode="r", *a, **k):
    log.append(("open", str(f), mode))
    if "r" in mode and "+" not in mode and not str(f).endswith(".xlsx"): pass
    return real_open(f, mode, *a, **k)
def spy_osopen(path, flags, *a, **k):
    log.append(("os.open", str(path), flags)); return real_osopen(path, flags, *a, **k)
def boom(*a, **k): raise RuntimeError(f"BLOCKED read call {a[:1]}")
import openpyxl
patches = [(h5py, "File", boom), (DL.h5py, "File", boom), (builtins, "open", spy_open), (io, "open", spy_open), (os, "open", spy_osopen),
           (pd, "read_excel", boom), (pd, "read_csv", boom), (pd, "read_hdf", boom), (openpyxl, "load_workbook", boom), (np, "load", boom), (np, "fromfile", boom)]
saved = [(m, a, getattr(m, a)) for m, a, _ in patches]
res = {}
try:
    for m, a, fn in patches: setattr(m, a, fn)
    for rid, (v, i, fs) in data.items():
        v0, i0 = v.copy(), i.copy()
        res[rid] = D.disaggregate(v, i, fs, OUT / f"rec_{rid}.xlsx", recording_id=rid)
        assert np.array_equal(v, v0) and np.array_equal(i, i0)
finally:
    for m, a, fn in saved: setattr(m, a, fn)
paths = sorted(set((k, p, str(md)) for k, p, md in log))
print("file opens during disaggregate():"); [print("   ", x) for x in paths]
nonout = [x for x in paths if not x[1].startswith(str(OUT)) and not x[1].replace("\\", "/").startswith(str(OUT).replace("\\", "/"))]
print("opens outside the scratch output path:", nonout)

# ---- comparisons
def sheet_rows(p):
    wb = load_workbook(p); return wb.sheetnames, [list(r) for r in wb[wb.sheetnames[0]].iter_rows(values_only=True)], [list(r) for r in wb[wb.sheetnames[1]].iter_rows(values_only=True)]
for rid in RIDS:
    mine = sheet_rows(OUT / f"rec_{rid}.xlsx")
    rep = sheet_rows(ROOT / f"reports/phase2/recording_{rid}.xlsx"); old = sheet_rows(EV / f"after_round2/recording_{rid}.xlsx")
    print(f"\n#### {rid}: mine vs reports/phase2: sheets_eq={mine[0]==rep[0]} summary_eq={mine[1]==rep[1]} events_eq={mine[2]==rep[2]}")
    names, summ, rows = mine; S = {r[0]: r[1] for r in summ[1:]}; body = rows[1:]; ev = res[rid]["events"]
    print("   sheets", names, "header", rows[0])
    print("   ids", set(r[0] for r in body), "ON/OFF==sign(dP)", all((r[2] == "ON") == (r[3] > 0) for r in body if r[3] is not None),
          "Detected=rows", S["Detected events"] == len(body), "rows+rejected=table", len(body) + S["Rejected candidates (not listed)"] == len(ev),
          "no Rejected listed", all(not str(r[6]).startswith("Rejected") for r in body), "V/U", S["Verified / Uncertain events"],
          (sum(r[6] == "Verified" for r in body), sum(str(r[6]).startswith("Uncertain") for r in body)), "n_summary_rows", len(summ) - 1)
    ob = [tuple(r) for r in old[2][1:]]; nb = [tuple(r) for r in body]
    rnd = lambda r: (r[0], round(r[1], 3), r[2], None if r[3] is None else round(r[3], 2), r[6])
    o2, n2 = [rnd(r) for r in ob], [rnd(r) for r in nb]
    print(f"   rows round2={len(ob)} round3={len(nb)}; Verified round2={sum(r[4]=='Verified' for r in o2)} round3={sum(r[4]=='Verified' for r in n2)}; round2 Verified rows all identical in round3: {all(r in n2 for r in o2 if r[4]=='Verified')}")
    for r in o2:
        if r not in n2: print("   ROUND2 ONLY", r)
    for r in n2:
        if r not in o2: print("   ROUND3 ONLY", r)
    sd = [(a[0], a[1], b[1]) for a, b in zip(old[1][1:], summ[1:]) if a != b]
    if sd: print("   summary changes vs round2:", sd)
    p = res[rid]["features"]["p_w"].to_numpy(); s = res[rid]["cusum"]["sigma_w"]; tol = max(3, 6 * s)
    blk = np.array([np.ptp(p[j:j+10]) for j in range(0, p.size - 10, 10)])
    print(f"   sigma_hat={s:.3f} W, soft tol={tol:.2f} W, median 10-cycle ptp={np.median(blk):.2f} W")
    if rid == 2000:
        np.set_printoptions(linewidth=220, precision=1, suppress=True)
        print("   2000 per-cycle P 255-320:", p[255:320])
