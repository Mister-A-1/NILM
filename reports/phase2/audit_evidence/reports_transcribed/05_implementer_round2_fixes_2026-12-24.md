<!--
TRANSCRIPTION NOTICE: NOT a file written by the agent. Copied by the main session on 2026-12-26 from the
data-engineer's two hand-back messages for round 2 (content verbatim, layout lightly reflowed).
Implementer CLAIMS — NOT yet independently audited at the time of copying.
Raw outputs in ../round2/implementer/.
-->

# data-engineer report — Fix round 2 (H1, M2, M3, M4, L5, L6), 2026-12-24 ~14:15

All six findings addressed. Phase 2 `165 passed`; full `230 passed, 9 deselected`. Every previously Verified real event unchanged; only change is the M4 case in 2000. disaggregate() interface, two sheets and event columns unchanged.

## Files changed
- src/phase2/jumps.py (new): trend-corrected jump statistic K, two tests, peak picking.
- src/phase2/events.py (rewritten): wider transition region, re-anchoring guards, rejection rule, soft-transition rule, settling split, close-switch separation, absorption of jump-free candidates; new config `fit_cycles`, `max_jump_gap`, `curvature_gate`, `reanchor_min_fraction`, `max_rise_cycles`, `max_soft_slope_fraction`.
- src/phase2/cusum.py: candidate column `resume_cycle`; docstring on settling waits and first-cycle limit. No detection parameter changed.
- src/phase2/disaggregation.py: wording of "Initial reference start" (states first-cycle limit) and unit of "Cycles not monitored…" ("cycles (CUSUM paused; scanned for jumps)").
- tests/phase2/p2_steps.py: soft start, inrush, drift generators.
- tests/phase2/test_p2_events.py: merged test → `test_closely_spaced_switches_separated_and_uncertain`, `test_overlapping_jumps_merged_and_uncertain`; wobble test → `test_step_after_load_wobble_reported_at_the_step` (expects 2.0 s); first-cycle wording assertion.
- tests/phase2/test_p2_transitions.py (new): 43 regression tests.
- reports/phase2/recording_{1877,1878,2000,2200,2452}.xlsx regenerated.
- Unchanged: report.py, features.py, validation.py, dataset_loader.py, run.py, test_p2_cusum.py.

## Root causes and fixes
- K: lines fitted to 4 cycles before and after a 1–3-cycle transition; K = difference at transition middle; 0 on linear ramps, D on a step. Jump placed at transition's last cycle; 2 % per-extra-cycle tie penalty; curvature gate > 3 noise SD; local break test > 3 × robust scatter of 6 neighbouring diffs × √(g+1); significant if ≥ min ΔP = max(5 W, 8σ).
- H1: transition region change point −2 to max(alarm+2, resume_cycle−1+2), capped at next candidate. Re-anchor to most significant jump only if change point has no own jump, no earlier jump (staircase), K ≥ 80 % of ΔP (`reanchor_min_fraction` 0.8). "Rejected: gradual" only if no significant jump in region. Settling-wait cycles scanned; jump beyond post-window → new candidate (`cusum_change_cycle = -1`).
- M2: no significant jump but steady pre, rise ≤ `max_rise_cycles` 24 (0.4 s), steady post, flank slope × (rise+window) ≤ 0.25·|ΔP| (`max_soft_slope_fraction`) → "Uncertain: soft transition over N cycles".
- M3: between anchor+8 and post-window start, a same-direction jump passing tests and moving P ≥ min ΔP is split: "Uncertain: switch inside transition of previous candidate"; main event → "Uncertain: contains another switch during settling (split)"; remainder < min → "Rejected: no switch left after split".
- M4: tail candidates have no significant K → "Rejected: gradual change"; jump-free candidates inside neighbour's 16-cycle window → "Rejected: gradual change (within transition of adjacent candidate)"; well-separated jumps → "Uncertain: closely spaced switches (ΔP from jump)".
- L5: documented in cusum.py docstring and summary row; within 7 cycles of an edge K not used.
- L6: tests added; wobble test fixed.

