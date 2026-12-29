<!--
TRANSCRIPTION NOTICE: NOT a file written by the agent. Copied by the main session on 2026-12-26 from the
data-auditor's hand-back message (content verbatim, layout lightly reflowed). Raw outputs preserved in
../round1/reaudit/ (b1_out.txt, b3_real_out.txt, b1_reaudit_synth.py, b2_mech.py).
-->

# data-auditor report — Audit 2: re-audit of fix round 1 (2026-12-24, ~13:00)

**Overall: FAIL — one blocking new finding (H1).** The three first-audit findings are fixed, but a real switch during slow background drift can disappear with no row and no flag (synthetic steps 10–300 W).

| Area | Verdict |
|---|---|
| Dataset integrity | PASS |
| Phase 1 protection | PASS |
| Input correctness | PASS |
| CUSUM detection | FAIL (H1) |
| Event verification / signatures | PASS WITH ISSUES (M2–M4) |
| Ground-truth leakage | PASS |
| Excel report | PASS |
| Signature grouping | NOT YET IMPLEMENTED |

## Evidence
SHA-256 = baseline; no Phase 1 file newer than 2026-12-23 23:59:59; changed files exactly the six claimed (12:46–12:52), reports 12:53. Leakage: imports numpy/pandas/dataclasses + local modules; h5py-blocked run OK on 5 recordings; loader bit-exact. Tests 121 / 186+9 confirmed. Excel: 24 summary rows, counts consistent, regenerated identical. 1877 claims confirmed; 333→339 re-anchor correct. 4.443 s −14.03 → −3.49 explained by window placement (restart rule cusum.py:119-120 caps post-window at 292; ~17 cycles × 0.2 W/cycle ≈ 3.4 W); J = −1.02 W pure slope; rejection correct.

## Before/after on auditor generator (b1_reaudit_synth.py)
| Case | Before | After |
|---|---|---|
| Ramp 120→90 W/3 s | 2 spurious Uncertain OFF | 0 listed; 5 rejected |
| Ramp 0→40 W/2 s | 2 spurious Uncertain ON | 0 listed; 4 rejected |
| ±40 W ramps 5/2/1 s; noisy; −10 W/5 s | — | 0 listed |
| ±40 W ramps 0.5–0.15 s | — | 1 listed each, Uncertain gradual/multi-step |
| Ramp then real 15/20/8 W | — | Verified |
| +300/+30/−30/+10 W step mid 0→60 W/3 s ramp | — | ALL MISSED, no flag |
| +10/+20 W on 0.1 W/cyc drift | — | MISSED |
| +10/+20 W on ±0.05 W/cyc drift | — | Verified, ΔP err ±0.8 W |
| Drift, 40 W, 25 W 18 cycles later | — | 40 W MISSED |
| Steps 0.05/0.15 s | MISSED silently | Found, Uncertain near boundary |
| Early ON cycles 3/6/9 etc. | — | Found, near boundary, ΔP err ≤0.7 W |
| Step 0.001/0.01 s | — | Not detected (physical limit) |
| Step 0.02 s | — | ΔP 170.5 vs 300 W, Uncertain |
| Two early steps (2, 7) | — | first lost |
| Start inside inrush tail | — | 1 rejected gradual |
| 50 / 59.95 Hz | Verified | Verified |
| Small 6–20 W, 5 seeds (50 events) | Verified | 50/50 Verified |
| Inrush 400 W ×5 τ .05/.15; 50 W ×3; 20 W ×4 | Verified | Verified |
| Inrush 400 W ×3 τ 0.4; 1000 W ×6 τ 0.2 | — | ON Uncertain + spurious listed OFF (−54.7/−32.8 W) |
| Soft start 2–3 cycles | — | Verified |
| Soft start 5 cycles | — | 10 W V; 50/300 W unsettled |
| Soft start 10 W over 8/10/20 cycles | — | Rejected: gradual (lost) |
| Soft start 50/300 W 8–20 cycles | — | Uncertain gradual |
| 8 W then 300 W, 24 apart | Verified | Verified |
| 8 W then 300 W, 15 apart | merged | merged |
| 300 W inrush + 30 W 18 later | — | One Verified +332.5 W, 30 W absorbed |
| −200 OFF then +200 ON 12 apart after ramp | — | Rejected below min |
| False alarms 5×60 s | 0/2 rej/0 | 0/2 rej/0 |

## Issues
- H1 (blocking): steps on drift lost. Change point (cusum.py:189-198) before real step; J search/re-anchor (events.py:219-233) stops before alarm; Rejected (events.py:265-268). Post-alarm wait (cusum.py:119-125) skips cycles (+300 W case: alarm 119, 30 cycles unmonitored). test_step_during_ramp_kept_and_reanchored (test_p2_events.py:251) passes only due to 300 W base.
- M2: soft starts rejected/downgraded (events.py:154-168); docstring events.py:45-46 claim only holds for ≤3-cycle rises.
- M3: second switch during inrush absorbed into Verified (events.py:257-258 `_overshoots`).
- M4: long inrush tails create candidates (cusum.py:119-120); 2000 4.3741 s spurious "2 overlapping candidates merged", abrupt_dp_w 528 vs ΔP 61.
- L5: early-boundary limits.
- L6: test quality (test_unsteady_window_flagged enshrines wrong 1.0 s timestamp; missing soft-start, small-base drift, long tail, settling tests).

## Required corrections
1. H1: cover alarm cycle; never reject if |J| ≥ min ΔP up to alarm; no silent post-alarm skip; regression tests.
2. M2: multi-gap J / Uncertain for short monotonic rises, or document limit.
3. M3: look for same-direction jump after inrush peak.
4. M4: full trend test for immediate restart after inrush ON, or suppress decaying-tail candidates.
5. L5/L6 tests.
