# Phase 2 CUSUM audit evidence

Preserved on 2026-12-26 by the main Claude Code session. Everything here was **copied**, not moved: the originals are still in the session's temporary scratchpad, `C:\Users\Lenovo\AppData\Local\Temp\claude\7e41250e0cd34b5a\f0fd9a93-af73-4fa3-ab03-372e95ef93cc\scratchpad\`. File modification times were kept (`cp -p`). Nothing here was regenerated or recreated. `MANIFEST.sha256` lists every file's hash at the time of preservation.

This folder is evidence only. The Phase 2 pipeline never reads it.

## Timeline (all 2026-12-24)
| Time | Step | Agent |
|---|---|---|
| ~10:50–11:10 | Initial CUSUM + verification implemented | data-engineer |
| ~11:15–11:20 | **Audit 1**: PASS WITH ISSUES (drift, early blind spot, tests) | data-auditor |
| ~12:46–12:52 | **Fix round 1** implemented | data-engineer |
| ~12:55–13:00 | **Audit 2** (re-audit of round 1): FAIL on H1, plus M2–M4, L5, L6 | data-auditor |
| 13:40 | Step 0 snapshot of round-1 outputs (= "before" for round 2) | data-engineer |
| ~13:40–14:15 | **Fix round 2** implemented | data-engineer |
| — | Audit 3 (re-audit of round 2): pending at time of preservation | data-auditor |

## Folders
### `audit1_initial_cusum/`: Audit 1 tools (run against the initial CUSUM code)
- `a1_real.py`: auditor's real-recording checks. Covers loader bit-exactness, the ground-truth leakage check with `h5py.File` blocked, and Excel regeneration and comparison.
- `a2_p1877.py`: auditor's independent per-cycle P calculation for recording 1877.
- `a3_synth.py`: auditor's own synthetic signal generator and test battery.
- `flat.xlsx`, `synth.xlsx`: pipeline outputs written by a3 into the scratchpad (11:16).

### `round1/`: fix round 1
- `implementer_outputs/` (12:49–12:52, the end of fix round 1)
  - Five `recording_*.xlsx` reports.
  - Small helper scripts: `p2_edit.py`, `p2_edit2.py`, `p2_run_inspect.py`.
  - Origin is inferred from the timestamps, which match the implementer's round-1 edits. The agent's report does not name these files.
- `reaudit/`: Audit 2, run against the round-1 code
  - `b1_reaudit_synth.py`: auditor's synthetic generator, 113 cases (H1–M4 reproductions).
  - `b1_out.txt`: its full output against round-1 code. This is **the original evidence of the H1–M4 failures**.
  - `b2_mech.py`: traces of how H1 happens (change point, alarm, real step).
  - `b3_real_out.txt`: real-recording checks (loader, leakage, Excel) on the round-1 code.
  - `b_flat.xlsx`, `b_synth.xlsx`, `rec_*.xlsx`: regenerated outputs. The `rec_*` files were compared cell for cell with the round-1 reports.

### `round2/implementer/`: fix round 2
- `baseline_round2/` (13:40): **Round 2 BEFORE**. Events (including rejected rows), summary CSVs and xlsx for 1877, 1878, 2000, 2200 and 2452, produced by the round-1 code. Made by `snapshot.py`.
- `after_try/` (14:08): an intermediate development run, not the final result.
- `after_round2/` (14:14): **Round 2 AFTER**, the final round-2 code.
- `compare.py`, `table.py`: scripts that compare baseline vs after and tabulate the b1 cases.
- `b1_try.txt` (14:08 intermediate), `b1_new_out.txt` (14:14 final): `b1_reaudit_synth.py` re-run against round-2 code.
- `b1_table.txt`: old vs new table for the 113 cases.
- `a3_new_out.txt`: `a3_synth.py` re-run against round-2 code.
- `run_a3/`, `run_b1/`: xlsx written by those runs.
- `dbg.py`, `dbg_cases.py`: implementer debugging helpers.
- `events_before_try.py`: copy of `events.py` taken at 14:07, partway through round-2 development. It is **not** the round-1 version.
- `dev_edit_scripts/edit_*.py`: the scripted edits the implementer applied to `cusum.py`, `events.py`, `jumps.py`, `disaggregation.py`, `p2_steps.py` and the tests during round 2.

