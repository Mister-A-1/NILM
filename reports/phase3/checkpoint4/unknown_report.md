# Phase 3, Checkpoint 4: Unknown handling and frozen settings

Submetered recordings only (0001–1876). No aggregate recording, label or marker was used.

## Main result

**The Unknown rule rejects few known appliances, but it does not reliably detect unseen categories.**

| At the frozen 10 % budget | Model A (unseen houses) | Model B (known appliances) |
|---|---|---|
| Known signatures wrongly rejected | 0.093 (unit-weighted 0.081) | 0.072 (unit-weighted 0.073) |
| **Unseen-category signatures wrongly accepted, mean of 11 categories** | **0.714** (95 % interval 0.677–0.748) | **0.682** (0.642–0.719) |
| Accuracy without Unknown | 0.785 | 0.840 |
| Accuracy of the accepted answers | 0.814 | 0.858 |

About 7 of 10 signatures from an unseen category still receive a known label. An accepted answer must therefore not be read as proof that the appliance belongs to a known category.

Do not compare the two columns with each other: Model B is tested on other folds, which include the lab.

## Method

- **Frozen models.** A: Random Forest, 17 scale-free features. B: Random Forest, the same features plus the size of the fundamental current. Including current size in B is a design choice, not a proven generalization advantage. The other feature sets and the KNN results remain in the Checkpoint 3 report.
- **Decision rule.** (1) No usable signature: `Unknown`, with the reason. (2) Average the class probabilities of the usable signatures. (3) Highest probability below the threshold: `Unknown`; otherwise that category.
- **Threshold criterion.** The threshold rejects 10 % of the known signatures when their houses are held out (four inner house folds, each inferred unit weighted equally). It uses known categories with more than one house and no unseen category, so it was not tuned on the results below. The 10 % is a chosen cost, not an optimum.
- **Evaluation.** Every run repeats tuning and calibration on its own training rows. Houses, inferred units and recordings never cross a split, so the early and late signatures of a recording stay together. Units are inferred from metadata; PLAID does not provide them.

| Test | Withheld | Purpose |
|---|---|---|
| known | nothing; five house folds | false rejection |
| withheld | one complete category; five house folds | false acceptance |
| lab (B only) | one category; tested on its lab unit | unseen unit, but its house is in training |
| external | nothing; categories the model never had | false acceptance |

The withheld runs test the rejection of unseen **categories**. They do not show generalization to unseen physical **units**.

## Frozen settings

`src/phase3/frozen_settings.json`, written once:

| Model | Trees | Min. samples per leaf | Features per split | Class balancing | Threshold |
|---|---|---|---|---|---|
| A | 300 | 4 | sqrt | yes | 0.4484 |
| B | 300 | 1 | sqrt | yes | 0.4833 |

The settings file stores the training table hash and the scikit-learn version, and both are checked on loading. It does not pin the code. `frozen_code_hashes.json` records the source hashes and library versions; it is not checked automatically.

## Model A per category (share of signatures)

| Category | Units | Known: wrongly rejected | Known: accepted, wrong label | Withheld: accepted (error) | Withheld: most common labels |
|---|---|---|---|---|---|
| Air Conditioner | 21 | 0.276 | 0.268 | 0.603 | Fan 161, Fridge 64 |
| Compact Fluorescent Lamp | 39 | 0.002 | 0.073 | 1.000 | Laptop 410 |
| Fan | 30 | 0.110 | 0.424 | 0.652 | Air Conditioner 144, Incandescent Light Bulb 93 |
| Fridge | 30 | 0.160 | 0.137 | 0.709 | Air Conditioner 86, Washing Machine 20 |
| Hairdryer | 37 | 0.081 | 0.059 | 0.453 | Heater 168, Air Conditioner 30 |
| Heater | 13 | 0.165 | 0.459 | 0.888 | Hairdryer 99, Air Conditioner 22 |
| Incandescent Light Bulb | 30 | 0.054 | 0.187 | 0.891 | Fan 179, Fridge 61 |
| Laptop | 40 | 0.058 | 0.038 | 0.863 | Compact Fluorescent Lamp 152, Washing Machine 115 |
| Microwave | 32 | 0.040 | 0.022 | 0.108 | Laptop 21, Compact Fluorescent Lamp 13 |
| Vacuum | 15 | 0.041 | 0.000 | 0.822 | Air Conditioner 120 |
| Washing Machine | 18 | 0.048 | 0.374 | 0.864 | Fridge 95, Laptop 17 |

External categories, one inferred unit each:

| Category | Signatures | Rejected | Accepted as |
|---|---|---|---|
| Blender | 2 | 0.00 | Compact Fluorescent Lamp 1, Vacuum 1 |
| Coffee maker | 10 | 0.00 | Hairdryer 10 |
| Hair Iron | 10 | 0.00 | Hairdryer 10 |
| Soldering Iron | 10 | 1.00 | – |
| Water kettle | 10 | 0.10 | Heater 6, Hairdryer 3 |

## Model B per category (share of signatures)

