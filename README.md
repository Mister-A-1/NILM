# Smart Appliance Detection Using Electrical Signatures (NILM)

A Final Year Project on whole-home **Non-Intrusive Load Monitoring**. The system detects appliance switching events in *aggregate* voltage and current measurements, without a sensor on each appliance. It then groups recurring electrical signatures into anonymous appliances (`App1`, `App2`, …) and has a first version of a method that names the category of each group.

The data come from the public **PLAID** dataset (2452 recordings sampled at 30 kHz; 1876 submetered and 576 aggregate).

## Status

| Phase | Scope | Status |
|---|---|---|
| 1 | Standardised HDF5 master dataset built from PLAID | Signed off 2026-12-23 after three independent audits |
| 2 | Aggregate input processing, CUSUM event detection, event verification, event reporting (Excel), plus a separate ground-truth evaluation | Signed off 2026-12-29. Final independent audit: **PASS WITH DOCUMENTED LIMITATIONS** |
| 2.1 | Anonymous appliance grouping (App1, App2, …) of the Phase 2 events, with per-group ON/OFF association | Implemented 2026-12-29. Independent audit: **PASS WITH ISSUES** (one minor documentation issue, resolved) |
| 3 (milestone "Phase 4") | Appliance category identification: signatures, training data, KNN and Random Forest, group decisions with `Unknown` and `Uncertain` | Complete through **Checkpoint 4b**, 2026-12-30. Independent audits: **PASS WITH ISSUES** |

**This is not a complete NILM system.** Checkpoint 5 (pipeline integration), per-appliance power reconstruction and energy estimation have not started.

Phase 2 does **not** group appliances. Every reported event has Appliance ID `Unassigned`, and the report shows the group count as "Not computed".

**Phase 2 ground-truth results** (aggregate recordings 1878–2452; one-to-one matching; direction must match; tolerance ±3 mains cycles):

| Subset | Events counted | Precision | Recall | F1 |
|---|---|---|---|---|
| All 575 recordings | Verified + Uncertain | 0.632 | 0.643 | 0.638 |
| 349 recordings without Phase 1 marker flags | Verified + Uncertain | 0.866 | 0.843 | 0.855 |
| 349 recordings without Phase 1 marker flags | Verified only | 0.954 | 0.644 | 0.769 |

The accepted limitations are listed in `.claude/CLAUDE.md` (section 3, "Phase 2 sign-off record"). They are:
- soft starts on a drifting base load are often missed;
- switches fewer than 5 cycles apart merge into one Uncertain row;
- switches inside steep inrush decays can be lost;
- changes below about 5 W are not detected;
- Verified recall is moderate;
- Finding A: an always-on wander margin, with no effect on the real recordings.

## Milestone "Phase 4": appliance identification through Checkpoint 4b

The branch `phase-4-appliance-identification` is a snapshot of the whole project at this point. The code, reports and `.claude/CLAUDE.md` call this work **Phase 3, Checkpoints 0–4b**; the milestone name does not change them.

**Completed**
- **Signature extraction:** voltage-aligned current signatures from submetered recordings and, by subtraction, from aggregate ON/OFF events.
- **Training data:** two signatures (early and late) per submetered recording, with 319 *inferred* appliance units. PLAID provides no unit IDs.
- **Classification:** KNN and Random Forest against a ΔP/ΔQ baseline, with whole houses held out. Random Forest reaches a macro-F1 of 0.779 on unseen houses (KNN 0.741, baseline 0.559). Its lead over KNN is not established.
- **Group-level identification:** one decision per Phase 2.1 group, with ON and OFF evidence weighted equally. The result is a category, `Unknown` (no or insufficient evidence) or `Uncertain` (ON and OFF disagree).
- **Threshold calibration:** separate thresholds for each classifier and for one or two directions, from submetered recordings only, aiming to reject at most 10 % of known appliances.
- **Independent audits:** the audits of Checkpoints 3, 4 and 4b all gave PASS WITH ISSUES, with no leakage found. The last minor corrections of Checkpoint 4b were not audited again.

**Known limitations**
- **Unseen categories are weakly rejected.** With both directions available, 62–78 % of test groups from a category the model never saw are still accepted as a known one; with one direction, 66–100 %. An accepted category means "most similar known category", not a confirmed identity.
- **The group rule has not been evaluated on real Phase 2.1 groups.** Its thresholds and results come from submetered stand-ins, which are probably easier. The 10 % target is not guaranteed for real groups.
- **The KNN of Model B can barely reject anything**, because it uses a single neighbour.
- Some known categories are often confused, mainly Heater with Hairdryer and Fan with Air Conditioner.
- Scores are shares of model votes, not probabilities of being correct.

**Not started:** Checkpoint 5 pipeline integration, the final evaluation on the 535 non-pilot aggregate recordings, per-appliance power reconstruction, and energy estimation.

