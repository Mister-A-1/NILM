# CLAUDE.md — NILM FYP Project

## Project

**Title:** Smart Appliance Detection Using Electrical Signatures

**Objective:** Develop a whole-home Non-Intrusive Load Monitoring (NILM) system that uses aggregate electrical measurements to detect appliance switching events and separate recurring electrical signatures without placing sensors on individual appliances.

The system should initially produce anonymous appliance groups such as `App1`, `App2`, and `App3`, along with their switching events.

---

## 1. Critical project rules

These rules apply to every agent and every implementation task.

1. Phase 1 is completed and independently audited.
2. Never modify, delete, rename, move, or rebuild Phase 1 files.
3. Never modify the master dataset.
4. Use only the existing master dataset for this project.
5. Never download or introduce additional datasets unless explicitly authorized.
6. Never invent dataset values, labels, measurements, or experimental results.
7. Keep the implementation simple, reproducible, and focused on the FYP objectives.
8. Do not create unnecessary interfaces, dashboards, reports, or features.
9. Do not run large experiments before testing the pipeline on a small sample.
10. Do not use ground-truth information as an input to the detection or grouping algorithms.

If a task requires changing a protected Phase 1 file, stop and ask for authorization.

## 2. Phase 1 — Completed and protected

Phase 1 dataset preparation was completed and signed off on 2026-12-23 after three independent audits.

**Master dataset:**

`datasets/processed/nilm_master.h5`

**Dataset contents:**

- Total recordings: 2,452.
- Recordings 0001–1876: submetered recordings.
- Recordings 1877–2452: aggregate recordings.

**Dataset properties:**

- Sampling rate: 30 kHz.
- CSV-derived waveform data.
- Column 1: current (A).
- Column 2: voltage (V).
- Nominal mains frequency: 60 Hz, documented but not measured.
- Nominally 500 samples per electrical cycle at 60 Hz.

**HDF5 structure:**

- `metadata/`
- `recordings/recording_0001` through `recordings/recording_2452`
- Each recording contains voltage/current arrays, metadata, and available appliance marker information.

Invalid ON/OFF markers were retained and flagged. Do not silently remove or repair them.

### Phase 1 protection

The following are read-only:

- `datasets/processed/nilm_master.h5`
- All Phase 1 extraction and preprocessing code.
- All Phase 1 tests and audit evidence.
- All original Phase 1 metadata and source files.

Do not rebuild the master dataset as part of Phase 2.

## 3. Phase 2 — CUSUM event detection (completed and signed off)

Phase 2 was signed off on 2026-12-29 after five implementation rounds and five independent audits. The final audit verdict was **PASS WITH DOCUMENTED LIMITATIONS**. See "Phase 2 sign-off record" below.

### Scope

Phase 2 covers:

- Aggregate input processing.
- Electrical event detection.
- Event verification.
- Event reporting.

Anonymous appliance grouping is **not** part of Phase 2. It is Phase 2.1 (section 4). In Phase 2 reports, every event's Appliance ID is `Unassigned`.

### Objective

Develop a function that accepts aggregate voltage and current waveforms and returns a concise Excel report containing the detected and verified switching events.

### Initial experiment scope

Use only aggregate recordings:

`1877–2452`

Do not use submetered recordings as detector inputs.

### Input interface

The intended function is:

`disaggregate(voltage, current, sampling_rate, output_path)`

Inputs:

- Voltage waveform in volts.
- Current waveform in amperes.
- Sampling rate in Hz.
- Excel output path.

The function must work with arrays supplied by the existing dataset loader. It should not require appliance names or ground-truth labels.

### Processing stages

1. Input validation.
2. Signal preprocessing.
3. Cycle-level electrical feature extraction.
4. Adaptive CUSUM candidate detection.
5. Steady-state event verification.
6. Differential signature extraction.
7. ON/OFF event recording.
8. Excel report generation.

Anonymous appliance grouping, previously stage 7, is now Phase 2.1.

### Electrical features

Use suitable measurements, including:

- Active power (P).
- RMS current.
- RMS voltage.
- Reactive power (Q), if implemented with a validated method.

Calculate differential signatures such as:

- ΔP.
- ΔQ.
- ΔIrms.

Document any assumptions and sign conventions.

Do not assume that the nominal 60 Hz frequency is the actual measured frequency. Validate cycle windowing where possible.

### Phase 2 sign-off record

**Final audit:** 2026-12-29, PASS WITH DOCUMENTED LIMITATIONS, with no major or critical findings.

**Audit history:**

