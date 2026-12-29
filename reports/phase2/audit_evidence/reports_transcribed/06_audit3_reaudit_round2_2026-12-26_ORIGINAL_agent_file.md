# Audit 3: independent re-audit of CUSUM fix round 2 (read-only)

**Verdict: FAIL.** Four blocking issues remain:
- Real switches still disappear without trace on ramps steeper than about 0.2 W/cycle.
- A second switch during an inrush, or one a few cycles after the first, is swallowed into an event still marked **Verified** with the wrong ΔP.
- An OFF during an inrush tail is lost every time.
- The new soft-transition rule invents events on smooth load oscillations.

The real recordings, the Excel format, data integrity and leakage are all clean. All tests pass, but they do not cover the failing cases.

## 1. Evidence and inputs used
- `reports/phase2/audit_evidence/README.md` and `reports_transcribed/05_implementer_round2_fixes_2026-12-24.md`. I treated the second as claims to check.
- `round1/reaudit/b1_out.txt`: my Audit-2 output against the round-1 code.
- `round2/implementer/baseline_round2/` (round 1) and `after_round2/` (round 2): events and summary CSVs plus xlsx.
- The live `src/phase2` and `tests/phase2`. All 18 files are byte-identical to `code_snapshot_round2_as_audited/` (checked with `cmp`, 10 + 8 files).
- The master HDF5, read only through the loaders. Aggregate recordings 1877, 1878, 2000, 2200 and 2452.
- No ground truth was used anywhere.

## 2. Files inspected
- Code: `src/phase2/{jumps.py, events.py, cusum.py, disaggregation.py}` read in full. `report.py`, `dataset_loader.py`, `features.py` and `validation.py` were re-checked, and their imports traced.
- Tests: `tests/phase2/test_p2_transitions.py` read in full, plus the changed parts of `test_p2_events.py`.

