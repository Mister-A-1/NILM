# Phase 3, Checkpoint 4b: group decision and group thresholds

Submetered recordings only (0001–1876). No aggregate recording, label or marker was read. The groups below are **stand-ins** made from submetered recordings, not Phase 2.1 groups. This is not a pipeline evaluation.

## Main result

- Each Phase 2.1 group now gets one decision: a category, `Unknown` or `Uncertain`. Its ID and events are kept.
- **Unknown handling is not solved.** Of the stand-ins from a withheld category, 62–78 % are still accepted as a known category when both directions are available, and 66–100 % with one direction. These are means over 11 categories; the ranges cover both models and classifiers, with tuned and with frozen parameters. Single categories range from about 0 to 100 %.
- **KNN of Model B has almost no rejection ability.** Its parameters (k = 1) give every single signature a score of 1, so a group with a single usable signature can never be rejected for a low score.

## Decision rule

Implemented in `src/phase3/group_identification.py`. KNN and Random Forest decide separately.

1. Classify every usable signature. Unusable ones are left out and listed with their reason; nothing is filled in.
2. Average the class scores of the ON signatures and of the OFF signatures. The group score is the mean of the two, or that of the only direction available.
3. Decide in this order:

| Condition | Result |
|---|---|
| No usable signature | `Unknown`, no evidence |
| Highest group score below the threshold | `Unknown`, insufficient evidence |
| ON and OFF have different top categories | `Uncertain`; both candidates and scores are kept |
| Otherwise | the category; marked if only one direction was available |

A score equal to the threshold passes. Equal scores of two categories are resolved alphabetically, as in Checkpoint 4. The group score is a share of model votes, **not** the probability that the category is correct. The Phase 2.1 confidence is reported separately.

## Threshold calibration

1. The training rows are split into four parts by house. Each part is scored by a model fitted on the other three, so no house, inferred unit or recording is on both sides.
2. The early signature of a recording stands in for ON (load just switched on) and the late one for OFF (load running before the switch-off). Two directions: one stand-in per recording that has both. One direction: each single signature.
3. The stand-ins are scored with the group rule itself. The threshold is the highest score that rejects at most 10 % of them as `Unknown`. Every inferred unit has the same weight, shared by its recordings and then by their signatures.
4. Categories from a single house are left out, because they are not known when that house is held out.

Random Forest uses the parameters frozen in Checkpoint 4. KNN parameters had not been stored; they come from the unchanged Checkpoint 3 tuning procedure on the same rows (A: k = 3, distance-weighted; B: k = 1). KNN uses the feature set of its model.

Frozen in `src/phase3/group_settings.json` (rounded here; 11 categories in every row):

| Model | Classifier | Directions | Threshold | Stand-ins | Recordings | Units | Houses | Unknown, unit-weighted | Unknown, plain | Uncertain, plain |
|---|---|---|---|---|---|---|---|---|---|---|
| A | Random Forest | one | 0.4483 | 3407 | 1719 | 305 | 64 | 10.0 % | 12.2 % | 0.0 % |
| A | Random Forest | two | 0.4430 | 1688 | 1688 | 301 | 64 | 10.0 % | 13.0 % | 2.8 % |
| A | KNN | one | 0.6329 | 3407 | 1719 | 305 | 64 | 10.0 % | 11.7 % | 0.0 % |
| A | KNN | two | 0.5489 | 1688 | 1688 | 301 | 64 | 10.0 % | 11.9 % | 2.6 % |
| B | Random Forest | one | 0.4833 | 3477 | 1789 | 311 | 65 | 9.8 % | 10.6 % | 0.0 % |
| B | Random Forest | two | 0.4817 | 1688 | 1688 | 301 | 64 | 10.0 % | 11.9 % | 2.4 % |
| B | KNN | one | 1.0000 | 3477 | 1789 | 311 | 65 | 0.0 % | 0.0 % | 0.0 % |
| B | KNN | two | 1.0000 | 1688 | 1688 | 301 | 64 | 9.5 % | 9.4 % | 0.0 % |