### `code_snapshot_round2_as_audited/`
A copy of `src/phase2/*.py` and `tests/phase2/*.py` taken on 2026-12-26, before Audit 3. This is the exact code Audit 3 reviews. Kept because the project has no version control.

### `reports_transcribed/`
The agents' written reports existed only as hand-back messages in the main session; their transcript files are empty pointers. They were **transcribed** into these files by the main session, and each file carries a notice saying so. They are copies of the messages, not files the agents wrote.
- `01_implementer_cusum_initial_2026-12-24.md`
- `02_audit1_initial_cusum_2026-12-24.md`
- `03_implementer_round1_fixes_2026-12-24.md`
- `04_audit2_reaudit_round1_2026-12-24.md`
- `05_implementer_round2_fixes_2026-12-24.md`
- `06_audit3_reaudit_round2_2026-12-26_ORIGINAL_agent_file.md`: **not a transcription**. This is a copy of the file the auditor wrote itself, `audit3_report.md`. Verdict: FAIL.

### `audit3_round2/`: Audit 3 (2026-12-26), run against the round-2 code
A copy of the auditor's `scratchpad/audit3/` folder, with hashes in `MANIFEST_audit3.sha256`. Contents:
- `gen3.py`: the auditor's new generator.
- H1 grid: `h1.py`, `h1_out.txt`, `h1_summary.txt`, `h1_table.txt`.
- M2–M4 batteries: `m234.py`, `m234_out.txt`, `m234_summary.txt`.
- Mechanism traces: `mech3.py`, `mech3_out.txt`.
- Oscillation tests: `wobble*.py`, `wob1*`.
- Other cases: `others.py`, `others_out.txt`.
- The Audit-2 battery re-run against round-2 code: `b1_rerun_out.txt`, compared with the previous run in `b1_old_vs_new.txt`.
- Real-recording comparison: `real3.py`, `cmp_real*.py/txt`, `events_*.csv`, `rec_*.xlsx`.

Left out: `p_*.npy`, per-cycle P arrays derived from the dataset. `real3.py` regenerates them.

### `round3/`: Round 3 fixes and independent audit (2026-12-26 to 2026-12-28)
Hashes are in `MANIFEST_round3.sha256`.
- `audit/round3_audit_report.md`: the auditor's own final report. Verdict: **FAIL** (F1–F4).
- `audit/`: the scripts and machine-readable outputs that reproduce the verdict:
  - `r3grid.py` with `r3grid.csv`: the new grid.
  - `ramp_jump.py`, `soft_noise.py`, `verified_bias.py`, `pair_eq.py`: evidence for F1–F4.
  - The Audit-3 batteries rerun on the round-3 code.
  - `real_r3.py`: the real recordings, the leakage check and the Excel check.
  - `pytest_r3.txt`.
- `implementer/`: the engineer's before/after summary of the Audit-3 battery (`summary_r3.txt`) and the real-recording comparison (`real_before_after.csv`).
- `code_snapshot_round3_as_audited/`: `src/phase2` and `tests/phase2`, exactly as they were audited.

### `round4/`: Round 4 fixes for F1–F4 (2026-12-28), not yet audited
Hashes are in `MANIFEST_round4.sha256`.
- `implementer/`: the engineer's essential outputs:
  - `battery_before_after.txt`.
  - `real_recordings_r3_vs_r4.csv`.
  - `r4_tests_on_round3_snapshot.txt`: the new tests, 23 failing on the round-3 code.
  - `pytest_*.txt`.
  - `audit_before/` and `audit_after/`: the auditor's round-3 evidence scripts, rerun with only their output paths changed.
  - `batt_before/` and `batt_after/`: the Audit-3 batteries.