| Audit | Verdict |
|---|---|
| Audit 1 | PASS WITH ISSUES |
| Audit 2 (round 1) | FAIL |
| Audit 3 (round 2) | FAIL |
| Round 3 audit | FAIL |
| Round 4 audit | FAIL |
| Final audit (round 5) | PASS WITH DOCUMENTED LIMITATIONS |

All evidence is preserved in `reports/phase2/audit_evidence/`, with per-round SHA-256 manifests.

**Code:**

- Detector: `src/phase2/`.
- Ground-truth evaluation: `src/phase2_eval/`. This is kept separate from the detector, and the detector never imports it.
- Tests: `tests/phase2/` (1012 tests; the full suite gives 1077 passed, 9 deselected).
- The audited source snapshot is `reports/phase2/audit_evidence/round5/code_snapshot_round5_as_tested/`.

**Ground-truth evaluation** (recordings 1878–2452; one-to-one matching; direction must match; ±3 mains cycles):

| Subset | Events counted | Precision | Recall | F1 |
|---|---|---|---|---|
| All 575 recordings | Verified + Uncertain | 0.632 | 0.643 | 0.638 |
| 349 recordings with no Phase 1 marker flags | Verified + Uncertain | 0.866 | 0.843 | 0.855 |
| 349 recordings with no Phase 1 marker flags | Verified only | 0.954 | 0.644 | 0.769 |

- 131 invalid markers were flagged and excluded, not repaired.
- The lower overall score is a label-quality effect in recordings that Phase 1 flagged.

**Accepted limitations:**

1. **Soft starts on a drifting base load are often missed.** Found 100 % of the time in white noise, 83 % at 0.1 % drift and 49 % at 0.4 % drift. They are missed, never given the wrong direction.
2. **Close switches merge.** Switches fewer than 5 cycles apart merge into one flagged Uncertain row. Cancelling ON/OFF pairs give one "possible cancelling ON/OFF pair" row with the net ΔP; this row is not an appliance signature.
3. **Inrush decays can hide switches.** A switch inside a steep inrush decay can be lost (7 of 476 in synthetic tests).
4. **The detection floor is about 5 W** (8σ).
5. **Verified recall is moderate.** It is 0.644 on the clean subset, so many genuine events are reported as Uncertain.
6. **Markers in Phase 1-flagged recordings are unreliable** for evaluation.
7. **Timestamps sit about half a cycle early** (median −8 ms), because each event is stamped at the start of its transition cycle.
8. **Finding A (minor, accepted, not fixed).** At `src/phase2/events.py:624`, both branches of the wander-margin condition are identical, so the margin is always applied.
   - Effect on synthetic white noise: the threshold for detecting a jump rises from about 8σ to about 10.6σ, so some steps near the floor are missed.
   - Effect on the real recordings: none, because their noise keeps this threshold well below the 5 W minimum step.

## 4. Phase 2.1 — Anonymous appliance grouping (implemented and independently audited)

Phase 2 detects switching events. Phase 2.1 consumes those events and links the ones that probably belong to the same appliance. It does not detect events or identify appliance types.

- **Code:** `src/phase2_1/` (`grouping.py`, `report.py`, `run.py`). Tests: `tests/phase2_1/`. Ground-truth evaluation: `src/phase2_1_eval/`, never imported by `phase2_1`.
- **Input:** the unrounded `events` table returned by `disaggregate()`. Phase 2 code is not modified.
- **Output:** one single-sheet workbook per run, `reports/phase2_1/test_NNNN.xlsx`. The number is one above the highest existing one; gaps are not reused and files are never overwritten.
- **Run:** `PYTHONPATH=src python -m phase2_1.run 1877`

### Grouping rules

1. IDs are anonymous (`App1`, `App2`, …), ordered by first appearance, and valid within one recording only. Never guess appliance names.
2. Verified events are eligible. Uncertain events are eligible only if every status reason is in `USABLE_REASONS`; cancelling, merged, split, closely spaced or unknown reasons are not.
3. ON and OFF are compared by magnitude: ΔP within 20 % (at least 3 W), ΔQ within 10 % of apparent power (at least 3 var), and ΔIrms must not contradict. All thresholds are in `GroupingConfig`.
4. If another candidate is nearly as good, the match is refused, unless every lookalike load was off at some moment in between (a separate switching cycle).
5. A group needs an ON/OFF pair and must alternate ON → OFF → ON → OFF. A leftover event joins only as a group's first OFF or last ON, and only if no other ungrouped lookalike competes.
6. Confidence is High or Medium. A pair containing an Uncertain event is at most Medium.
7. Everything else stays `Unassigned` with a reason. Never pair by elimination or widen tolerances to raise coverage.
8. Appliance labels, markers and counts must never be used for grouping (section 5).

