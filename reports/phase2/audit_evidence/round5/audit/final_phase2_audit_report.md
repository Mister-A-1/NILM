# Final independent Phase 2 audit (Round 5)

Auditor: data-auditor (read-only). Date: 2026-12-29. Code audited: live `src/phase2`, `src/phase2_eval` and `tests/phase2`. These are byte-identical to `reports/phase2/audit_evidence/round5/code_snapshot_round5_as_tested/`.

## Verdict: PASS WITH DOCUMENTED LIMITATIONS

- All five Round 4 findings are fixed. I re-ran my own Round 4 evidence on the Round 5 code.
- My grids and batteries produced 0 incorrect Verified rows (wrong direction, or |ΔP| error above tolerance):
  - Round 4 grids
  - Round 3 and Audit 3 regression batteries
  - a fresh Round 5 grid (FLOOR, ABS, MILDW, VSCENE)
- Both ground-truth figures reproduce exactly from my own rerun: F1 0.638 (all recordings) and 0.855 (349-recording clean subset).
- An independent re-implementation of matching on 45 recordings gives 0 disagreements.
- Dataset and Phase 1 integrity are intact.
- One new code defect was found (finding A below). It is minor: it lowers sensitivity near the detection floor on synthetic white noise and has no effect at real-recording noise levels.
- Sign-off is the owner's decision.

## Findings

| ID | Severity | Reproduction | Root cause | Failures / total | Real or synthetic | Action |
|---|---|---|---|---|---|---|
| A | Minor | White-noise steps of k·σ̂ (σ̂ about 0.7–1 W, bases 50–3000 W, 60.05/49.97 Hz). `sig_rule_ablation.py` | `events.py:624`: `margin = WANDER_MARGIN if k_sd > WANDER_RATIO * white else WANDER_MARGIN`. Both branches give 1.33, so the "wander-only" margin is always on. This contradicts the comments at lines 12/394 and the "inactive in white noise" claim. The effective white-noise threshold rises from 8σ to about 10.6σ. | Detected, shipped vs rule neutralised in-process: 10σ 44/64 vs 62/64; 12σ 55/64 vs 64/64; 14σ 62/64 vs 64/64. 0 extra rows in either mode. | Synthetic only. Real recordings have cycle-to-cycle P noise of 0.02–0.06 W, so 10.6σ is under 1 W, far below the 5 W ΔP floor. All 5 regression recordings are unchanged. | Document the actual behaviour (a 1.33 margin always applies). A fix is optional and would need a re-test. |
| B | Limitation | Soft starts (1–3 s) on wandering base loads (r4grid SOFT/SOFT2) | Wander inflates the local K scatter and the stability checks, so a slow rise is not separable from base wander | White noise 225/225. Wander 0.1 %: 75/90 (83 %). Wander 0.4 %: 66/135 (49 %); 30 W 9 %, 150 W 53 %, 600 W 84 %. 0 wrong direction. 9 small Uncertain extras. | Synthetic | Document. Misses are conservative, not mislabels. |
| C | Limitation | Switch pairs fewer than 5 cycles apart | Below the steady-state window they merge | Gap 3–4 opposite pairs: 48/48 give one explicit "possible cancelling ON/OFF pair" row. Gap 2: older-style Uncertain/Rejected wording. Unequal gap-3 merges: 3 rows of net sign, flagged multi/transient, never Verified. | Synthetic | Document |
| D | Limitation | Switches 6–21 cycles into a steep ×5 inrush decay; 3 switches within 75 ms | Transient masks the step | 7/476 true switches without a row (jump_vanish). Main rows are Uncertain. | Synthetic | Document |
| E | Limitation | Near-floor steps (10 W on 3000 W at a high noise level) | Detection floor | ABS grid 191/192 | Synthetic | Document |
| F | Evaluation note | Cancel rows in GT matching | Net ΔP is about 0, so their ON/OFF sign is arbitrary | 152 cancel rows: 46 matched, 106 FP. Excluding them from the clean subset: P 0.895, R 0.819, F1 0.856 (unchanged). | Real | Document |

No Major or Critical findings.

## 1. Round 4 findings and Round 5 fixes

All results are my reruns in `r4rerun/`.

- **#1 Cancelling pairs.** 48/48 pairs 3–4 cycles apart give exactly one Uncertain row: "possible cancelling ON/OFF pair (not an appliance signature; ΔP = net change)". None are Verified. The Excel structure is unchanged.
- **#2 Drift and stability.**
  - SLOWN: 49/54 found (the 5 lost are 40 W at 1500–3000 W with strong wander). Extras: 25 → 0. 0 bad out of 18 Verified.
  - MILDW (new): 20–200 W steps during 0.05–0.2 % wander. 192/192 found; 154 Verified, 0 bad.
- **#3 Verified magnitude and direction.**
  - HOLD: 336/336 found; 0 bad out of 232 Verified.
  - H1 battery: 720 runs; 0 bad out of 232 Verified. The marginal 3.2 W cases from Round 4 are gone.
  - VSCENE (new, 300 scenes, 896 switches, 127 V, Q loads): all found; 0 bad out of 513 Verified.
