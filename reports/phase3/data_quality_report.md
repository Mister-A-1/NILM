# Phase 3 training data: units, data quality and limitations

Checkpoint 2, 2026-12-29. Source: the 1,876 submetered PLAID recordings in the Phase 1 master dataset.
Files: `training_table.csv` (two rows per recording: early and late) and `inferred_units.csv` (one row per unit).
Rebuild with `PYTHONPATH=src python -m phase3.training_data --jobs 6 --output-dir <new folder>`.

## Inferred appliance units

**PLAID provides no physical instance IDs. Every unit ID here is inferred.**

1. A house is campaign year + location. `house1` in 2013 and in 2014 are treated as different homes, which gives the 65 locations stated in the PLAID paper.
2. Recordings share a unit if house, type, brand, model, wattage, current, voltage and year are all equal as stored.
3. The operating mode (`status`) and the electrical signature are not used.
4. Without any of the metadata in rule 2, a unit means "this type in this house" (`unit_basis` = "house and type only").

| Item | Count |
|---|---|
| Recordings | 1,876 |
| Categories | 16 |
| Inferred units | 319 (91 with metadata, 228 from house and type only) |
| Units with at least one usable signature | 316 |

### Missing or odd metadata

- All 1,026 recordings of 2013 have no brand, model or rating. So do 25 recordings of 2014 (house4 Microwave, house5 Fan) and the 2 Blender recordings.
- `manufacture_year` is filled in 23 recordings, all as `7/3/1905`. This is probably the year 2011 converted to a date by a spreadsheet. It is kept as stored.

### Possible wrong merges

Six units without metadata have more than six recordings of one mode (marked in the `review` column). They are kept merged.

| Unit | Recordings | Electrical evidence of two appliances |
|---|---|---|
| 2013/house42 CFL | 10 | Strong: current changes 2.7 times and the shape changes after recording 822 |
| 2013/house27 CFL | 10 | Likely: late current changes 1.5 times after recording 514 |
| 2013/house6 CFL | 12 | Weak: small shape change after recording 81 |
| 2013/house21 CFL, 2013/house41 CFL | 10 each | None; two identical lamps cannot be excluded |
| 2013/house28 Laptop | 7 | None |

2013/house30 Washing Machine also changes after recording 597, which may be a different wash phase.

### Possible wrong splits

Nine house and type combinations contain two units. Each pair has two different brands, so no wrong split was found.

### Duplicate recordings in PLAID

Recordings 367-371 (2013/house19 Laptop) are byte-identical, in the raw CSV files too, to 222-226 (2013/house11 Laptop). The correct house is unknown. The later copies are excluded, which leaves 2013/house19 Laptop without usable data.

### Effect on evaluation

- Folds are split by house, so a wrong merge or split inside a house cannot leak. It only changes unit counts and per-unit weights.
- If one home took part in both 2013 and 2014, its appliances could be on both sides of a split. The metadata cannot show this; the PLAID paper counts 65 different locations.

## Early and late signatures

- **Early:** 10 cycles, starting 18 cycles after switch-on. If the load was already on (234 recordings, 153 of them Laptop), this is 18 cycles after the start and `switch_on_recorded` is False.
- **Late:** the last 10 cycles, leaving out the final 2. It starts 0.6 to 19.7 s after switch-on (median 2.6 s) and never overlaps the early window.
- They are two observations of one recording, not two samples of independent appliances.

| Result | Early | Late |
|---|---|---|
| Usable | 1,637 | 1,660 |
| Usable with a warning (current not steady) | 164 | 58 |
| Excluded: weak signal (below 0.03 A) | 70 | 21 |
| Excluded: recording too short | 0 | 132 (all lab recordings) |
| Excluded: duplicate waveform | 5 | 5 |

1,688 recordings have both signatures, 143 have one and 45 have none.

### Change from early to late (home recordings with both)

"Changed" means that the fundamental current changed by more than about 20-25 % or its phase by more than 5 degrees.

