<!--
TRANSCRIPTION NOTICE: NOT a file written by the agent. Copied by the main session on 2026-12-26 from the
data-engineer's hand-back message (content verbatim, layout lightly reflowed). Implementer CLAIMS.
-->

# data-engineer report — Fix round 1 (audit findings 1–3), 2026-12-24 ~12:52

All three findings fixed. Phase 2: `121 passed in 3.87s`; full: `186 passed, 9 deselected in 6.62s`. Five reports regenerated; SHA-256 unchanged. 1877 4.443 s item now rejected. No previously Verified event changed status/time/ΔP.

## Files changed
- cusum.py: docstring corrected; `backward` column; `_backward_change()` (backward CUSUM from first steady reference); `steady_windows()` returns spread-only flag; new restart rule (restart at once if window at restart passes spread test); info `initial_reference_cycle`, `settling_cycles_skipped`.
- events.py: abrupt vs gradual (`_best_jump`, `_abrupt_jump`, `_windows`, `_delta`); re-anchoring with staircase guard; partial edge windows; statuses "Rejected: gradual change", "Uncertain: gradual or multi-step change", "Uncertain: next candidate too close"; columns `cusum_change_cycle`, `abrupt_dp_w`.
- disaggregation.py: summary rows "Initial reference start", "Cycles not monitored (settling after alarms)".
- p2_steps.py: ramps; test_p2_cusum.py, test_p2_events.py: new tests, exact assertions.

## New parameters (VerifyConfig)
jump_cycles 3; jump_search_cycles 2; min_abrupt_fraction 0.5. CusumConfig values unchanged.

## Drift criterion
J(x) = median(P[x+1:x+4]) − median(P[x−3:x]). Rejected: gradual change if no cycle between pre and post windows has |J| ≥ min ΔP. Uncertain if |J at anchor| < 0.5·|ΔP|. Re-anchor if largest J > 2 cycles from CUSUM point and no other jump ≥ min ΔP skipped. Early events: backward CUSUM, at most one change, "Uncertain: near boundary".

## Recording 1877 before → after
Before: 6 cand, 5 listed (4 V / 1 U), 1 rej. After: 7 cand, 4 listed all Verified, 3 rej; initial reference cycle 0; 0 cycles not monitored.
| t | Event | ΔP | ΔQ | ΔIrms | Status |
|---|---|---|---|---|---|
| 1.3579 | ON | 51.50 | 12.06 | 0.4336 | Verified |
| 2.9421 | ON | 67.93 | 16.70 | 0.5823 | Verified |
| 5.6603 | OFF | -48.61 | -11.63 | -0.4096 | Verified (re-anchored 333→339) |
| 7.1111 | OFF | -43.67 | 1.00 | -0.3582 | Verified |
Rejected: 3.759 s −1.60 below min; 4.443 s −3.49 (abrupt −1.02) below min; 4.927 s −7.66 gradual.

Other: 1878 5(3/2/0) → 4(3/1/1) (4.025 s tail OFF now gradual); 2000 7(4/3/0) → 6(4/2/1) (5.557 s tail rejected; 4.374 s ON +61.18 W was +62.82, now also "2 overlapping candidates merged"); 2200, 2452 unchanged.

## Limitations (as reported)
Fluctuating background: step keeps timestamp where fluctuation began (2.0 s step reported at 1.0 s, Uncertain); step on ramp Uncertain; second switch during inrush wait absorbed (1878: 51, 2000: 55 cycles not monitored); backward pass at most one change; first cycles single pre-level; thresholds from physics/synthetic only.

Integrity: SHA-256 `4e2c4e1f8e5c2d553644318c29a8f177e00d79e4b5390e1b2c876c706494d7bd`; Phase 1 untouched.
