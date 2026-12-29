# Phase 3 Checkpoint 3: P/Q baseline, KNN and Random Forest

2026-12-29. Rebuild: `python -m phase3_eval.cross_validate --output-dir <new folder> --jobs 9`, then `python -m phase3_eval.pilot_check --output <new file>` (with `PYTHONPATH=src`).

## Method

- **Rows:** Model A uses 3,407 signatures from 1,719 recordings, 305 inferred units, 64 houses and 11 categories. Model B adds the lab: 3,517 signatures, 1,829 recordings, 315 units, 65 houses, 15 categories.
- **Folds:** 5 outer folds by house, identical for all experiments of a model. Hyperparameters are tuned in 4 inner house folds of each training part.
- **Unit weighting:** KNN gives each unit one vote at the distance of its closest signature. Random Forest gives the rows of a unit a total weight of 1. Optional category balancing is a tuned setting. No synthetic samples.
- **Scores:** computed on the pooled out-of-fold predictions. Macro-F1 is the primary score. Intervals resample houses (2,000 times) and do not include retraining.
- **Feature sets:** `pq` (P and Q), `scale_free` (17 shape and harmonic features), `scale_free_i1` (plus fundamental current), `combined` (plus fundamental current, P and Q).

## Model A: unseen houses

| kind | features | macro_f1 | macro_f1_low | macro_f1_high | unit_weighted_macro_f1 | weighted_f1 | accuracy | balanced_accuracy |
|---|---|---|---|---|---|---|---|---|
| majority | pq | 0.024 | 0.016 | 0.033 | 0.028 | 0.030 | 0.094 | 0.078 |
| knn | pq | 0.555 | 0.519 | 0.585 | 0.552 | 0.579 | 0.591 | 0.579 |
| knn | scale_free | 0.741 | 0.700 | 0.780 | 0.746 | 0.752 | 0.754 | 0.748 |
| knn | scale_free_i1 | 0.761 | 0.726 | 0.791 | 0.761 | 0.773 | 0.774 | 0.770 |
| knn | combined | 0.774 | 0.733 | 0.807 | 0.774 | 0.786 | 0.792 | 0.774 |
| rf | pq | 0.559 | 0.518 | 0.600 | 0.557 | 0.587 | 0.595 | 0.568 |
| rf | scale_free | 0.779 | 0.733 | 0.808 | 0.774 | 0.784 | 0.785 | 0.771 |
| rf | scale_free_i1 | 0.794 | 0.751 | 0.822 | 0.790 | 0.801 | 0.802 | 0.784 |
| rf | combined | 0.798 | 0.751 | 0.830 | 0.794 | 0.809 | 0.811 | 0.788 |

Paired differences in macro-F1 on the same house resamples (95 % interval):

| Comparison | Difference | Interval | Established? |
|---|---|---|---|
| RF scale_free - RF pq | +0.22 | 0.16 to 0.27 | Yes |
| KNN scale_free - KNN pq | +0.19 | 0.13 to 0.24 | Yes |
| RF - KNN, scale_free | +0.04 | -0.01 to 0.08 | No, a tendency |
| RF - KNN, combined | +0.02 | -0.02 to 0.07 | No |
| RF scale_free_i1 - RF scale_free | +0.015 | 0.001 to 0.030 | Small; see campaigns below |
| RF combined - RF scale_free_i1 | +0.005 | -0.01 to 0.02 | No |

There is no correction for multiple comparisons. The best of eight configurations is slightly optimistic because it was picked on these same folds.

Macro-F1 for other random house splits:

| kind | features | split 0 | split 1 | split 2 |
|---|---|---|---|---|
| knn | pq | 0.555 | 0.579 | 0.536 |
| knn | scale_free | 0.741 | 0.732 | 0.762 |
| knn | scale_free_i1 | 0.761 | 0.748 | 0.762 |
| knn | combined | 0.774 | 0.740 | 0.772 |
| rf | pq | 0.559 | 0.546 | 0.532 |
| rf | scale_free | 0.779 | 0.766 | 0.776 |
| rf | scale_free_i1 | 0.794 | 0.785 | 0.797 |
| rf | combined | 0.798 | 0.781 | 0.814 |

### Per category (Random Forest, scale_free)

| category | units | recordings | signatures | precision | recall | f1 | KNN scale_free f1 | RF pq f1 |
|---|---|---|---|---|---|---|---|---|
| Air Conditioner | 21 | 194 | 388 | 0.526 | 0.616 | 0.568 | 0.585 | 0.574 |
| Compact Fluorescent Lamp | 39 | 205 | 410 | 0.969 | 0.924 | 0.946 | 0.955 | 0.836 |
| Fan | 30 | 210 | 420 | 0.548 | 0.500 | 0.523 | 0.512 | 0.334 |
| Fridge | 30 | 88 | 175 | 0.688 | 0.817 | 0.747 | 0.672 | 0.444 |
| Hairdryer | 37 | 246 | 492 | 0.800 | 0.904 | 0.849 | 0.771 | 0.698 |
| Heater | 13 | 85 | 170 | 0.683 | 0.494 | 0.573 | 0.375 | 0.162 |
| Incandescent Light Bulb | 30 | 147 | 294 | 0.829 | 0.775 | 0.801 | 0.794 | 0.662 |
| Laptop | 40 | 196 | 365 | 0.871 | 0.920 | 0.895 | 0.863 | 0.575 |
| Microwave | 32 | 200 | 400 | 0.979 | 0.953 | 0.966 | 0.926 | 0.658 |
| Vacuum | 15 | 73 | 146 | 0.986 | 0.993 | 0.990 | 0.933 | 0.658 |
| Washing Machine | 18 | 75 | 147 | 0.905 | 0.585 | 0.711 | 0.764 | 0.547 |