- **#4 Length correction and wander significance.**
  - `p_w` is length-corrected and used throughout (CUSUM, σ, jumps). `p_raw_w` is retained.
  - jump_vanish (identity substitution valid because P is already corrected): 518 significant jumps, 1 without a row (−6 W noise-level jump at the recording start).
  - The wander rule excluded 83 jump cycles, none with |K| ≥ 50 W.
- **#5 Cluster loss.** cluster_loss 0/540; second variant 0/540.
- **Regressions from Rounds 1–3.** None reintroduced:
  - r3grid: H1p lost 1/288; 0 bad Verified; 0 Verified extras.
  - PAIR gap 3–4 losses are the documented merges.
  - ramp_jump 3/3; verified_bias 0 Verified; h1_base 0/128; pair_eq 20/20 split; wobble produces only the genuine end step.

## 2. Soft starts under weak and strong flicker

The engineer reported 79 % / 47 %. I reproduced 83 % (0.1 % wander) and 49 % (0.4 % wander); white noise was 100 %.

- Misses depend on size (30 W hardest) and weakly on base load. Duration has little effect.
- No missed soft start produced a wrong-direction row; the detected ones were never Verified wrongly.
- This is a documented limitation, not a failure: the result is conservative and stays within the owner's stated 85–90 % practical target for typical cases.

## 3. Ground-truth methodology (`src/phase2_eval`)

- **Markers.** Time = index / fs, using per-recording fs (30 kHz in all 575 recordings).
  - ON and OFF markers are read per appliance from the Phase 1 metadata, so multi-appliance recordings are handled.
  - Out-of-range indices are kept, flagged `index_out_of_range`, counted (131) and excluded from TP/FN. None are silently repaired.
  - My independent re-read gives 0 count or flag mismatches over 575 recordings.
- **Matching.**
  - Global greedy by |dt|, one-to-one, same direction, |dt| ≤ 3 cycles at the measured frequency.
  - My own maximum-cardinality matcher, reading back the Excel output on 45 recordings (20 flagged, 25 clean), gives 0 differences in TP/FP/FN.
- **Timing.** Median |dt| 8.4 ms, p90 14.5 ms. Signed median −8.1 ms, about half a cycle, which is consistent with start-of-cycle timestamps. Widening the tolerance to 6 and 12 cycles changes TP little (1662 → 1682 → 1722).
- **Sets.** "Verified" = Verified rows only; "listed" = Verified + Uncertain. Rejected rows are never listed.
- **Separation from ground truth.** The detector runs first and markers are read afterwards.
  - `src/phase2` imports neither `phase2_eval` nor NILMDataset.
  - Its only Phase 1 imports are `nilm_data.schema` constants.
  - A token scan finds ground-truth words in docstrings only.
  - With file readers blocked during `disaggregate()` there are 0 read-mode opens, and the inputs are unmodified.
- **Hand spot-check** of 10 recordings (1880, 1937, 1994, 2051, 2120, 2300, 1934, 2010, 2232, 2401): matches are correct.
  - 2300: markers sit where there is no level change.
  - 2232: the marker is about 6 cycles late against a correctly detected jump, giving one FN and one FP.
  - 1937 and 2010: Laptop markers have no P change.

## 4. The 349-recording clean subset

- **Selection.** Recordings are chosen purely by the absence of Phase 1 `quality_flags` marker flags. No detector output is involved.
  - Flag distribution: 349 none; 181 status_event_count_mismatch; 31 out_of_range + mismatch; 13 out_of_range; 1 empty_off.
- **Result.** Reproduced exactly: TP 1292, FP 200, FN 240 → P 0.866, R 0.843, **F1 0.855**. Verified rows only: P 0.954, R 0.644.
- **Justified?** Yes. The subset is a principled, label-quality-based selection.
  - Remaining unflagged FN by appliance: Laptop 102, CFL 84, Iron solder 30, Hair Iron 10.
  - 139 of the 240 FN have no ≥ 5 W level change within 1 s of the marker.

## 5. Overall F1 0.638 and the gap

- **All recordings (1878–2452).** Reproduced exactly: TP 1662, FP 969, FN 921 → P 0.632, R 0.643, **F1 0.638**. Verified only: P 0.745, R 0.498.
- **The engineer's explanation holds.**
  - Flagged recordings have 681 FN. About 648 of them show no marked-direction level change at the marker (engineer: 642).
  - 280 of those 681 FN have a same-direction detection within 1 s, at scattered offsets, i.e. not a constant shift. This indicates unreliable markers, not detector failure.
  - 688 of the 769 flagged FPs sit on a real ≥ 5 W level change.
- **Reading the overall figure.** Flagged-recording scores should not be read as detector accuracy. 1877 is evaluated separately (`gt_1877`).

## 6. The new significance rule