- `code_snapshot_round4_as_tested/`: `src/phase2` and `tests/phase2`, exactly as they were tested. The auditor confirmed this snapshot is byte-identical to the live code at audit time.
- `audit/`: the auditor's Audit 4 material, with hashes in `MANIFEST_audit4.sha256`:
  - `round4_audit_report.md`: the auditor's own report. Verdict: **FAIL**.
  - `r4grid.py` and the `r4_*.csv` files: the independent grid.
  - The scripts and outputs behind each finding.
  - The real-recording comparison.
  - `regress/`: the round-3 and Audit-3 scripts rerun on the round-4 code.

### `round5/`: final Round 5, fixes for audit-4 findings 1–5 and the ground-truth evaluation (2026-12-28), not yet audited
Hashes are in `MANIFEST_round5.sha256`.
- `code_snapshot_round5_as_tested/`: `src/phase2`, `src/phase2_eval` (the evaluation code, kept separate from the detector) and `tests/phase2`. The main session confirmed these are byte-identical to the live code.
- `implementer/`:
  - ground-truth evaluation outputs in `gt_pilot/` (1878–1882), `gt_full/` (1878–2452) and `gt_1877/`: the summary, per-recording, matches, invalid-marker and cause-analysis CSV files;
  - the real-recording comparison against round 4 (`real_r5_vs_r4.csv`);
  - the Audit-3 and Round 3 regression reruns (`a3_after/`) and the Audit-4 reruns (`a4_after/`);
  - the new tests run on round-4 code (`r5_on_r4/`).
- `audit/`: the final independent Phase 2 audit (2026-12-29), with hashes in `MANIFEST_audit5.sha256`. Verdict: **PASS WITH DOCUMENTED LIMITATIONS**.
  - `final_phase2_audit_report.md`: the auditor's report.
  - Ground-truth cross-checks: `gt_check*`, `spot_check*`, and `gt_full/`, the evaluation rerun, which is byte-identical to the engineer's.
  - The significance-rule ablation (`sig_rule_ablation*`).
  - The new grid (`r5grid.py`, `r5_*.csv`).
  - Real recordings (`real_r5*`).
  - Round-4 evidence reruns (`r4rerun/`).

### Note on `MANIFEST.sha256` and this README
`MANIFEST.sha256` (2026-12-26) holds the hash of the first version of this README. The main session has since added the round 3, 4 and 5 sections to this file. So `sha256sum -c MANIFEST.sha256` reports `./README.md: FAILED`. This is expected, and every other entry verifies. The README is a running index, not audit evidence.

## Parameters used in testing
The parameter values are in the code snapshots: `CusumConfig` in `cusum.py` and `VerifyConfig` in `events.py`. They are also summarised in the transcribed reports 01, 03 and 05. No separate config files exist.

## Missing evidence (stated, not recreated)
1. **No Round 1 BEFORE snapshot.** Outputs of the initial CUSUM code were never saved as files before round 1. The original `reports/phase2/*.xlsx` were overwritten by round 1. The only record is the tables in transcribed reports 01 and 02.
2. **No initial CUSUM source code.** No copy of `cusum.py` or `events.py` from before round 1 exists (no version control).
3. **No round-1 source code.** Likewise, nothing from before round 2, apart from the partial mid-development `events_before_try.py`.
4. **No Audit 1 raw synthetic output.** `a3_synth.py` printed to the console only. Its results survive only in transcribed report 02.
5. **No agent transcripts.** The task output files are empty pointers (0 bytes).
6. **Waveform copies deliberately not preserved.** `v1877.npy` and `i1877.npy` (copies of master-dataset waveforms) were left out, so the dataset is not duplicated. They can be reproduced exactly with `phase2.dataset_loader.load_aggregate_recording(1877)`.

## Owner-created files outside this folder
`reports/phase2/recording_1877_ground_truth.xlsx` and `reports/phase2/recording_1877_cusum.xlsx` were made by the project owner (confirmed 2026-12-26). They are not part of the pipeline or of this audit evidence.