Details: [data quality](reports/phase3/data_quality_report.md), [classifiers](reports/phase3/checkpoint3/model_report.md), [Unknown handling](reports/phase3/checkpoint4/unknown_report.md), [group decision and thresholds](reports/phase3/checkpoint4b/group_calibration_report.md).

## Architecture

```
src/
  nilm_data/     Phase 1: PLAID extraction, HDF5 schema/writer, read-only loader (NILMDataset), validation
  phase2/        Phase 2 detector: disaggregate(voltage, current, sampling_rate, output_path)
  phase2_eval/   Phase 2 ground-truth evaluation (separate; the detector never imports it)
  phase2_1/      Phase 2.1 grouping: group_events(events), Excel workbook, command line
  phase2_1_eval/ Phase 2.1 ground-truth evaluation (separate; the grouping never imports it)
  phase3/        Phase 3 identification: signatures, training table, classifiers, Unknown rule, group decision, frozen settings
  phase3_eval/   Phase 3 evaluation (separate; phase3 never imports it)
scripts/         Phase 1 build tools: build_master.py, validate_sample.py
tests/           Phase 1 tests; tests/phase2/, tests/phase2_1/ and tests/phase3/ hold the tests of those phases
reports/         Phase 1 reports; reports/phase2/ holds the signed-off regression workbooks and the audit evidence;
                 reports/phase2_1/ holds the grouping workbooks (test_NNNN.xlsx); reports/phase3/ holds the training table and the checkpoint reports
.claude/         Project rules (CLAUDE.md), dataset specification, agent definitions
```

The **Phase 2 pipeline** (`src/phase2`) runs these stages:
1. input validation;
2. cycle windowing on the measured voltage zero-crossings (the mains frequency is measured, not assumed);
3. per-cycle Vrms, Irms, P, S and fundamental Q, with cycle-length-corrected power;
4. adaptive two-sided CUSUM;
5. steady-state verification with a trend-corrected jump statistic;
6. ΔP, ΔQ and ΔIrms for each event;
7. a two-sheet Excel report (`Input Summary`, `Appliance Events`).

Each event is **Verified** or **Uncertain**. Rejected candidates are counted in the summary but not listed. `disaggregate()` uses only the arrays it is given, and never reads ground truth.

`PROJECT_STRUCTURE_AND_GITHUB_GUIDE.pdf` documents every file and folder.

## Installation

Use Python 3.9; the project was developed and audited on 3.9.6.

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
```

`requirements.txt` holds the direct dependencies: numpy, h5py, pandas, openpyxl, scikit-learn and pytest. Each is pinned with `~=` to the version series the audits ran on. The frozen Phase 3 models refuse to load with a scikit-learn version other than 1.6.1. `pyproject.toml` declares the same runtime dependencies, with pytest under the `dev` extra.

## Dataset (provided locally, never committed)

`datasets/` is ignored by Git and must never be pushed. To provide the data locally:

1. Download PLAID from figshare (article 10084619 v2, DOI [10.6084/m9.figshare.10084619.v2](https://doi.org/10.6084/m9.figshare.10084619.v2)) and arrange it as:
   ```
   datasets/raw/plaid/submetered_new/1.csv … 1876.csv
   datasets/raw/plaid/aggregated/0.csv … 575.csv
   datasets/raw/plaid/plaid_new_.hdf5
   datasets/reference/plaid_figshare_10084619_v2/metadata_submetered.json
   datasets/reference/plaid_figshare_10084619_v2/metadata_aggregated.json
   ```
2. Build the master file. This is only needed if `datasets/processed/nilm_master.h5` is missing:
   ```bash
   python scripts/build_master.py --workers 6
   ```
3. Verify it. The signed-off master file has this SHA-256:
   `4e2c4e1f8e5c2d553644318c29a8f177e00d79e4b5390e1b2c876c706494d7bd`

Master recordings 0001–1876 are submetered and 1877–2452 are aggregate (PLAID `aggregated/0–575`). Phase 2 uses only the aggregate recordings.

**Licence and citation.** The PLAID figshare record does not specify a dataset licence, so do not redistribute the dataset; cite it instead:
> Medico R. et al., "A voltage and current measurement dataset for plug load appliance identification in households", *Scientific Data* 7, 49 (2020), doi:10.1038/s41597-020-0389-7. Data: doi:10.6084/m9.figshare.10084619.v2.

## Running the Phase 2 pipeline

Run these from the project root. On Windows use Git Bash, or set `PYTHONPATH=src` in your shell.

```bash
PYTHONPATH=src python -m phase2.run 1877
# writes reports/phase2/recording_1877.xlsx (aggregate recordings 1877–2452 only)
```

From Python, using the audited loader, which accepts aggregate recordings only:

```python
from phase2.dataset_loader import load_aggregate_recording
from phase2.disaggregation import disaggregate

