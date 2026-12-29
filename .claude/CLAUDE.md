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

Anonymous appliance grouping is **not** part of Phase 2. It has moved to Phase 3 (section 4). In Phase 2 reports, every event's Appliance ID is `Unassigned`.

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

Anonymous appliance grouping, previously stage 7, is now a Phase 3 stage.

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

## 4. Phase 3 — Anonymous appliance grouping (not started)

Phase 3 covers associating recurring electrical signatures into anonymous appliance groups (`App1`, `App2`, …) and linking each group's ON/OFF events. It uses the Phase 2 event output as its input. Do not start Phase 3 implementation until it is explicitly authorized.

### Appliance grouping rules

CUSUM detects changes; it does not identify appliances by itself.

A separate grouping stage must associate recurring electrical signatures.

Use anonymous identifiers:

- `App1`
- `App2`
- `App3`

Do not guess appliance names.

Do not force every event into a group. Use `Unassigned` for uncertain or unmatched events.

Do not claim accurate separation when events overlap or signatures are indistinguishable.

## 5. Ground-truth rules

The master dataset may contain appliance labels and switching markers.

These are reserved for separate evaluation.

They must never be used:

- As detector inputs.
- As grouping inputs.
- To determine the predicted appliance ID.
- To influence event timestamps or switching direction.

Keep evaluation separate from the actual disaggregation pipeline.

## 6. Excel report requirements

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
- Anonymous appliance group count. Phase 2 reports show "Not computed (grouping not implemented yet)"; groups are assigned in Phase 3.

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

- Implements Phase 2.
- Writes code and tests.
- Generates Excel reports.
- Does not modify Phase 1.

### Audit Agent

- Independently reviews the implementation.
- Verifies dataset integrity and Phase 1 protection.
- Checks for ground-truth leakage.
- Tests detection, Excel output, and (in Phase 3) grouping.
- Produces an audit report.
- Does not modify implementation files or Phase 1.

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

### Phase 3 (not started)

- Recurring signatures can be grouped anonymously.
- ON/OFF events are reported for each group.
- Uncertain events remain unassigned.
- Ground-truth labels do not leak into grouping.
- Tests pass, and the independent Audit Agent provides its findings.

**Always prioritize correctness, traceability, and a working minimal implementation over adding more features.**