## 3. Files changed by me
None in the project. All scripts and outputs are in `C:\Users\Lenovo\AppData\Local\Temp\claude\7e41250e0cd34b5a\f0fd9a93-af73-4fa3-ab03-372e95ef93cc\scratchpad\audit3\`:
- My own generator: `gen3.py`. It uses a cosine convention, and adds ramps, soft starts, inrush with an OFF, exponential approaches and wobble. It is not derived from `p2_steps.py`.
- Batteries: `h1.py`, `m234.py`, `others.py`, `wobble.py`.
- Traces: `mech3.py`, `wob1.py`.
- Real-recording checks: `real3.py`, `cmp_real.py`.
- Re-runs of my old batteries: `b1_rerun_out.txt`, `a3_rerun_out.txt`, compared in `b1_old_vs_new.txt`.
- Outputs: `*_out.txt`, `h1_table.txt`, and the regenerated `rec_*.xlsx` and `events_*.csv`.

## 4. Independent H1–M4 results

### Reproduction against b1_out.txt (round-1 code), using my Audit-2 battery
I re-ran the same script on the current code. Its output is byte-identical to the implementer's `b1_new_out.txt`.

34 of 113 cases changed. The old failures in my original cases are fixed:
- Steps at the 0.33 W/cyc ramp are now found.
- Steps on 0.1 W/cyc drift are now Verified.
- 300 W inrush + 30 W at 18 cycles is now split.
- 10 W soft starts over 8–20 cycles are now listed.
- The false OFFs from τ 0.2/0.4 s inrush are gone.
- The 8 W + 300 W pair is separated.

### H1: steps during ramps (new grid, `h1.py`, 720 runs)
- Steps: ±10/20/30/100/300 W.
- Ramp slopes: ±0.05, 0.2 and 0.5 W/cyc over 3 s.
- Base loads: 50, 100 and 300 W.
- Step position early, mid or late in the ramp; clean runs plus noisy runs (σi 0.05 A, σv 0.3 V).

| noise | slope (W/cyc) | n | Verified | Uncertain | wrong ON/OFF | lost (no row at all) | lost ("Rejected: below minimum ΔP") |
|---|---|---|---|---|---|---|---|
| clean | +0.05 | 90 | 90 | 0 | 0 | 0 | 0 |
| clean | +0.20 | 90 | 30 | 51 | 0 | 7 | 2 |
| clean | +0.50 | 90 | 0 | 60 | 1 | 20 | 9 |
| clean | −0.05 | 90 | 90 | 0 | 0 | 0 | 0 |
| clean | −0.20 | 90 | 30 | 50 | 0 | 8 | 2 |
| clean | −0.50 | 90 | 0 | 79 | 0 | 2 | 9 |
| noisy | ±0.05 | 60 | 52 | 8 | 0 | 0 | 0 |
| noisy | ±0.20 | 60 | 5 | 51 | 0 | 3 | 1 |
| noisy | ±0.50 | 60 | 1 | 37 | 2 | 16 | 4 |

- Lost or wrong-direction by step size: 10 W 56/144, 20 W 19/144, 30 W 10/144, 100 W 1/144 (−100 W, noisy, −0.5 W/cyc), 300 W 0/144.
- Every event that was found had a timestamp within ±2 cycles of the true switch.
- Steps placed at every offset from −5 to +30 cycles around a CUSUM alarm on 0.1 W/cyc drift: 144/144 found.
- Steps near the end of a pause after an inrush: +30 W found. −30 W at +45 and +55 cycles was lost, while the 400 W ON was reported **Verified** at 374 / 372 W. At +62 and +70 cycles both were found.
- The "Cycles not monitored" row matched the actual sum of (resume − alarm − 1) in every one of my runs.

**Mechanisms** (traced in `mech3_out.txt`):
1. **`events.py:442-447` throw away genuine switches.**
   - On a +0.5 W/cyc ramp (100 W base), a +30 W step at cycle 149 has K = 30 and S = 30. It lies inside the transition region [133, 163] of candidate cp 135 (alarm 141, resume 162). It is put into `splits`, which removes it from `own_region` at line 441.
   - The parent is then marked "Rejected: gradual change", and line 447 clears `splits = []`. So the switch row is never written.
   - The same path at line 444 clears `splits` after a "below minimum" rejection.
   - Example: −100 W at 1.31 s on a −0.5 W/cyc ramp (noisy) leaves only three "Rejected: gradual" rows.
2. **`events.py:442`: the minimum-ΔP test uses only the windowed ΔP and ignores K.**
   - Example: +10 W on a −0.5 W/cyc ramp. The candidate at 150 has K = +10.0, but windowed ΔP = +2.0, so it becomes "Rejected: below minimum ΔP".
3. **`events.py:464`: ON/OFF comes from the sign of the windowed ΔP.** When the ramp works against the step, the direction flips. Example: a +10 W step reported as OFF −5.77 W.

### M2: soft starts versus non-switch shapes (`m234.py`; 200 W base; 5 noise variants per cell: clean, 3 seeds at σi 0.05, 1 seed at σi 0.15)

| shape | 10 W | 50 W | 300 W |
|---|---|---|---|
| Genuine soft start: listed out of 5 at 0.2 / 0.3 / 0.4 / 0.5 s | 4 / 0 / 0 / 0 | 5 / 5 / 4 / 0 | 5 / 5 / 5 / 0 |
| Exponential approach, τ = 67–167 ms (not a switch): runs with a listed event | 1/20 | 15/20 | 19/20 |
| Same-size ramp inside a slow drift: runs listed | 1/20 | 3/20 | 3/20 |
| Smooth 2-period wobble returning to baseline (amplitude P/2): runs listed | 1/20 | 9/20 | 13/20 |
| Ramp at twice the duration (0.4–1.0 s): runs listed | 0/20 | 4/20 (all at 0.4 s) | 5/20 (all at 0.4 s) |

- Wobble sweep (`wobble.py`, 4 s of oscillation on a 200 W base, 4 noisy seeds). Runs with "Uncertain: soft transition" events:
  - Amplitude 25 W, periods 0.8 / 1.6 / 2.0 s: 4/4, 4/4, 1/4.
  - Amplitude 50 W: 4/4, 4/4, 3/4.
  - Amplitude 10 W at 0.8 s: 3/4.
  - The clean runs follow the same pattern.
  - I excluded the 1.2 s rows: my gate stops that wobble mid-cycle, which creates a genuine end step. The "Verified" −9.75 W row in `wob1_out.txt` is that real step.
- 10 W soft start, clean, against base load:
  - 50 or 100 W base: listed at 0.2 and 0.3 s, lost at 0.4 s.
  - 200 W base: listed at 0.2 s only.
  - 500 W base: never listed. At 0.2 s it is "Rejected: gradual change".
- The 2 % relative tolerance (`steady_tol_rel`, used in `_soft_transition`, `events.py:243-246`) makes soft-start sensitivity depend on the base load.

### M3: switch during inrush settling (300 W ON, ×5 inrush, τ 0.1 s, plus a second switch; clean and noisy give the same pattern)

| second switch | 10 cyc | 14 | 18 | 25 | 40 |
|---|---|---|---|---|---|
| +10 W | LOST, main Verified +312 | LOST, Verified +312 | LOST, Verified +312 | LOST, Verified +312 | split (both Uncertain) |
| +30 W | LOST, Verified +332 | LOST, Verified +332 | split | split | split |
| +100 W | split | split | split | split | split |
| −10 W | LOST, Verified +292 | LOST, Verified +292 | LOST, Verified +292 | LOST, Verified +292 | LOST, Verified +291 |
| −30 W | LOST, Verified +272 | LOST, Verified +272 | LOST, Verified +272 | LOST, Verified +272 | LOST, Verified +271 |
| −100 W | LOST, Verified +202 | LOST, Verified +202 | LOST, Verified +202 | LOST, Verified +202 | LOST, Verified +201 |

The regression case (+30 W at 18 cycles) is fixed, but the fix is narrow. The opposite-direction limit is written down (`events.py:70-72`; split only same-direction, `events.py:416-422`). Even so, the main event comes out **Verified** with no flag.

### M4: long inrush tails (τ 0.2 / 0.3 / 0.4 s; 100 / 400 / 1000 W; clean and two noise levels; 27 combinations)
- Tail only: **no false OFFs** (0/27). The ON event is Verified or "unsteady post-window". Fixed.
- A separate 100 W OFF 0.3 s after the ON (during the tail): **lost 27/27, with no row.**
  - The ON absorbs it (e.g. 400 W at τ 0.3 is reported as +338 W).
  - Noisy, 100 W at τ 0.2: the ON itself becomes "Rejected: below minimum ΔP", so both switches are lost.
- The same OFF 2.5 s after the ON: Verified 27/27.

## 5. New failures discovered (not covered before)
- The split-discard bug: `events.py:444` and `447` drop split-off switches whenever the parent is rejected.
- The below-minimum test ignores K (`events.py:442`).
- Wrong ON/OFF direction on ramps that oppose the step (`events.py:464`).
- Switches 3 cycles apart:
  - ON 300 + OFF 100 → one **Verified** +200 W.
  - ON 30 + ON 20 → one **Verified** +50 W.
  - ON 300 + ON 200 → one Uncertain +500 W.
  - ON 300 + OFF 300 → both lost (net zero).
  - Gaps of 5–7 cycles → one Uncertain event with the net ΔP. Gaps of 8 cycles or more → split correctly.
  - The documented merge policy only covers *candidates*. A single candidate that contains two switches can still be Verified.
- Smooth load oscillations are listed as "Uncertain: soft transition". This is a systematic false-positive pattern created by the new soft-transition rule (`events.py:217-262, 372-380`).
- The soft-start rule depends on base load (above).

## 6. False-positive and missed-event analysis
- **Flat signals:** 5 × 60 s white / wander / clean (my Audit-1 and Audit-2 batteries) → 0 reported.
- **Small switches:** 6–20 W clean and noisy, 5 seeds: all Verified, unchanged.
- **Heavier noise (σi 0.15 A, σP ≈ 1 W):**
  - 6 W is never detected. That is by design: min ΔP = 8σ ≈ 8 W.
  - 8 W: 8/10 detected.
  - 10–20 W: 9/10 Verified and 1/10 Uncertain each.
- **50 Hz and 59.95 Hz:** the ramp-step, M3 and small-step cases behave the same as at 60 Hz.
- **Spikes of 1/3/8 cycles:** still Rejected (by design).
- **Ramps of 0.33 s or less:** still listed, now as "soft transition". They cannot be told apart from a genuine soft start.
- **Missed-event patterns:**
  - Ramps of ±0.2–0.5 W/cyc (H1).
  - Small or opposite-direction switches during inrush settling (M3).
  - An OFF during an inrush tail (M4).
  - Switches 3–7 cycles apart.
  - Soft starts on large base loads.
- **False-positive patterns:** smooth oscillations of 10–150 W, and exponential approaches. The latter may be physically ambiguous.

## 7. Leakage findings
- **Execution path:** `disaggregate` → `validate_inputs` → `cycle_features` → `detect_changes` → `verify_events` (+ `jumps`) → `_events_sheet` → `write_report`. `disaggregation.py` does not import the loader. The changed modules import only numpy, pandas, bisect, dataclasses and `phase2` siblings.
- **Runtime check:** I blocked `h5py.File`, `pd.read_excel`, `pd.read_csv`, `pd.read_hdf`, `openpyxl.load_workbook`, `np.load` and `np.fromfile`, and logged every `builtins.open`, `io.open` and `os.open` call while running `disaggregate()` on the 5 recordings. All 5 completed with the inputs unchanged.
- The only files touched were the output `.xlsx` files (`wb`) and openpyxl's own temporary files in `%TEMP%`, which it writes and reads back while saving. No project or dataset file was read.
- **Loader:** bit-exact with Phase 1 `NILMDataset.waveforms()` for all 5 recordings; it rejects IDs 1876 and 2453.
- The owner has ruled the two owner-made files in `reports/phase2` out of scope. Before that message arrived I had already opened them read-only. I do not report on them, and I deleted my scratch notes about them. No Phase 2 code references any file other than the master path and the output path.

## 8. Five-recording comparison
- My regenerated reports are identical cell for cell to `reports/phase2/*.xlsx` and to `after_round2/*.xlsx`. My internal event tables equal the `after_round2` CSVs (all columns, NaN treated as equal).
- **Round 1 → round 2, every row including rejected ones:**
  - 1877, 1878, 2200 and 2452: all rows identical.
  - The only summary change in those four is the wording of "Initial reference start".
- **2000:**
  - 4.3741 s ON, +61.18 W: status changed from "Uncertain: unsteady post-window; 2 overlapping candidates merged" to "Uncertain: unsteady post-window". Time and ΔP unchanged.
  - New row 4.5574 s OFF (no ΔP): "Rejected: gradual change (within transition of adjacent candidate)". It is the former merged candidate at cycle 273.
  - Rejected count went from 1 to 2.
  - Justified: my per-cycle P shows a jump at cycle 262 (370 → 908 W), then a smooth motor run-up decay down to about 430 W by cycle 330. Cycle 273 sits on that smooth decay, with no step.
- All 18 previously Verified events (1877: 4, 1878: 3, 2000: 4, 2200: 3, 2452: 4) are unchanged in time, ΔP and status.
- These 5 recordings do not prove accuracy.

## 9. Excel verification
- All 5 workbooks have `['Input Summary', 'Appliance Events']`.
- Event columns, in order: Appliance ID, Timestamp (s), Event, ΔP (W), ΔQ (var), ΔIrms (A), Status.
- Every ID is `Unassigned`, and ON/OFF matches the sign of ΔP in every row.
- Each summary has 24 rows. "Detected events" equals the row count, the V/U counts match, and listed + rejected rows equal the events table.
- "Cycles not monitored" matches reality: 0 / 51 / 55 / 0 / 1.
- The status strings present are all ones the code can produce.
- The format is fine. The problem is the content: the issues in sections 4–5 decide what reaches the sheet.

## 10. SHA-256
- `datasets/processed/nilm_master.h5`: `4e2c4e1f8e5c2d553644318c29a8f177e00d79e4b5390e1b2c876c706494d7bd`, which matches. Modification time 2026-12-23 03:40:53.
- No Phase 1 file (`src/nilm_data`, `scripts`, `datasets`, top-level `tests`, `reports` root, `.claude/DATASET_SPECIFICATION.md`, `pyproject.toml`) is newer than 2026-12-23 23:59:59.

## 11. Test execution results
- `pytest tests/phase2 -q`: `165 passed in 13.62s`
- `pytest -q`: `230 passed, 9 deselected in 15.77s`
- `pytest tests/phase2/test_p2_transitions.py -q`: `43 passed in 3.77s`

Quality problems:
- `test_switch_inside_first_cycle_flagged_with_unreliable_dp` (`test_p2_transitions.py`, L5 section) asserts ΔP == 150 W for a 300 W step. It locks in a value known to be wrong, just because the code produces it.
- H1 tests use only a +0.33 W/cyc ramp and +0.05/0.1 W/cyc drift. There are no ±0.2/0.5 W/cyc or negative-ramp cases, and they check `abrupt_dp_w` rather than the Excel ΔP or direction.
- M2 tests use only a 100 W base, and nothing tests wobble.
- M3 tests cover only +30 W at 18 cycles and a staircase at 8 cycles. Nothing covers an opposite direction, a 10 W switch, or a 10–14 cycle gap.
- M4 tests cover only an OFF 3 s after the tail.
- No test covers switches 3 cycles apart being Verified.

## 12. Remaining limitations (beyond the failures)
- Window ΔP on ramps includes the slope; only K is slope-free.
- Soft starts over 0.5 s, and ramps of 0.4 s or less, cannot be told apart.
- First-cycle limits are documented correctly, in code and in the summary row (0.02 s → 170.5 W).
- Two early switches: the second is merged.
- With no ground truth, accuracy is unknown.

## 13. Verdict: FAIL

| Area | Verdict |
|---|---|
| Dataset integrity | PASS |
| Phase 1 protection | PASS |
| Input correctness | PASS |
| CUSUM detection and verification | **FAIL** |
| Signature grouping | NOT YET IMPLEMENTED |
| Ground-truth leakage | PASS |
| Excel report (format and consistency) | PASS |
| Tests | Run green, but coverage insufficient |

### Issues ranked by severity
1. **BLOCKING: H1 not fixed in general.** Silent loss of genuine switches up to 100 W on ramps of ±0.2–0.5 W/cyc: 86 of 720 runs lost or wrong-direction. Root causes are at `events.py:442-447` (rejection clears `splits`; minimum test ignores K) and `events.py:464` (direction). Evidence: `h1_table.txt`, `h1_out.txt`, `mech3_out.txt`.
2. **BLOCKING: M3/M4 absorption.**
   - Opposite-direction switches at every separation, and +10/+30 W at 10–25 cycles, are absorbed into a **Verified** main event with the wrong ΔP.
   - An OFF 0.3 s into an inrush tail is lost 27/27.
   - A −30 W OFF at +45 or +55 cycles after an inrush is lost.
   - Code: `events.py:416-422` splits only same-direction jumps, and the scan starts at `last + sep + 1`.
3. **BLOCKING: switches 3 cycles apart come out as one Verified event with the net ΔP.** No flag, because a single candidate is never marked as merged (`events.py:363-451`).
4. **BLOCKING (systematic false positive): the soft-transition rule lists smooth oscillations of 10–150 W as events.** `events.py:217-262, 372-380`. Evidence: `wobble_out.txt` and `m234_summary.txt`.
5. **MEDIUM: soft-start sensitivity depends on base load** through the 2 % tolerance (`events.py:243-246`). A 10 W soft start on a 500 W base is never listed.
6. **LOW:** wrong ON/OFF direction in 3 runs; window ΔP biased by slope.
7. **LOW: tests** lock in a known-wrong value and leave out the failing regions.

### Required corrections (for the implementation agent)
1. Never discard a significant jump:
   - Emit split and injected switches as their own rows even when the parent is rejected.
   - When the region holds a significant jump, base the minimum-ΔP test and the ON/OFF direction on K.
2. Report opposite-direction and small same-direction jumps during settling, at least as Uncertain, and scan from `last + 1`. A main event with such a jump must never be Verified.
3. A candidate that contains more than one significant jump within 8 cycles must not be Verified.
4. Make the soft-transition rule reject oscillations. For example, require the new level to persist, with no return towards the old level, for at least 1–2 s, and add wobble tests.
5. Use a σ- or absolute-based tolerance for soft starts, or document the base-load limit.
6. Add my grids as regression tests: ramp slopes, signs, bases and positions; M3 directions, sizes and separations; OFF during an inrush tail; 3-cycle pairs; wobble. Remove the value-locking assertion.