- **False positives.** It adds none: 0 extra rows in the ablation and 0 Verified extras in any grid.
- **Missed genuine events.**
  - ABS (10–60 W absolute steps, white noise, 50–3000 W bases): 191/192 found.
  - MILDW (steps during mild wander): 192/192 found.
- **Finding A.** The rule is not inactive in white noise. The dead conditional makes the 1.33 margin unconditional, which costs synthetic sensitivity at 9–12σ. It has no effect at real noise levels.

## 7. Integrity, snapshot, regression

- **Master SHA-256.** `4e2c4e1f8e5c2d553644318c29a8f177e00d79e4b5390e1b2c876c706494d7bd`, the same at audit start and end.
- **Phase 1 files.** None newer than 2026-12-23 04:10 (`src/nilm_data`, `scripts`, `datasets`, `pyproject.toml`, `.claude/DATASET_SPECIFICATION.md`, top-level `tests` and `reports`).
- **Manifests.**
  - round5 106/106, audit4 47/47, round4 76/76, round3 49/49, audit3 45/45.
  - Phase 1 `MANIFEST.sha256` 127/128. The only failure is the documented `./README.md`.
- **Snapshot.** src, eval and tests are identical to live.
- **pytest.** `tests/phase2`: 1012 passed. Full suite: 1077 passed, 9 deselected.
- **Real recordings 1877/1878/2000/2200/2452** (regression only, not proof of accuracy):
  - The loader is bit-exact with the Phase 1 reader; fs = 30000; recordings 1876 and 2453 are rejected.
  - Regenerated workbooks equal the `reports/phase2` xlsx files.
  - Each has 2 sheets ('Input Summary', 'Appliance Events') and the 7 required columns. All IDs are Unassigned; ON/OFF matches the sign; there are no Rejected rows; the counts are consistent.
  - Against Round 4: 23/23 rows are present, the 18 Verified rows are unchanged, the maximum |ΔP| shift is 2.28 W, and one timestamp moved by 1 cycle (2000 OFF, 11.7238 → 11.7405 s, still Uncertain).
  - Cycle lengths are 498–501 samples, consistent with mains near 60 Hz; the nominal 60 Hz value is not assumed.

## Documented limitations for sign-off

1. Soft starts on a wandering base load are often missed: 83 % at 0.1 % wander, 49 % at 0.4 %. They are missed, not mislabelled.
2. ON/OFF pairs fewer than 5 cycles apart merge. At 3–4 cycles they give one explicit cancelling-pair row; at 2 cycles they give older-style wording.
3. Switches inside steep inrush decays, or bursts within about 75 ms, can be lost or merged. Such rows are Uncertain.
4. The significance margin of 1.33 is always applied (finding A). The effective synthetic white-noise threshold is about 10.6σ instead of 8σ; this is immaterial on real data.
5. Detection floor: 5 W ΔP, and higher on steep ramps.
6. Cancel rows have an arbitrary direction in GT matching; the effect on F1 is negligible.
7. Markers in Phase-1-flagged recordings are unreliable. The clean-subset F1 (0.855) is the meaningful detector figure; the overall F1 (0.638) is a lower bound limited by label quality.
8. Verified recall is moderate (0.644 clean). Verified precision is high (0.954 clean).
9. Anonymous grouping (App IDs) was out of scope for this audit. All rows on the 5 regression recordings are Unassigned, and no appliance names are invented.

## Reliability statement

Phase 2 meets the CLAUDE.md completion criteria:
- The master dataset and Phase 1 files are unchanged.
- Only aggregate recordings are used.
- `disaggregate(voltage, current, sampling_rate, output_path)` works on the Phase 1 loader arrays.
- CUSUM candidate detection and steady-state verification work.
- Uncertain events are kept Unassigned.
- The two-sheet Excel report is correct.
- There is no ground-truth leakage.
- Tests pass.

Detection is reliable enough for formal sign-off and for use as the event source for Phase 3, subject to the limitations above:
- Verified rows were correct in every audited scenario.
- Clean-label F1 is 0.855, inside the owner's 85–90 % practical target.

Phase 3 should prefer Verified rows as signature inputs. The decision to sign off is the owner's.

## Essential evidence (scratchpad `audit_r5/`)

- `gt_full/*.csv`, `gt_full_stdout.txt`: GT rerun, byte-identical to the engineer's.
- `gt_check.py`, `gt_check_summary.json`, `gt_check_rerun.csv`, `gt_check_levels.csv`: independent marker read, matching and FN/FP level analysis.
- `spot_check.py`, `spot_check_out.txt`.
- `r4rerun/`: Round 4 grids, cancel_pair, cluster_loss, jump_vanish and real_wander reruns; `regress/` holds the Round 3 / Audit 3 batteries.
- `r5grid.py`, `r5sum.py`, `r5_*.csv`, `r5grid_summary.txt`: fresh grid.
- `sig_rule_ablation.py`, `sig_rule_ablation_out.txt`: finding A.
- `real_r5.py`, `real_r5_out.txt`, `real_events_r5.csv`: real recordings, Excel and leakage checks.
- `pytest_r5.txt`.
