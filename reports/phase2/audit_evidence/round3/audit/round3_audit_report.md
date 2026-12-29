# Phase 2 Round 3 independent audit (CUSUM detection and verification)

Auditor: independent Audit Agent (read-only). Date: 2026-12-28. Code audited: `src/phase2/events.py`, `src/phase2/jumps.py` (round 3), rest of `src/phase2` byte-identical to the round-2 snapshot. Phase 2 sign-off is the project owner's decision; this report does not sign off.

## 1. Verdict: FAIL

The four Audit-3 blocking items are fixed on the grid they were reported on, and the regression tests do fail on round-2 code. My own new cases, which use different parameters from the engineer's grid, found four blocking defects:

- **F1.** Genuine switches of 15–200 W on steeper ramps are silently lost. The jump statistic finds them exactly, but no row is written. This is undocumented and already present in round 2.
- **F2.** Genuine soft starts (20–400 W, held for 4 s) are lost under moderate noise on larger base loads. This happens because the noise-derived tolerance comes from an unreliable σ̂. Two of them are also listed with the wrong direction.
- **F3.** Rows marked Verified carry a ramp-biased ΔP: a 25 W step is reported as 29.4–30.7 W.
- **F4.** This is new in round 3. For clean, equal, same-direction switch pairs 7 cycles apart, the event row reports twice the true net ΔP, and a phantom switch is added in the opposite direction.

## 2. Criteria A–E

| Criterion | Result | Evidence |
|---|---|---|
| A. No silent loss; ΔP and direction from the measured jump | **FAIL** | F1: 35/300 steps on 0.75–1.0 W/cycle ramps have no row within 6 cycles, including −200 W (`ramp_jump_out.txt`: K = −200.0 at cycle 199, nothing listed). F2: 38/108 soft starts lost. F4: doubled ΔP plus a phantom row. M3: second switch inside a steep inrush decay has no row (documented). |
| B. Verified = exactly one clean switch, ΔP agreeing | **FAIL** | F3: 10 of 14 noisy seeds give Verified +29.4…+30.7 W for a 25 W step (`verified_bias_out.txt`). There were no Verified rows with a merged or overlapping switch (0 in `r3grid.csv`, M3p 24 Verified all clean). |
| C. Soft start accepted only if the level is held about 1 s; noise-derived tolerance | **FAIL** | Rejection side passes: oscillations (triangle and AM: 0 listings; wobble: 0), exponentials (Uncertain only), 0.6–2.0 s ramps (0), and drift (0). Genuine soft starts fail. Bases 800/2000 with noise: 16/18 lost per size, including 400 W. Cause: tol = max(3 W, 6σ̂). σ̂ can sit far below the real per-cycle spread (2000 W base: σ̂ 0.72 W vs std 2.10 W; 82 % of 10-cycle blocks fail the ptp test, `soft_noise_out.txt`). A 0.5 s soft start is lost even when clean (b−a > 30 cycles). |
| D. Remaining physical limits documented and never Verified | PASS WITH ISSUES | Documented limits (< 5-cycle merge, switch inside an inrush decay, motor run-up splits, soft-start/ramp ambiguity) are never Verified. F1, F2 and F4 are not documented. |
| E. Tests fail on round-2 code; 150 W lock removed | PASS | On a temp copy of the round-2 snapshot with 3 shim constants added: `tests/phase2` gives 202 failed, 363 passed, 1 skipped (audit3_grid 194, events 7, transitions 1). `approx(150` is absent. Caveat: `test_p2_audit3_grid.py`/`p2_shapes.py` replicate my Audit-3 generator and grid (overfitting risk), and `M3_UNRESOLVED` encodes 11 lost-switch cases as expected behaviour. |

## 3. Audit-3 blocking items, before → after (my Audit-3 batteries rerun)

| Item | Round 2 | Round 3 |
|---|---|---|
| H1 steps on ±0.05–0.5 W/cycle ramps (720 runs) | 86 lost or wrong direction | 1 (−10 W, noisy; found at 2.2 cycles timing error). 0 at ≥ 20 W. Noisy +0.2 slope: 10 Uncertain rows with ΔP error > 4 W. |
| M3 second switch during ×5 inrush (60) | 22+ lost, main Verified | Main Verified 0/60. Second switch found 38/60; the 22 lost are flagged "transient after switch" (documented). |
| M4 OFF during inrush tail (27) | 27/27 lost | 27/27 found; ON never Verified |
| 3-cycle pairs | One Verified row with the net ΔP | One Uncertain row (net ΔP); never Verified |
| Oscillation false positives | 1–13/20 listed as soft | Wobble 0/1/1 of 20 (Uncertain); sweep at 0.8/1.6/2.0 s: 0 |
| Soft start depends on base load | 10 W never listed on 500 W | 10 W listed 12/12 on bases 50–500 (clean) |

## 4. My expanded grid (new parameters, `r3grid.py` → `r3grid.csv`, `r3grid_summary.txt`)