voltage, current, fs = load_aggregate_recording(1877)
disaggregate(voltage, current, fs, "recording_1877.xlsx")
```

## Running the Phase 2.1 grouping

```bash
PYTHONPATH=src python -m phase2_1.run 1877 1878
# runs the Phase 2 detector, groups its events and writes one new reports/phase2_1/test_NNNN.xlsx per recording
```

Each workbook lists the anonymous groups with their ON/OFF events, then the `Unassigned` events with the reason. IDs apply within one recording only. Existing workbooks are never overwritten. Every group found in the PLAID recordings is a single ON/OFF pair, so repeated switching is verified on synthetic events only.

To evaluate against the ground-truth markers (535 recordings; the 41 pilot recordings are excluded):

```bash
PYTHONPATH=src python -m phase2_1_eval.evaluate --jobs 6
```

## Reproducing the Phase 3 results

There is no command yet that identifies the appliances of an aggregate recording; that is Checkpoint 5. The evaluations read the committed `reports/phase3/training_table.csv`, so they need no dataset. Each writes to a new folder and never overwrites results.

```bash
PYTHONPATH=src python -m phase3_eval.cross_validate --output-dir out_cp3 --jobs 6
PYTHONPATH=src python -m phase3_eval.evaluate_unknown --output-dir out_cp4 --jobs 6
PYTHONPATH=src python -m phase3_eval.evaluate_group_rule --output-dir out_cp4b --jobs 6
```

The models themselves are not stored: they are refitted from the training table and the frozen settings in `src/phase3/`.

## Phase 2 evaluation workflow

`src/phase2_eval` is the only Phase 2 code that reads ground truth. For each aggregate recording it:
1. runs `disaggregate()`, writing the workbook to a temporary directory;
2. reads that recording's appliance ON/OFF markers through the Phase 1 reader;
3. flags invalid markers (for example, indices beyond the recording) and excludes them from scoring, without repairing them;
4. matches detections to markers one-to-one, requiring the same direction, within ±N mains cycles at the measured frequency;
5. writes CSV files with TP/FP/FN, precision, recall and F1 (Verified-only and Verified + Uncertain) and timing errors.

```bash
PYTHONPATH=src python -m phase2_eval.evaluate --first 1878 --last 2452 --out eval_out --jobs 4
```

## Tests

```bash
python -m pytest                          # full default suite (pytest config adds src to the path)
python -m pytest tests/phase2             # Phase 2 tests only
python -m pytest -m full -s               # slow full-dataset validation (deselected by default)
```

At sign-off the full default suite gave 1077 passed and 9 deselected, and the Phase 2 tests gave 1012 passed. At Checkpoint 4b the full default suite gives 1591 passed and 9 deselected.

**Tests that need the local dataset:**

| Tests | Needs | Without the data |
|---|---|---|
| `tests/test_extractor.py`, `tests/test_fixes.py`, `tests/test_writer_loader.py` | raw PLAID files and the official metadata | **error or fail**: they have no skip marker |
| `tests/test_full_dataset.py` (marker `full`) | raw files and the master file | deselected by default; skipped if the master file is missing |
| `tests/phase2/test_p2_loader_report.py`, `tests/phase2/test_p2_eval.py` (the dataset parts) | the master file | skipped |
| `tests/phase2_1` and `tests/phase3` (the dataset parts) | the master file | skipped |
| `tests/test_build_safety.py` and all other `tests/phase2` tests | nothing (synthetic signals, temporary files) | run normally |

## Audit evidence and development workflow

`reports/phase2/audit_evidence/` preserves the evidence of all five Phase 2 implementation rounds and audits:
- scripts and outputs;
- code snapshots as audited;
- the final audit report: `round5/audit/final_phase2_audit_report.md`;
- the ground-truth evaluation CSVs;
- SHA-256 manifests (`MANIFEST*.sha256`).

The evidence README in that folder indexes it. A few points:
- Some duplicates are intentional, such as the auditor's byte-identical rerun of the evaluation.
- `MANIFEST.sha256` reports `README.md` as changed, because sections were appended to that README later. This is documented there.
- **Local paths.** Some historical evidence files contain absolute paths from the original development machine, such as `C:/Users/…/AppData/Local/Temp/…`. They are kept unmodified for provenance, because editing them would invalidate the SHA-256 manifests. The repository contents were checked: no credentials, keys or secrets are present.

Development used two AI agents, defined in `.claude/agents/`:
- `data-engineer.md`: the implementation agent;
- `data-auditor.md`: a read-only independent audit agent.

They are kept as documentation of the implement-then-independently-audit workflow behind the sign-offs. `.claude/CLAUDE.md` holds the binding project rules: Phase 1 protection, ground-truth separation, the Phase 2 sign-off record, the Phase 2.1 grouping rules and the Phase 3 rules.
