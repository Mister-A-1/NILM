<!--
TRANSCRIPTION NOTICE: NOT a file written by the agent. The data-auditor's report existed only as a hand-back
message in the main session. Copied by the main session on 2026-12-26 from that message (content verbatim,
layout lightly reflowed). Scripts referenced are preserved in ../audit1_initial_cusum/.
-->

# data-auditor report — Audit 1: initial CUSUM detection (2026-12-24, ~11:20)

**Overall result: PASS WITH ISSUES.** No blocking defects. Every implementer claim checked out. Three medium/low issues.

| Area | Verdict |
|---|---|
| Dataset integrity | PASS |
| Phase 1 protection | PASS |
| Input correctness | PASS |
| CUSUM detection | PASS (with issues 1 and 3) |
| Event verification / signatures | PASS (with issue 2) |
| Signature grouping | NOT YET IMPLEMENTED |
| Ground-truth leakage | PASS |
| Excel report | PASS |
| Evaluation against ground truth | NOT YET IMPLEMENTED |

## Evidence
- SHA-256 of master: `4e2c4e1f8e5c2d553644318c29a8f177e00d79e4b5390e1b2c876c706494d7bd` (= baseline); mtime 2026-12-23 03:40:53.
- Phase 1: `find -newer` 2026-12-23 23:59:59 → nothing in src/nilm_data, scripts, datasets, top-level tests, reports *.md/*.json, DATASET_SPECIFICATION.md, pyproject.toml. Newest Phase 1 file 2026-12-23 03:50.
- Loader: dataset_loader.py 38–41 enforce 1877–2452 (1876, 2453, 1 rejected at runtime); 45–47 source_subset check; 48–51 units.
- h5py spy: only recordings/<id>/{voltage,current,metadata}, attrs source_subset, sampling_rate_hz, units. Voltage/current byte-identical to Phase 1 NILMDataset.waveforms() for 1877, 1878, 2000, 2200, 2452.
- Frequency measured, 1877 = 59.966 Hz, 599 cycles (independently confirmed). 50 Hz / 59.95 Hz synthetic OK.
- Leakage: all nine modules read; disaggregate() ran on 5 preloaded recordings with h5py.File patched to raise — completed, no .h5 opened, inputs unchanged.
- CUSUM review: cusum.py 119–121 standard two-sided recursion; 54/103/104 sigma, k, h as claimed; change point last-zero+1; restart alarm+1 (137); timestamp starts[first]/fs (events.py:172); errors −0.51 to +0.13 cycles.
- Tests: 80 passed; full 145 passed, 9 deselected. Weak: overlapping test accepts either of two statuses; leakage test token-only; all tests at exactly 60.000 Hz; no early-step or ramp test.
- Excel: all 5 open, 2 sheets, correct columns, all Unassigned, ON/OFF = sign ΔP, counts consistent, regenerated cell-for-cell identical.
- 1877 confirmed exactly; independent per-cycle P medians give +51.50, +67.93, −48.61, −43.67.

## Auditor synthetic results (generator a3_synth.py)
| Case | Result | t err (cycles) | ΔP / ΔQ / ΔIrms error |
|---|---|---|---|
| +500 W/+200 var step | 1/1 Verified | −0.27 | 0/0/0 |
| −800 W, capacitive Q | 1/1 Verified | −0.51 | 0/0/0 |
| Clean ON/OFF 6, 10, 12, 15, 20 W | 10/10 Verified | +0.13/−0.16 | 0 |
| Noisy 10/15/20 W, 3 seeds | 18/18 Verified, 0 extra | +0.13/−0.16 | ≤0.25 W/≤0.13 var/≤0.0024 A |
| 6 events, mixed, noisy | 6/6 Verified | −0.45 | ≤0.14 W/≤0.32 var/≤0.0015 A |
| 3rd harmonic load | 2/2 Verified | −0.45 | 0 |
| 59.95 Hz / 50 Hz | 2/2 each | −0.25 to −0.45 | ≤0.43 W |
| Step at 0.05 s or 0.15 s | MISSED, not flagged | | |
| Step at 0.30 / 0.45 s | Verified | −0.45 | 0 |
| Step at end −0.05/−0.1/−0.2 s | Uncertain: near boundary | −0.45 | 0 |
| 900 W spikes 1/3/8 cycles | Rejected (by design) | | |
| Two ON steps 3 or 8 cycles apart | 1 event, Uncertain: possible multiple steps | | net |
| Two ON steps 15 cycles apart | merged, Uncertain | | net |
| Two ON 17–70 apart; ON/OFF 20 apart | 2/2 Verified | | 0 |
| Slow ramp 120→90 W / 3 s | 2 extra OFF (−10.7, −12.7 W) Uncertain | | |
| Slow ramp 0→40 W / 2 s | 2 extra ON (+13.5, +24.5 W) Uncertain | | |
| False alarms flat 5×60 s | white 0; wander 2 rejected, 0 reported; clean 0 | | |

## Issues
1. Medium — slow drift reported as ON/OFF (events.py:141–157). 1877 4.4429 s "OFF −14.03 W" is a smooth ramp (115.1 W at cycle 215 → 94.6 W at 329); alarms 243/278 for change points 225/266; post-window pushed to 316.
2. Low–medium — step in first ~10 cycles / reference wait silently lost (cusum.py:82–90, 110–118); docstring cusum.py:14–15 untrue.
3. Low — test gaps; test_p2_events.py:254–262 accepts either status.
4. Informational — spikes and close ON/OFF pairs only counted; near-end ON/OFF falls back to CUSUM direction (events.py:169).

## Required corrections
1. Separate drift from switching; ramp test; re-describe 1877 4.44 s.
2. Fix cusum.py docstring or flag start blind spot.
3. Add missing tests, tighten assertion.

Note: the first audit's raw synthetic output was printed to the agent's console only; it was not saved to a file (see README "Missing evidence").