- **H1p.** 288 runs: steps of ±15/25/50/200 W, slopes ±0.3/0.75/1.0 W/cycle, bases 30/150/800, with and without Q, random times, mixed noise. 0.3 W/cycle: 0 lost. 0.75 W/cycle: 16 lost. 1.0 W/cycle: 18 lost (mostly base 800; −200 W lost even at base 150). At 50 Hz with 1.0 W/cycle: 4/4 lost. At 0.5 W/cycle (`h1_base_out.txt`): 0/16 lost at bases 300–800 and 2/32 at 1500. Mechanism: a candidate group with no jump inside [lo, hi] goes to the no-jump branch and is "Rejected: gradual change". A significant jump between hi and the next candidate is neither reported nor injected as a new candidate (`events.py:475-480`; injection at line 539 exists only in the jump branch). The same cases are also lost on round-2 code.
- **M3p.** 180 runs: inrush 150 W ×3 τ 0.05, 1000 W ×8 τ 0.2 and 500 W ×4 τ 0.15; second switch ±20/50/200 W at 6–45 cycles. The main switch is never lost. 70 second switches are lost, including ±200 W at 6–12 cycles into the ×8 inrush. All 70 are flagged transient, and none of those rows is Verified. The main ΔP then includes the lost switch (e.g. +1249 for 1000 W).
- **M4p.** 54 runs: 54/54 found. Turning off the inrush load itself during its tail gives a correct OFF row (Uncertain).
- **PAIR.** 3–7 cycles, 6 size/direction combinations. 3–4 cycles: merged into one row (documented). 5–9 cycles: split exactly, except clean equal same-direction pairs (`pair_eq_out.txt`):
  - At 6 cycles: one row with the net ΔP and no multi-switch flag.
  - At 7 cycles: the row gives twice the net ΔP (+399.93 for 2×100, +1199.79 for 2×300), plus a phantom opposite-direction row (−199.93, −599.79).
  - Round 2 gave the correct net (+200, +600) at 5–7 cycles. **Regression (F4).** These rows are always Uncertain.
- **SOFT.** 108 runs: linear and S-shaped, 0.2/0.35/0.5 s, 20/80/400 W, bases 30/800/2000. 67 found, all Uncertain. 41 lost (38 with no flag), concentrated at noisy bases 800/2000 and at 0.5 s. Two noisy 80 W ON soft starts (base 2000) are listed as **OFF** (−15.1 W, −7.4 W).
- **Non-switch shapes.**
  - Triangle and AM oscillations: 0 rows.
  - Clipped sine at 0.6 s: 13 Uncertain rows. Its edges rise in about 2 cycles, so they are near-step changes.
  - Exponential approaches: 19 Uncertain rows, 0 Verified.
  - Ramps of 0.6–2.0 s: 0 rows. Drift ±0.02–0.3 W/cycle: 0 rows.
- **Timing.** 3 steep-ramp steps are listed 2.5–2.8 cycles early (Uncertain).

## 5. Unresolved, and whether it is documented and never Verified

| Issue | Documented | Ever Verified |
|---|---|---|
| F1: step lost on a ≥ 0.75 W/cycle ramp (15–200 W) | No (docs mention only 10 W on ≥ 0.5 W/cycle) | No row at all |
| F2: soft start lost with noise on a large base, or at 0.5 s; 2 wrong-direction rows | Partly (only "10 W over 0.4–0.5 s") | No (Uncertain or no row) |
| F3: Verified ΔP ramp-biased by about 5 W (20 %) | No | **Yes** |
| F4: equal pair 7 cycles apart, doubled ΔP plus phantom row | No | No (Uncertain) |
| Switch inside a steep inrush decay has no row (up to ±200 W here) | Yes (`events.py:135-140`) | No |
| < 5-cycle pairs merged into one row | Yes | No |
| Real 2000 split rows at 4.507 s (+16.87) and 4.691 s (−18.94) | Yes (run-up split) | No; see §10 |

## 6. Regression / E

- Round-2 copy, `tests/phase2`: 202 failed, 363 passed, 1 skipped. The engineer's claim of 202 is confirmed.
- No `approx(150` assertion remains.
- Tolerances are loose for small steps: ±4 W on 10 W in H1, 5 W + 10 % for splits, ±13 W for the M3 main row, ±20 W for the heavy-noise OFF.

## 7. pytest (live round-3 code, `-p no:cacheprovider`, `pytest_r3.txt`)

- `tests/phase2`: **566 passed in 30.45s**
- Full default suite: **631 passed, 9 deselected in 31.89s**
- `test_p2_audit3_grid.py` + `test_p2_loader_report.py`: **413 passed in 24.70s**

## 8. Leakage: PASS

- I ran `disaggregate()` on the 5 recordings with `h5py.File`, `pd.read_excel`/`read_csv`/`read_hdf`, `openpyxl.load_workbook`, `np.load` and `np.fromfile` set to raise. None of them was called.
- The only file opens were writes: the output xlsx and openpyxl temp files. The input arrays were unchanged afterwards.
- Forbidden-token test passes. A grep of `src/phase2` for label/marker/ground/truth/submeter terms finds only comments and docstrings.
- Loader: bit-exact against the Phase 1 `NILMDataset` for all 5 recordings; fs = 30000.0. Recordings 1876 and 2453 are rejected.