| Category | Units | Known: wrongly rejected | Known: accepted, wrong label | Withheld: accepted (error) | Withheld: most common labels |
|---|---|---|---|---|---|
| Air Conditioner | 22 | 0.168 | 0.208 | 0.734 | Fan 238, Fridge 50 |
| Coffee maker | 1 | n/a | n/a | 1.000 | Hairdryer 10 |
| Compact Fluorescent Lamp | 40 | 0.002 | 0.071 | 0.991 | Laptop 416 |
| Fan | 31 | 0.065 | 0.333 | 0.670 | Air Conditioner 167, Incandescent Light Bulb 82 |
| Fridge | 31 | 0.144 | 0.077 | 0.785 | Air Conditioner 95, Washing Machine 42 |
| Hair Iron | 1 | n/a | n/a | 1.000 | Hairdryer 10 |
| Hairdryer | 37 | 0.102 | 0.049 | 0.494 | Heater 152, Air Conditioner 57 |
| Heater | 13 | 0.018 | 0.518 | 0.953 | Hairdryer 152, Microwave 10 |
| Incandescent Light Bulb | 31 | 0.079 | 0.079 | 0.914 | Fan 189, Fridge 57 |
| Laptop | 40 | 0.044 | 0.008 | 0.794 | Compact Fluorescent Lamp 156, Washing Machine 113 |
| Microwave | 32 | 0.068 | 0.020 | 0.228 | Washing Machine 67, Laptop 8 |
| Soldering Iron | 1 | n/a | n/a | 0.000 | – |
| Vacuum | 16 | 0.000 | 0.000 | 0.160 | Air Conditioner 24, Microwave 1 |
| Washing Machine | 18 | 0.048 | 0.272 | 0.775 | Fridge 89, Laptop 17 |
| Water kettle | 1 | n/a | n/a | 1.000 | Hairdryer 9, Heater 1 |

Coffee maker, Hair Iron, Soldering Iron and Water kettle each have one unit, in the lab. With the lab held out they are unseen, so they have no false rejection rate and are not in the mean above.

Lab test, one inferred unit per category:

| Category | Signatures | Rejected | Accepted as |
|---|---|---|---|
| Air Conditioner | 10 | 1.00 | – |
| Coffee maker | 10 | 0.00 | Water kettle 10 |
| Compact Fluorescent Lamp | 10 | 0.00 | Laptop 10 |
| Fan | 10 | 0.00 | Air Conditioner 10 |
| Fridge | 20 | 0.00 | Air Conditioner 20 |
| Hair Iron | 10 | 0.50 | Incandescent Light Bulb 5 |
| Incandescent Light Bulb | 10 | 0.00 | Fridge 10 |
| Soldering Iron | 10 | 1.00 | – |
| Vacuum | 10 | 1.00 | – |
| Water kettle | 10 | 0.00 | Coffee maker 10 |

External: Blender, 2 signatures, both accepted. Its house (the lab) is in Model B's training rows.

## Effect of the budget

| Budget | A: known rejected (unit-weighted) | A: unseen accepted | B: known rejected (unit-weighted) | B: unseen accepted |
|---|---|---|---|---|
| 5 % | 0.026 | 0.834 | 0.039 | 0.797 |
| **10 % (frozen)** | 0.081 | 0.714 | 0.073 | 0.682 |
| 20 % | 0.166 | 0.562 | 0.149 | 0.534 |

Even at 20 %, more than half of the unseen signatures are accepted. A stricter threshold alone does not solve the problem.

## Other rejection scores

The highest probability was to be replaced only by a clearly better score for Model A at the 10 % budget. Change in mean false acceptance, paired house bootstrap:

| Score | Change | 95 % interval | Conclusion |
|---|---|---|---|
| Margin between the two highest probabilities | +0.071 | 0.051 to 0.094 | worse |
| Distance to the nearest unit | −0.018 | −0.053 to 0.019 | no established difference |

The highest probability was kept. The distance score depends on the budget: for Model A it is better at 5 % (0.747 against 0.834) and worse at 20 % (0.643 against 0.562). The full wording of this rule (10 % budget, interval excluding zero) was added to the code documentation only after the results, so the files cannot prove that it was fixed beforehand.

## Limitations

1. Unknown handling is weak. Unseen categories that resemble a known one are accepted, for example Compact Fluorescent Lamp as Laptop and Heater as Hairdryer.
2. The 10 % budget is an average, not a guarantee per category: Model A rejects 28 % of Air Conditioner signatures but 0.2 % of Compact Fluorescent Lamp signatures.
3. Accepted known signatures can also be wrong: 16.9 % of all known signatures for A and 13.2 % for B.
4. Results from a single unit (all lab and external tests) are observations, not rates that generalize.
5. Achieved false rejection is somewhat below 10 %. The cause is not established.
6. Each evaluation run calibrates its own threshold (0.390–0.513 for the withheld runs of A), so the rates describe the procedure, not the exact frozen threshold.
7. The confidence is a share of forest votes, not a calibrated probability of being correct.
8. Calibration used single submetered signatures. Behaviour on aggregate events is untested.
9. `predictions.csv` is rounded to six decimals. Because of ties at the threshold, 26 of the 816 rows in `rejection_rates.csv` cannot be reproduced exactly from it (largest difference 0.009).

## Files

- `predictions.csv`: one row per tested signature, with scores and thresholds.
- `rejection_rates.csv`: rates per category, score and budget. `level = recording` combines the early and late signatures.
- `frozen_code_hashes.json`: source hashes and library versions.