The 41 pilot recordings listed in `phase2_1_eval/evaluate.py` were used to choose the tolerances and must stay out of any final evaluation.

Every group found in the real recordings is a single ON/OFF pair, so repeated switching and leftover joining are verified on synthetic events only.

### Audit and evaluation record (2026-12-29)

The first audit failed on guessed overlapping lookalikes. After the fix, the re-audit gave **PASS WITH ISSUES**; its one minor issue (documentation of the second limitation below) is resolved.

| Evaluation (pilot excluded) | Coverage | Correct / wrong / unverifiable pairs | Recall, detected pairs | Recall, end-to-end |
|---|---|---|---|---|
| All 535 recordings | 0.531 | 457 / 1 / 192 | 0.637 | 0.413 |
| 324 without marker flags | 0.543 | 356 / 1 / 19 | 0.638 | 0.504 |

Limitations:

1. Appliances whose ON and OFF signatures differ stay `Unassigned`; none of the 108 air-conditioner pairs was grouped.
2. If the detector missed or merged a similar switch, even a High confidence pair can be wrong.
3. Indistinguishable appliances used one after the other share an ID.

## 5. Ground-truth rules

The master dataset may contain appliance labels and switching markers.

These are reserved for separate evaluation.

They must never be used:

- As detector inputs.
- As grouping inputs.
- To determine the predicted appliance ID.
- To influence event timestamps or switching direction.

Keep evaluation separate from the actual disaggregation pipeline.

Submetered labels may be used as Phase 3 training targets (section 10). The rules above still apply to all aggregate labels and markers.

## 6. Excel report requirements (Phase 2)

The Phase 2.1 workbook is described in section 4.

Each run must generate an `.xlsx` report.

Keep it short and practical.

### Sheet 1: Input Summary

Include:

- Recording ID.
- Sample count.
- Sampling rate.
- Duration.
- Basic voltage/current measurements.
- Detected event count.
- Anonymous appliance group count. Phase 2 reports show "Not computed (grouping not implemented yet)"; groups are assigned in Phase 2.1.

### Sheet 2: Appliance Events

Include:

- Appliance ID.
- Event timestamp (seconds).
- ON/OFF switching event.
- ΔP (W).
- ΔQ (var), if reliable.
- ΔIrms (A).
- Confidence or validation status.

One row represents one event.

Do not include raw waveform arrays, lengthy explanations, or unnecessary charts.

## 7. Agent responsibilities

### Implementation Agent

- Implements Phase 2.1 in `src/phase2_1/` and `tests/phase2_1/`.
- Writes code and tests, and generates the Excel workbooks.
- Does not modify Phase 1 or Phase 2.

### Audit Agent

- Independently reviews the implementation, read-only.
- Verifies dataset integrity and Phase 1 and Phase 2 protection.
- Checks for ground-truth leakage.
- Tests grouping and Excel output.
- Reports findings in chat, not in a report file.

Agents must not edit the same files simultaneously.

## 8. Development standards

- Prefer simple Python implementations.
- Use existing project dependencies where possible.
- Avoid unnecessary libraries.
- Keep modules small and focused.
- Add tests for important functions.
- Do not silently change existing project conventions.
- Document important assumptions.
- Do not hide errors or silently discard invalid data.
- Keep experiments reproducible.
- Work token-efficiently: read only the relevant files and sections, and run targeted tests before the full suite.
- Create only files needed for implementation, tests or required outputs. Report findings in chat, not in new documents.

## 9. Completion criteria

### Phase 2 (met and signed off on 2026-12-29)

- The master dataset is unchanged.
- Phase 1 files are unchanged.
- Only aggregate recordings are used for detector experiments.
- The function accepts voltage/current arrays and sampling rate.
- CUSUM detects candidate switching events.
- Candidates are verified, and each event is reported as Verified or Uncertain. Rejected candidates are counted but not listed.
- ON/OFF direction and ΔP, ΔQ and ΔIrms are reported for each event. All events are `Unassigned`.
- Ambiguous events are marked Uncertain, never Verified.
- Excel reports are generated correctly.
- Ground-truth labels do not leak into detection.
- Detection is evaluated against ground truth, with the evaluation kept separate from the detector.
- Tests pass.
- The independent Audit Agent provides its findings.

### Phase 2.1 (met on 2026-12-29)