## 9. Excel: PASS

- My regenerated workbooks match `reports/phase2/recording_*.xlsx` cell for cell (5/5).
- Each workbook has two sheets, `Input Summary` (24 rows) and `Appliance Events`.
- Event columns: Appliance ID, Timestamp (s), Event, ΔP (W), ΔQ (var), ΔIrms (A), Status. All IDs are `Unassigned` (grouping not yet implemented).
- ON/OFF always matches sign(ΔP). No Rejected rows are listed.
- Detected events = number of rows, and rows + rejected = internal table. The Verified/Uncertain counts are consistent.

## 10. Real-recording changes vs round 2 (`after_round2` xlsx)

Rows went from 30 to 32. All 18 round-2 Verified rows are unchanged, and 1877, 2200 and 2452 are identical. Changes:

- **1878 @ 2.992 s, +482.12 W.** The status gains "transient after switch". ΔP is unchanged. Justified.
- **2000 @ 4.374 s.** ΔP 61.18 → 63.25. The status gains transient, split and unsteady post-window. Still Uncertain; acceptable.
- **2000 @ 4.507 s (+16.87) and 4.691 s (−18.94): new Uncertain rows.**
  - Per-cycle P shows no step at either point. Cycles 269–272 read 898.1, 900.9, 903.2, 896.4. Cycles 281–287 show a steady decline that flattens (812 → 750 W).
  - These are knees of a smooth run-up decay, so the rows are most likely artefacts. They are never Verified.
  - The one fast change in this region (697 → 485 W over cycles 300–309) has no row of its own, because it exceeds the 1–3-cycle jump definition.
- Summary sheet changes are limited to 2000: Detected 6 → 8, V/U 4/2 → 4/4.

## 11. Integrity: PASS

- Master `datasets/processed/nilm_master.h5` SHA-256 = 4e2c4e1f8e5c2d553644318c29a8f177e00d79e4b5390e1b2c876c706494d7bd. It matches, checked at the start and again at the end.
- Raw PLAID HDF5 hash matches the Phase 1 baseline.
- No file in `src/nilm_data`, `scripts`, `datasets`, top-level `tests`, the `reports` root, `pyproject.toml` or `.claude/DATASET_SPECIFICATION.md` is newer than 2026-12-23 04:10.
- Limitation: there is no per-file hash manifest for Phase 1 code. Content is inferred from mtimes, the dataset hashes and the passing Phase 1 tests.

## 12. Required corrections (for the main agent to decide)

1. **F1.** Every significant jump in [lo, next candidate) must get a row or be injected as a candidate. This applies to no-jump groups and to absorbed candidates too. Add tests at 0.75–1.0 W/cycle on bases ≥ 800 W and at 50 Hz.
2. **F2.** Base the soft-start tolerance on a robust noise estimate measured locally on the windows tested, not on the global CUSUM σ̂ alone. Accept rises of exactly 0.5 s. Take the direction from the level change. Add noisy tests on bases 800–2000 W.
3. **F3.** A Verified row should report K (the measured jump), or should require the |K − D_s| agreement independently of 6σ. Add a test with a 25 W step on a 0.3 W/cycle ramp, noisy, base 800, Q ≠ 0.
4. **F4.** Fix the 6–7-cycle equal-pair handling (round-3 regression). Flag or split it, and never report more than the measured jumps.
5. Document the remaining limits, add independent (not mirrored) parameters to the tests, and drop the M3 "expected lost" assertions or keep them only as documented limits.

## 13. Essential evidence files (in `scratchpad\audit_r3\`, for `audit_evidence/round3/`)

- **Scripts:**
  - `gen3.py`, `h1.py`, `m234.py`, `others.py`, `wobble.py` (Audit-3 batteries)
  - `r3grid.py`, `r3sum.py` (new grid)
  - `h1_base.py`, `ramp_jump.py`, `soft_noise.py`, `verified_bias.py`, `pair_eq.py` (failure evidence)
  - `real_r3.py` (real recordings, leakage, Excel)
- **Outputs:**
  - `h1_summary.txt`, `m234_summary.txt`, `others_summary.txt`, `wobble_summary.txt`
  - `r3grid.csv`, `r3grid_summary.txt`
  - `h1_base_out.txt`, `ramp_jump_out.txt`, `soft_noise_out.txt`, `verified_bias_out.txt`
  - `pair_eq_out.txt` (R3 and R2 rows)
  - `real_r3_out.txt`, `pytest_r3.txt`
- **Removed per file policy:** intermediate xlsx files, verbose logs, the `tmp_r2` round-2 copy and the regenerated real workbooks (which were cell-identical to the reports). Shim used for E: three string constants (`TRANSIENT_REASON`, `MULTI_STEP_REASON`, `RETURN_REASON`) appended to the scratch copy of round-2 `events.py`.