| Category | Late / early current (median) | Phase change (median) | Changed |
|---|---|---|---|
| Vacuum | 0.73 | 2.3 deg | 99 % |
| Microwave | 1.74 | 64.4 deg | 92 % |
| Air Conditioner | 0.74 | 7.9 deg | 91 % |
| Fridge | 0.89 | 6.8 deg (10 % of recordings above 26 deg) | 60 % |
| Washing Machine | 0.99 | 1.9 deg | 29 % |
| Laptop | 1.01 | 0.6 deg | 24 % |
| Compact Fluorescent Lamp | 0.97 | 0.7 deg | 11 % |
| Fan | 0.98 | 0.6 deg | 10 % |
| Heater | 1.00 | 0.0 deg | 8 % |
| Hairdryer, Incandescent Light Bulb | 0.99, 1.00 | up to 0.1 deg | 0 % |

## Counts per category

| Category | Recordings | Units | Usable home units | Usable early / late | Status |
|---|---|---|---|---|---|
| Hairdryer | 246 | 37 | 37 | 246 / 246 | Models A and B |
| Compact Fluorescent Lamp | 230 | 41 | 39 | 215 / 205 | Models A and B |
| Fan | 220 | 31 | 30 | 220 / 210 | Models A and B |
| Laptop | 216 | 42 | 40 | 170 / 195 | Models A and B (no usable lab recording) |
| Air Conditioner | 204 | 22 | 21 | 204 / 194 | Models A and B |
| Microwave | 200 | 32 | 32 | 200 / 200 | Models A and B |
| Incandescent Light Bulb | 157 | 31 | 30 | 157 / 147 | Models A and B |
| Fridge | 108 | 31 | 30 | 107 / 88 | Models A and B |
| Heater | 85 | 13 | 13 | 85 / 85 | Models A and B; few units |
| Vacuum | 83 | 16 | 15 | 83 / 73 | Models A and B; few units |
| Washing Machine | 75 | 18 | 18 | 72 / 75 | Models A and B; few units |
| Soldering Iron | 20 | 1 | 0 | 10 / 0 | Model B only; single unit |
| Coffee maker | 10 | 1 | 0 | 10 / 0 | Model B only; single unit |
| Water kettle | 10 | 1 | 0 | 10 / 0 | Model B only; single unit |
| Hair Iron | 10 | 1 | 0 | 10 / 0 | Model B only; single unit |
| Blender | 2 | 1 | 0 | 2 / 0 | Not used for training |

| | Rows | Recordings | Inferred units | Houses |
|---|---|---|---|---|
| Model A | 3,407 | 1,719 | 305 | 64 |
| Model B | 3,517 | 1,829 | 315 | 65 |

## Rules for model evaluation

- Split by house (`house_folds`). `check_no_leakage` rejects any shared house, unit, recording or waveform.
- One of the five folds has no Heater unit and another no Washing Machine unit in its test part. Compute macro-F1 on the pooled out-of-fold predictions, not as a mean over folds.
- The four single-unit categories cannot be cross-validated: when their house is held out, no training example is left.
- Model B's aggregate test uses the same physical lab units as its training data. That is intended (known appliances) and is never evidence of generalization.
- No SMOTE or other synthetic samples. Report unit counts next to every result.

## Voltage warning (Checkpoint 1)

An event signature gets the warning "voltage change affects the other loads" when

    (background current) x (relative voltage change) / (recovered current) > 0.10

The background current is the fundamental current of the loads that stay on. The value estimates how much of the recovered current is caused by those loads following the voltage. It is not a limit on the voltage change itself.

The 6.6 % reported in Checkpoint 1 was measured by a separate check, 8-13 cycles after the event, while a vacuum was still starting. In the windows used for signatures the largest change is 4.7 %, at an event with almost no background current, so its effect is about 0. The largest effect in the 168 usable pilot events is 0.064 (background 7.5 A, recovered current 0.31 A, voltage change 0.3 %), below the 0.10 limit.

## Limitations kept from Checkpoint 1

1. **AC OFF:** current about 73 % of the lab reference and phase about 12 deg away. The change is also visible from early to late in the home recordings. The lab recordings are too short for a late signature.
2. **Fridge:** 0.3 s after switch-on the compressor is still starting. At OFF the current is 13 % of the lab reference.
3. **Laptop and Blender:** aggregate signatures could not be compared with a lab reference. CFL was compared for two events only.
4. **Similar appliances:** kettle, coffee maker and bulb have almost the same waveform shape, and so do AC and fan.
5. **Calibration:** measured power is below rated power in 2014 and 2017 by an unknown factor. No correction is applied.