- `Uncertain` results come on top of the 10 % budget.
- The one-direction Random Forest thresholds are practically those of Checkpoint 4. This is expected: one signature is the same case.

## Results with held-out houses

Each run repeats tuning and calibration on its own training rows (five outer house folds), so these rates are not measured on the calibration data. They describe the **procedure**: a run can choose other parameters than the frozen ones. The "frozen parameters" columns repeat the runs with the parameters of `group_settings.json` and thresholds recalibrated per run. They describe the frozen classifiers better, but are not fully held out, because those parameters were chosen on all training rows. The difference matters most for KNN: many Model B runs chose k = 3 or 5 instead of the frozen k = 1. The per-category and single-unit tables use tuned parameters, and rates of one category are sensitive to them. For the Random Forest of Model B, for example, withheld Vacuum is accepted in 11.0 % of the stand-ins with tuned and 38.4 % with frozen parameters (two directions), and the lab Incandescent Light Bulb in 100.0 % and 0.0 %. All frozen rates are in `frozen_parameters/stand_in_rates.csv`.

**Known categories** (share of stand-ins; unit-weighted `Unknown` share in brackets):

| Model | Classifier | Directions | Correct | Wrong | Unknown | Uncertain | Accuracy of accepted | Frozen parameters: correct / wrong / Unknown / Uncertain |
|---|---|---|---|---|---|---|---|---|
| A | Random Forest | one | 73.8 % | 16.9 % | 9.3 % (8.1 %) | 0.0 % | 81.4 % | 74.3 % / 16.1 % / 9.5 % / 0.0 % |
| A | Random Forest | two | 71.8 % | 14.2 % | 9.4 % (7.5 %) | 4.6 % | 83.5 % | 72.3 % / 13.6 % / 10.0 % / 4.1 % |
| A | KNN | one | 72.3 % | 20.5 % | 7.2 % (6.5 %) | 0.0 % | 77.9 % | 71.8 % / 18.0 % / 10.2 % / 0.0 % |
| A | KNN | two | 70.1 % | 16.1 % | 7.2 % (6.2 %) | 6.6 % | 81.3 % | 70.9 % / 15.3 % / 9.5 % / 4.3 % |
| B | Random Forest | one | 79.6 % | 13.2 % | 7.2 % (7.3 %) | 0.0 % | 85.8 % | 80.2 % / 13.3 % / 6.5 % / 0.0 % |
| B | Random Forest | two | 77.3 % | 10.4 % | 7.5 % (6.8 %) | 4.9 % | 88.1 % | 78.0 % / 10.7 % / 6.8 % / 4.5 % |
| B | KNN | one | 79.5 % | 17.2 % | 3.3 % (2.5 %) | 0.0 % | 82.2 % | 80.7 % / 19.3 % / 0.0 % / 0.0 % |
| B | KNN | two | 76.9 % | 12.7 % | 6.3 % (5.6 %) | 4.1 % | 85.8 % | 77.4 % / 13.7 % / 6.4 % / 2.4 % |

**Withheld categories** (mean over the 11 home categories; a complete category is withheld and should not be accepted):

| Model | Classifier | Directions | Accepted (error) | Unknown | Uncertain | Frozen parameters: accepted (error) |
|---|---|---|---|---|---|---|
| A | Random Forest | one | **71.4 %** | 28.6 % | 0.0 % | **70.1 %** |
| A | Random Forest | two | **67.2 %** | 29.2 % | 3.6 % | **66.8 %** |
| A | KNN | one | **92.4 %** | 7.6 % | 0.0 % | **84.4 %** |
| A | KNN | two | **72.0 %** | 17.9 % | 10.1 % | **69.0 %** |
| B | Random Forest | one | **68.2 %** | 31.8 % | 0.0 % | **65.7 %** |
| B | Random Forest | two | **63.1 %** | 34.7 % | 2.2 % | **61.6 %** |
| B | KNN | one | **91.1 %** | 8.9 % | 0.0 % | **100.0 %** |
| B | KNN | two | **74.0 %** | 22.2 % | 3.8 % | **77.5 %** |

