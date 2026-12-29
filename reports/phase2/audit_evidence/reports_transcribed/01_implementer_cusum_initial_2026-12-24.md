<!--
TRANSCRIPTION NOTICE: This is NOT a file written by the agent. The data-engineer agent's report existed only as a
hand-back message in the main Claude Code session (its transcript file is an empty pointer). The main session
copied the message text into this file on 2026-12-26, verbatim apart from removed indentation.
Content = implementer CLAIMS, not audit conclusions.
-->

# data-engineer report — initial CUSUM implementation (2026-12-24, ~11:10)

Adaptive CUSUM detection, steady-state verification and the ΔP/ΔQ/ΔIrms signatures are working and wired into `disaggregate()`. All 80 Phase 2 tests and the full default suite pass. Recording 1877 and four more aggregate recordings were run; reports are in `reports/phase2/`. Every event is `Unassigned` (no grouping, no evaluation, no ground truth). The master SHA-256 matches the baseline.

## 1. Files
**Created:** `src/phase2/cusum.py` (`CusumConfig`, `robust_sigma`, `steady_tolerance`, `steady_windows`, `detect_changes`); `src/phase2/events.py` (`VerifyConfig`, `verify_events`, merging, status rules); `tests/phase2/p2_steps.py`; `tests/phase2/test_p2_cusum.py` (17 tests); `tests/phase2/test_p2_events.py` (20 tests); reports 1878/2000/2200/2452 (1877 regenerated).
**Modified:** `disaggregation.py` (runs CUSUM + verification, Events sheet with `Unassigned`, new summary rows, optional `cusum_config`/`verify_config`, returned dict holds `candidates`, `cusum`, `events`, `verification`, `events_sheet`); `report.py` (Status column width 60 only); `__init__.py` (docstring); `test_p2_loader_report.py` (one assertion: `Detected events == 0` for constant load, "grouping not implemented").

## 2. Parameters
CusumConfig on per-cycle P:
| Parameter | Value | Reason |
|---|---|---|
| sigma | 1.4826·MAD(diff P)/√2 | robust; switching steps don't inflate it |
| k_sigma / k_floor_w | 3.0 / 2.0 W | k = max(3σ, 2 W) |
| h_sigma / h_floor_w | 12.0 / 10.0 W | h = max(12σ, 10 W) |
| ref_cycles | 10 | steady cycles that start the reference |
| max_settle_cycles | 60 (~1 s) | longest wait for a steady reference after restart |
| steady tolerance | spread ≤ max(3 W, 6σ, 2 % of median), half-window medians differ ≤ tol/4 | |

Reference = running mean since steady window began. Change point = cycle after the triggering sum last left zero. Restart at alarm + 1.

VerifyConfig: window_cycles 10; guard_cycles 3; max_settle_cycles 60; min |ΔP| = max(5 W, 8σ). ΔX = median(post) − median(pre). ON if ΔP>0. Timestamp = start_sample/fs. Candidates <16 cycles apart merged ("Uncertain: N overlapping candidates merged"). Status precedence: Rejected below minimum ΔP → Uncertain reasons → Verified. Rejected counted in summary, not listed in Excel. ΔQ blank unless windowing passed and all window cycles regular.

## 3. Tests
- `pytest -q tests/phase2`: `80 passed in 3.62s`
- `pytest -q`: `145 passed, 9 deselected in 7.44s`

## 4. Recording 1877
10.0 s, 300000 samples, 599 cycles, 59.966 Hz, windowing PASS. sigma 0.043 W → k = 2.00 W, h = 10.00 W. 6 candidates → 5 listed (4 Verified, 1 Uncertain), 1 rejected.

| t (s) | Event | ΔP (W) | ΔQ (var) | ΔIrms (A) | Status |
|---|---|---|---|---|---|
| 1.3579 | ON | 51.50 | 12.06 | 0.4336 | Verified |
| 2.9421 | ON | 67.93 | 16.70 | 0.5823 | Verified |
| 4.4429 | OFF | -14.03 | -8.73 | -0.1270 | Uncertain: unsteady pre-window; unsettled transition (possible multiple steps) |
| 5.6603 | OFF | -48.61 | -11.63 | -0.4096 | Verified |
| 7.1111 | OFF | -43.67 | 1.00 | -0.3582 | Verified |
| (3.759) | OFF | -1.60 | | | Rejected: below minimum ΔP (not listed) |

## 5. Additional recordings (all windowing PASS, k/h at floors)
**1878** (sigma 0.029 W; 5 cand → 5 events, 3 V / 2 U, 0 rej): 1.224 ON 51.12 V; 2.992 ON 482.12 U (unsteady post-window, large inrush); 4.025 OFF -7.17 U (unsteady pre-window, inrush tail); 5.643 OFF -472.43 V; 6.810 OFF -46.38 V.
**2000** (sigma 0.040 W; 7 → 7, 4 V / 3 U, 0 rej): 1.641 ON 373.46 V; 4.374 ON 62.82 U (unsteady post); 5.557 OFF -6.55 U (unsteady pre); 8.274 ON 62.93 V; 11.724 OFF -356.80 U (unsettled transition); 14.357 OFF -57.84 V; 16.440 OFF -61.05 V.
**2200** (sigma 0.667 W; 5 → 4, 3 V / 1 U, 1 rej): 1.728 ON 375.67 V; 4.930 ON 45.53 V; 8.082 OFF -42.58 V; 9.883 OFF -368.74 U (near boundary); (6.714 OFF -0.63 rejected).
**2452** (sigma 0.013 W; 5 → 4, 4 V, 1 rej): 1.541 ON 523.60 V; 6.842 OFF -523.07 V; 10.942 ON 16.10 V; 13.893 OFF -17.26 V; (4.708 ON 1.83 rejected).

## 6. Limitations (as reported)
Slow drift produces candidates (1877 4.44 s probably drift); long inrush (1878, 2000) gives unsteady-post ON plus small Uncertain tail OFF; blind spot while settling; first 10 cycles undetectable; CUSUM uses P only; two flagged OFFs look like real OFFs; parameters from signal only, accuracy vs ground truth unknown.

## 7. Integrity (as reported)
Master SHA-256 `4e2c4e1f8e5c2d553644318c29a8f177e00d79e4b5390e1b2c876c706494d7bd`; Phase 1 untouched; only recordings 1877, 1878, 2000, 2200, 2452 loaded.