## Regression table (auditor's b1_reaudit_synth.py, 113 cases; 26 changed, 87 identical)
| Case | Old | New |
|---|---|---|
| +30/−30/+10/+300 W mid 0→60 W/3 s ramp (100 W base) | MISSED | Found, Uncertain "next candidate too close; unsteady pre-window", t −0.87; window ΔP +4.8 to +5.2 W over (slope), K exact |
| +10/+20 W on 0.1 W/cyc drift | MISSED | Verified, t −0.87, ΔP +1.6 W (drift) |
| Drift, 40 W, 25 W 18 later | 40 W MISSED | Both Verified |
| Ramp, −200 OFF, +200 ON 12 later | MISSED | Both exact, Uncertain closely spaced |
| 8 W + 300 W 15 apart | merged +308 W | Two exact rows, Uncertain closely spaced |
| 300 W inrush + 30 W 18 later | One Verified +332.5 | +299.8 and +32.7 W, both Uncertain (split) |
| 10 W soft start 8/10/20 cycles | MISSED | Uncertain soft transition, ΔP exact |
| 50/300 W soft 8/10/20 | Uncertain gradual | Uncertain soft transition |
| 10 W soft 5 cycles | Verified | Uncertain soft transition over 4 |
| 50/300 W soft 5 cycles | unsettled | gradual or multi-step |
| Inrush 400 W ×3 τ0.4; 1000 W ×6 τ0.2 | ON + false OFF | ON only |
| ±40 W ramp over 0.5 s | EXTRA listed | Not listed |
Unchanged: drift cases unlisted; R2 ramp-then-step Verified; small switches all Verified; 50/59.95 Hz Verified; early cycles 3–9 near boundary; inrush τ .05/.15 Verified; flat signals 0 reported; still MISSED: 0.001/0.010 s, first of two early steps; still listed: ±40 W ramps ≤0.33 s. a3_synth.py new run: 0 missed, 0 extra; spikes rejected; two ON 3 apart still one Uncertain; 8 apart now split exactly.

## Real recordings vs Step 0 snapshot (baseline_round2 vs after_round2)
1877, 1878, 2200, 2452 identical. 2000 4.3741 s ON (+61.18 W, unchanged): status "Uncertain: unsteady post-window; 2 overlapping candidates merged" → "Uncertain: unsteady post-window"; candidate at cycle 273 now its own "Rejected: gradual change (within transition of adjacent candidate)"; rejected count 1 → 2. Internal abrupt_dp_w differs (K replaces J; e.g. 1877 51.57 → 53.62 W), not in Excel. Dev artefacts fixed before finishing: +8.7 W split in 1878 inrush decay; spurious splits in 2000 motor run-up (+16.9, −19.9, −86.6 W).

## Limitations (as reported)
Window ΔP on ramps includes slope (K exact internally); OFF during inrush settling not separable; long inrush τ ≥ 0.2 s Uncertain with inflated ΔP; ≤0.33 s 40 W ramps listed as Uncertain; switches 3 cycles apart merged; first-cycle limits; soft-start timestamp ~1 cycle; no ground truth → accuracy unknown.

## Integrity (as reported)
SHA-256 `4e2c4e1f8e5c2d553644318c29a8f177e00d79e4b5390e1b2c876c706494d7bd`; no Phase 1 / pyproject / .claude / dataset change; no deps; no grouping; token-scan test passes.

## Pause hand-back (second message)
No edit in progress at pause. `pytest tests/phase2 -q` → 165 passed in 10.88s; `pytest -q` → 230 passed, 9 deselected in 11.38s. Reports written 14:14:02–14:14:09 after last source change 14:13:13. Noted `recording_1877_ground_truth.xlsx` (13:16) and `recording_1877_cusum.xlsx` (13:31) in reports/phase2 were not created or touched by the agent.