Do not compare Models A and B through these tables: their folds differ, and B's include the lab.

### Model A per category, two directions

| Category | RF: not accepted | RF: wrong | KNN: not accepted | KNN: wrong | RF: withheld but accepted | KNN: withheld but accepted |
|---|---|---|---|---|---|---|
| Air Conditioner | 54.6 % | 10.3 % | 49.0 % | 11.3 % | 48.5 % | 53.1 % |
| Compact Fluorescent Lamp | 0.5 % | 7.3 % | 0.0 % | 4.9 % | 100.0 % | 92.7 % |
| Fan | 15.2 % | 41.0 % | 18.6 % | 40.5 % | 65.7 % | 65.7 % |
| Fridge | 21.8 % | 6.9 % | 32.2 % | 6.9 % | 57.5 % | 59.8 % |
| Hairdryer | 6.9 % | 6.5 % | 4.5 % | 19.5 % | 45.1 % | 85.8 % |
| Heater | 16.5 % | 45.9 % | 16.5 % | 57.6 % | 89.4 % | 100.0 % |
| Incandescent Light Bulb | 8.8 % | 17.7 % | 6.8 % | 12.2 % | 86.4 % | 70.1 % |
| Laptop | 6.5 % | 3.0 % | 6.5 % | 7.1 % | 74.0 % | 84.0 % |
| Microwave | 7.5 % | 1.0 % | 7.0 % | 4.0 % | 0.5 % | 10.0 % |
| Vacuum | 1.4 % | 0.0 % | 0.0 % | 0.0 % | 89.0 % | 86.3 % |
| Washing Machine | 9.7 % | 34.7 % | 13.9 % | 19.4 % | 83.3 % | 84.7 % |

### Model B per category, two directions

| Category | RF: not accepted | RF: wrong | KNN: not accepted | KNN: wrong | RF: withheld but accepted | KNN: withheld but accepted |
|---|---|---|---|---|---|---|
| Air Conditioner | 42.3 % | 7.7 % | 27.8 % | 8.8 % | 65.5 % | 64.9 % |
| Compact Fluorescent Lamp | 0.5 % | 7.3 % | 0.0 % | 5.9 % | 98.0 % | 100.0 % |
| Fan | 12.4 % | 31.4 % | 13.8 % | 34.3 % | 65.7 % | 76.7 % |
| Fridge | 19.5 % | 3.4 % | 25.3 % | 6.9 % | 64.4 % | 57.5 % |
| Hairdryer | 14.6 % | 2.8 % | 7.3 % | 8.1 % | 49.6 % | 89.4 % |
| Heater | 7.1 % | 49.4 % | 5.9 % | 51.8 % | 95.3 % | 100.0 % |
| Incandescent Light Bulb | 5.4 % | 7.5 % | 4.8 % | 9.5 % | 85.0 % | 83.0 % |
| Laptop | 6.5 % | 0.0 % | 14.2 % | 5.3 % | 68.6 % | 78.1 % |
| Microwave | 5.5 % | 0.5 % | 3.0 % | 4.0 % | 14.5 % | 12.5 % |
| Vacuum | 0.0 % | 0.0 % | 0.0 % | 0.0 % | 11.0 % | 58.9 % |
| Washing Machine | 13.9 % | 22.2 % | 15.3 % | 16.7 % | 76.4 % | 93.1 % |

"Not accepted" is `Unknown` plus `Uncertain`.

### Categories tested on a single inferred unit

One-direction stand-ins only, and none of these categories was known to the model, so every acceptance is an error. In the lab test the house, but not the unit, is in the training rows. These are observations of one unit each, not general rates. The lab-only categories also appear as unseen in Model B's house-fold runs (`stand_in_rates.csv`): KNN accepted all of them, Random Forest all except Soldering Iron.

