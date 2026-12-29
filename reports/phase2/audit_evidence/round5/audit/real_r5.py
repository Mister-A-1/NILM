"""Real recordings 1877/1878/2000/2200/2452. Usage: real_r4.py OUTDIR LABEL [nonorm]
Loads via the live Phase 1 reader (NILMDataset, read-only), runs disaggregate() of the phase2 package on
PYTHONPATH (live R4 or the R3 snapshot), with file readers blocked during disaggregate(); writes
events_<LABEL>.csv (Excel event sheet rows + summary counts). LABEL=r5 also checks Excel/sheets/loader and
cycle-length statistics."""
import sys, builtins, io, os, csv
from pathlib import Path
import numpy as np, pandas as pd, h5py, openpyxl
from openpyxl import load_workbook
OUT = Path(sys.argv[1]); LAB = sys.argv[2]; ROOT = Path("C:/Users/Lenovo/Documents/uni/fyp/NILM")
sys.path.append(str(ROOT / "src"))  # nilm_data (Phase 1 reader); phase2 comes first from PYTHONPATH
from nilm_data.loader import NILMDataset
import phase2, phase2.disaggregation as D
print("phase2 package:", phase2.__file__)
if len(sys.argv) > 3:
    import phase2.events as E; E._length_normalised = lambda p, f: p; print("length normalisation DISABLED")
MASTER = ROOT / "datasets/processed/nilm_master.h5"
RIDS = (1877, 1878, 2000, 2200, 2452)
data = {}
with NILMDataset(MASTER) as ds:
    for rid in RIDS:
        v, i = ds.waveforms(f"recording_{rid}"); data[rid] = (np.asarray(v), np.asarray(i), 30000.0)
if LAB == "r5":
    from phase2.dataset_loader import load_aggregate_recording
    for rid in RIDS:
        v, i, fs = load_aggregate_recording(rid)
        print(rid, "loader bit-exact", v.tobytes() == data[rid][0].tobytes() and i.tobytes() == data[rid][1].tobytes(), "fs", fs)
    for bad in (1876, 2453):
        try: load_aggregate_recording(bad); print("NOT REJECTED", bad)
        except ValueError: print("rejected", bad)
log = []
ro, rio, roso = builtins.open, io.open, os.open
def spy(f, mode="r", *a, **k): log.append((str(f), mode)); return ro(f, mode, *a, **k)
def spy_os(p, fl, *a, **k): log.append((str(p), "os")); return roso(p, fl, *a, **k)
def boom(*a, **k): raise RuntimeError("BLOCKED reader")
patches = [(h5py, "File", boom), (builtins, "open", spy), (io, "open", spy), (os, "open", spy_os), (pd, "read_excel", boom), (pd, "read_csv", boom),
           (pd, "read_hdf", boom), (openpyxl, "load_workbook", boom), (np, "load", boom), (np, "fromfile", boom)]
saved = [(m, a, getattr(m, a)) for m, a, _ in patches]
res = {}
try:
    for m, a, fn in patches: setattr(m, a, fn)
    for rid, (v, i, fs) in data.items():
        v0, i0 = v.copy(), i.copy()
        res[rid] = D.disaggregate(v, i, fs, OUT / f"rec_{LAB}_{rid}.xlsx", recording_id=rid)
        assert np.array_equal(v, v0) and np.array_equal(i, i0)
finally:
    for m, a, fn in saved: setattr(m, a, fn)
reads = sorted(set(x for x in log if "r" in x[1] and "w" not in x[1] and "+" not in x[1] and not x[0].endswith(".xlsx") and "openpyxl" not in x[0]))
print("read-mode opens during disaggregate() (excluding openpyxl temp/xlsx output):", reads)
rows = []
for rid in RIDS:
    wb = load_workbook(OUT / f"rec_{LAB}_{rid}.xlsx"); names = wb.sheetnames
    summ = [list(r) for r in wb[names[0]].iter_rows(values_only=True)]; ev = [list(r) for r in wb[names[1]].iter_rows(values_only=True)]
    S = {r[0]: r[1] for r in summ[1:]}
    if LAB == "r5":
        rep = load_workbook(ROOT / f"reports/phase2/recording_{rid}.xlsx")
        same = [[list(r) for r in rep[n].iter_rows(values_only=True)] for n in rep.sheetnames] == [summ, ev]
        body = ev[1:]; E_ = res[rid]["events"]
        print(f"{rid}: equals reports/phase2 xlsx: {same}; sheets {names}; header {ev[0]}; ids {set(r[0] for r in body)}; "
              f"ON/OFF==sign {all((r[2]=='ON')==(r[3]>0) for r in body)}; no Rejected {all(not str(r[6]).startswith('Rejected') for r in body)}; "
              f"Detected==rows {S['Detected events']==len(body)}; rows+rejected==table {len(body)+S['Rejected candidates (not listed)']==len(E_)}; "
              f"V/U {S['Verified / Uncertain events']}")
        f = res[rid]["features"]; nn = f["n_samples"].to_numpy(); p = f["p_w"].to_numpy(); v = data[rid][0]
        vals, cnt = np.unique(nn, return_counts=True)
        st = f["start_sample"].to_numpy()
        # voltage at the window boundary sample (first sample of each cycle) relative to the peak
        vb = np.abs(v[st[1:]]) / np.max(np.abs(v)); dev = nn - nn.mean()
        pn = p * nn / nn[np.abs(nn - np.median(nn)) <= 2].mean()
        d1, d2 = np.diff(p), np.diff(pn)
        print(f"   N per cycle: {dict(zip(vals.tolist(), cnt.tolist()))}; |v| at boundary/peak median {np.median(vb):.4f} max {vb.max():.4f}; "
              f"corr(dP_cycle, dN)={np.corrcoef(d1, np.diff(nn))[0,1]:+.2f}; robust sd of dP: raw {1.4826*np.median(np.abs(d1-np.median(d1))):.3f} W, "
              f"normalised {1.4826*np.median(np.abs(d2-np.median(d2))):.3f} W; mean |P| {np.abs(p).mean():.1f} W")
    for r in ev[1:]: rows.append([rid] + r)
    rows.append([rid, "SUMMARY", S["Detected events"], S["Verified / Uncertain events"], S.get("CUSUM candidates"), "", "", ""])
    (OUT / f"rec_{LAB}_{rid}.xlsx").unlink()
with open(OUT / f"real_events_{LAB}.csv", "w", newline="", encoding="utf-8") as fh:
    w = csv.writer(fh); w.writerow(["recording", "Appliance ID", "Timestamp (s)", "Event", "dP (W)", "dQ (var)", "dIrms (A)", "Status"]); w.writerows(rows)