### Confusion matrix (Random Forest, scale_free)

| true / predicted | AC | CFL | Fan | Fridge | Hairdryer | Heater | Bulb | Laptop | Microwave | Vacuum | Washing |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Air Conditioner | 239 | 0 | 113 | 21 | 5 | 4 | 0 | 0 | 4 | 2 | 0 |
| Compact Fluorescent Lamp | 0 | 379 | 0 | 0 | 0 | 0 | 0 | 31 | 0 | 0 | 0 |
| Fan | 142 | 0 | 210 | 10 | 24 | 0 | 34 | 0 | 0 | 0 | 0 |
| Fridge | 12 | 0 | 2 | 143 | 0 | 0 | 13 | 0 | 2 | 0 | 3 |
| Hairdryer | 12 | 0 | 0 | 0 | 445 | 35 | 0 | 0 | 0 | 0 | 0 |
| Heater | 20 | 0 | 0 | 0 | 66 | 84 | 0 | 0 | 0 | 0 | 0 |
| Incandescent Light Bulb | 0 | 0 | 53 | 3 | 10 | 0 | 228 | 0 | 0 | 0 | 0 |
| Laptop | 10 | 12 | 0 | 0 | 1 | 0 | 0 | 336 | 0 | 0 | 6 |
| Microwave | 8 | 0 | 2 | 4 | 5 | 0 | 0 | 0 | 381 | 0 | 0 |
| Vacuum | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 145 | 0 |
| Washing Machine | 10 | 0 | 3 | 27 | 0 | 0 | 0 | 19 | 2 | 0 | 86 |

All other matrices are in the `confusion_*.csv` files.

### Dependence on calibration

Trained on one campaign and tested on the other (macro-F1):

| kind | features | tested on 2013 | tested on 2014 |
|---|---|---|---|
| knn | pq | 0.311 | 0.429 |
| knn | scale_free | 0.654 | 0.681 |
| knn | scale_free_i1 | 0.556 | 0.673 |
| knn | combined | 0.623 | 0.657 |
| rf | pq | 0.291 | 0.305 |
| rf | scale_free | 0.661 | 0.671 |
| rf | scale_free_i1 | 0.617 | 0.736 |
| rf | combined | 0.665 | 0.699 |

Adding the fundamental current lowers the score for 2013 and raises it for 2014 with Random Forest, and lowers both with KNN. Its gain in the pooled folds is therefore not independent of calibration. The training sets also differ in size and content, so calibration is not proven to be the only cause.

## Early and late signatures

Training on both states instead of early only (scale_free, all test signatures, 95 % interval of the F1 difference):

| | Random Forest | KNN |
|---|---|---|
| Macro-F1 | +0.03 (0.00 to 0.06) | +0.05 (0.02 to 0.08) |
| Air Conditioner F1 | +0.09 (0.01 to 0.13) | +0.03 (-0.05 to 0.11) |
| Fridge F1 | +0.12 (0.04 to 0.21) | +0.10 (0.02 to 0.22) |

Fridge clearly benefits. For Air Conditioner the gain is mostly on late signatures, and with KNN it is not established.

## Model B: known appliances

**Cross-validation cannot measure this.** The lab is one house, so its units are never in training and test together. Soldering Iron, Coffee maker, Water kettle and Hair Iron score 0 there by construction. The "11 home categories" rows in `metrics.csv` are an unseen-house score, and their folds differ from Model A, so the two models must not be compared through them.

The known-appliance evidence is the pilot check: aggregate events of the same physical lab units (accuracy):

| kind | features | Model A, unseen units (73 events) | Model B, same 73 events | Model B, all 126 events |
|---|---|---|---|---|
| knn | combined | 0.603 | 0.808 | 0.849 |
| knn | pq | 0.548 | 0.712 | 0.595 |
| knn | scale_free | 0.616 | 0.767 | 0.738 |
| knn | scale_free_i1 | 0.562 | 0.822 | 0.857 |
| rf | combined | 0.616 | 0.890 | 0.849 |
| rf | pq | 0.562 | 0.699 | 0.556 |
| rf | scale_free | 0.534 | 0.781 | 0.738 |
| rf | scale_free_i1 | 0.767 | 0.904 | 0.825 |

- Only events that were detected, matched to a marker and usable are scored: 126 events from 32 pilot recordings, 47 of them outside any Phase 2.1 group. This is not end-to-end performance.
- There is one unit per category, so this shows recognition of these units only.
- The lab Laptop recordings are unusable; Model B knows Laptop only from homes (1 event).
- Model A recognises the lab AC in 90 % of ON events but only 20 % of OFF events (scale_free, KNN and RF).

## Limitations

1. **Few units:** Heater has 13, Vacuum 15 and Washing Machine 18. Their scores are uncertain.
2. **Similar signatures:** AC/Fan and Heater/Hairdryer cause most errors. Kettle and coffee maker have the same waveform shape.
3. **Inferred units:** wrong merges cannot leak, because houses are kept whole, but they change unit weights.
4. **Unequal influence:** units have 2 to 46 signatures. Weights are equal, but a unit with more signatures has more chances to be the closest in KNN.
5. **Lab-only categories:** one unit each; generalization cannot be tested.
6. **Not NILM performance:** these scores assume a clean signature of one appliance. Missed, merged and ungrouped events are not included.
7. **Closed set:** every input gets one of the known categories. `Unknown` handling is Checkpoint 4.
8. **Traceability:** predictions are saved for the main split with both states. Other splits and training states are saved as scores only; rerunning reproduces them.

## Audit

Independent read-only audit: PASS WITH ISSUES. No leakage was found, all 80 KNN and Random Forest folds were reproduced exactly with separate code, and all scores were recomputed. The issues concerned interpretation and are included above.