| Model | Test | Category | Signatures | RF accepted | KNN accepted |
|---|---|---|---|---|---|
| A | external | Blender | 2 | 100.0 % | 100.0 % |
| A | external | Coffee maker | 10 | 100.0 % | 100.0 % |
| A | external | Hair Iron | 10 | 100.0 % | 100.0 % |
| A | external | Soldering Iron | 10 | 0.0 % | 90.0 % |
| A | external | Water kettle | 10 | 90.0 % | 100.0 % |
| B | external | Blender | 2 | 100.0 % | 100.0 % |
| B | lab | Air Conditioner | 10 | 0.0 % | 100.0 % |
| B | lab | Coffee maker | 10 | 100.0 % | 100.0 % |
| B | lab | Compact Fluorescent Lamp | 10 | 100.0 % | 100.0 % |
| B | lab | Fan | 10 | 100.0 % | 100.0 % |
| B | lab | Fridge | 20 | 100.0 % | 100.0 % |
| B | lab | Hair Iron | 10 | 50.0 % | 100.0 % |
| B | lab | Incandescent Light Bulb | 10 | 100.0 % | 100.0 % |
| B | lab | Soldering Iron | 10 | 0.0 % | 100.0 % |
| B | lab | Vacuum | 10 | 0.0 % | 100.0 % |
| B | lab | Water kettle | 10 | 100.0 % | 100.0 % |

## Limitations

1. **Stand-ins are easier than real groups.** Early and late come from one recording of an appliance running alone. In a label-free check before this checkpoint, ON and OFF had different top categories in 14 (Model A) and 16 (Model B) of 54 real pilot groups, but early and late differ in only about 8 % of submetered recordings (Random Forest). More `Unknown` and `Uncertain` results must be expected on real groups; the 10 % does not carry over.
2. **Unseen categories are mostly accepted.** An accepted category means "most similar known category", not a confirmed identity. These runs test unseen categories, not unseen physical units.
3. **KNN thresholds are coarse.** With few neighbours only a few scores are possible. For the frozen KNN of Model B both thresholds are 1.0. A single usable signature is then never `Unknown`. If any usable signature of a group disagrees with the others, the score falls below 1 and the group is `Unknown`, so this classifier never gives `Uncertain`; the candidate categories are still listed. Its two-direction threshold is also unstable: with k = 1, the evaluation runs gave either 0.5 (conflicts become `Uncertain`) or 1.0 (conflicts become `Unknown`).
4. **No lab recording has a late signature.** Model B's two-direction thresholds therefore rest on home recordings only, and its lab-only categories could not be tested with two directions.
5. **Groups with several ON or OFF signatures were not calibrated.** No submetered recording has more than one of each, and recordings were not pooled to imitate it. The two-direction threshold is used; the behaviour is covered by synthetic tests only. Disagreement **within** one direction is averaged and not flagged in the decision; it is visible only in the evidence per event. An exact tie is resolved alphabetically and can count as ON/OFF agreement.
6. **The 10 % is an average.** Categories differ widely (tables above), and accepted known categories can be wrong, most often Heater and Fan.
7. Physical units are inferred from metadata, not provided by PLAID.
8. The settings file does not lock the code. `frozen_code_hashes.json` records the source hashes and library versions; it is not checked automatically.

## Audit

First independent read-only audit: PASS WITH ISSUES, no critical or major finding. All thresholds and all tuned stand-in decisions were reproduced with separate code. Its findings led to the frozen-parameter results, three more tests and clearer limitations; the decision rule and the thresholds did not change. The auditor could not confirm the counts on real pilot groups in limitation 1, because it had no access to aggregate data.

A second, fresh audit of the corrections: PASS WITH ISSUES, minor findings only (wording, two missing file hashes, two test gaps). They were corrected afterwards; these last corrections were not audited again.

## Files

- `stand_in_decisions.csv`: every stand-in decision with scores and thresholds.
- `stand_in_rates.csv`: outcome shares per model, classifier, test, configuration and category.
- `frozen_parameters/`: the same two files for the runs with frozen parameters (`--parameters frozen`).
- Rebuild with `PYTHONPATH=src`: `python -m phase3.group_identification` writes the settings once, and `python -m phase3_eval.evaluate_group_rule --output-dir <new folder> --jobs 9` repeats the tests.