- Recurring signatures are grouped anonymously, and ON/OFF events are listed for each group.
- Uncertain matches remain `Unassigned`, and detector measurements are unchanged.
- Ground-truth labels do not leak into grouping.
- Grouping is evaluated on non-pilot recordings, separately from prediction.
- Tests pass, and the independent Audit Agent provides its findings.

## 10. Phase 3 — Appliance category identification (Checkpoints 0-4b complete; Checkpoint 5 not started)

Phase 3 assigns an appliance category (Fan, Fridge, …) to the anonymous groups of Phase 2.1, using electrical signatures learned from the submetered recordings. The approved proposal and its decisions are dated 2026-12-29.

**Work proceeds one checkpoint at a time. Stop after each checkpoint, report, and wait for the user's approval.**

### Boundaries

1. Phase 1, Phase 2 and Phase 2.1 code, tests and reports are read-only, and so are the master dataset and `.claude/DATASET_SPECIFICATION.md`. Phase 3 may import earlier code but never change it.
2. Planned locations: `src/phase3/`, `src/phase3_eval/`, `tests/phase3/`, `models/phase3/` (git-ignored) and `reports/phase3/`. Never overwrite an existing report.
3. Submetered `appliance.type` labels (recordings 0001–1876) are the training targets. They are never input features.
4. Aggregate labels, markers and appliance counts are read only in `src/phase3_eval/`, which `phase3` never imports. They are never used as model inputs, for training or to form a prediction.

### Models

- Compare KNN and Random Forest with a ΔP/ΔQ-only baseline. Random Forest is the primary candidate, but the final choice follows the measured results.
- **Model A (unseen appliances, headline result):** trained on the home campaigns (2013 and 2014), 11 categories.
- **Model B (known appliances):** also trained on the eligible lab recordings (2017), including lab-only categories. The aggregate recordings use the same physical lab units, so its aggregate results show recognition of known units, never generalization.
- Blender (2 recordings) is not a training category.
- Return `Unknown` with a reason when the signature is unusable or the model is not confident. Never fill in missing features.

### Physical appliance units

PLAID provides no physical instance IDs. Any unit ID is **inferred** from campaign, house, type, brand, model, ratings and year, and must always be described as inferred. Before use:

- Document the exact grouping rules, and list ambiguous or incomplete metadata.
- Check for possible incorrect merges and splits, and explain their effect on the data split.

Split by house, where a house is campaign + location (`house1` in 2013 and in 2014 are treated as different homes). A house must never be in both the training and the test part of a split.

### Waveform subtraction

The signature of an aggregate event is the voltage-aligned current after minus before the event for ON, and before minus after for OFF. Before any model is trained, validate with synthetic tests and the pilot recordings:

- Voltage-cycle alignment and before/after window selection.
- ON and OFF subtraction.
- The effect of overlapping events and of voltage variation.
- Similarity of the recovered current waveform to the submetered signature.

Do not use ΔIrms as the appliance's own current: RMS currents do not add.

### Features and calibration

- Scale-free features are the primary representation.
- Test the fundamental-current magnitude separately, with and without it, and check that any gain does not depend on campaign-specific calibration.
- Measured power is well below rated power in the 2014 and 2017 recordings, for an unknown reason. Never invent a calibration correction or adjust recorded values.

### Evaluation

1. **Tier 1:** submetered home recordings, nested cross-validation grouped by house.
2. **Tier 2:** aggregate events at the true marker times, which excludes detection and grouping errors.
3. **Tier 3:** the actual Phase 2.1 groups (end to end).

- Fit scaling, feature selection, hyperparameters and the `Unknown` threshold on training folds only.
- Use the 41 pilot recordings for development checks. Score the other 535 aggregate recordings once, after all settings are frozen.
- Main metric: macro-F1. Also report accuracy, per-class precision, recall and F1, the confusion matrix and the `Unknown` rate.
- Verified events that Phase 2.1 left `Unassigned` may be classified as a separate experiment. Label them single-event predictions, not appliance groups, and never include them in group-level results.

### Checkpoints

| Checkpoint | Content |
|---|---|
| 0 | Environment, dependency and these rules |
| 1 | Signature extraction and waveform-subtraction validation |
| 2 | Training table and inferred units |
| 3 | Baseline, KNN and Random Forest (Tier 1) |
| 4 | `Unknown` handling; settings frozen |
| 4b | One decision per Phase 2.1 group; group thresholds from submetered data only |
| 5 | Identification pipeline and Excel output |
| 6 | Final evaluation (Tiers 2 and 3) |
| 7 | Independent audit |

**Always prioritize correctness, traceability, and a working minimal implementation over adding more features.**
