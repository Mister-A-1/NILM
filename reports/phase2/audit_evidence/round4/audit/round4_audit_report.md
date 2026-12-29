# Phase 2 Round 4 independent audit (CUSUM detection and verification)

- **Auditor:** independent Audit Agent (read-only). **Date:** 2026-12-28.
- **Code audited:** live `src/phase2` and `tests/phase2`, which are byte-identical to `audit_evidence/round4/code_snapshot_round4_as_tested`. Against the round-3 snapshot, only `events.py` and `jumps.py` changed.
- Phase 2 is **not** signed off; that decision belongs to the project owner.

## 1. Verdict: FAIL

Round 3's F1–F4 are fixed on the cases where they were reported:
- F1: 3/3 ramp steps now listed, and lost steps in my round-3 grid fell from 35 to 6 out of 288.
- F2: soft starts found in the round-3 grid rose from 67 to 100 out of 108.
- F3: no biased Verified rows remain (0/14).
- F4: no doubled ΔP or phantom rows (0/20).

There is no regression on the Audit-3 batteries.

The owner's own criteria are still breached by:
1. **Owner decision 1 is not met.** Cancelling ON/OFF pairs give two normal-looking rows at 4 cycles, and one row carrying a full first-edge signature at 3 cycles.
2. **Soft starts fail systematically under slow base-load wander.** This is a whole condition region: 9 of 225 detected, against 221 of 225 in white noise.
3. **Some Verified rows are incorrect.** One Verified row covers two switches, and four Verified rows have ΔP outside 3 W / 10 %.

There are also two major issues: a raised detection floor on large loads whose cycle length alternates, and a rare silent loss of a large switch.

## 2. Findings

| # | Severity | Finding and reproduction | Root cause | Failures / tests | Real recordings? | Fix or document |
|---|---|---|---|---|---|---|
| 1 | **Blocking** (owner decision 1) | **Cancelling pairs ±25…±1000 W at 3–4 cycles, 50.03/59.98 Hz, clean and white noise (`cancel_pair.py`).** At gap 3: one Uncertain row, but it says ON (or OFF) and carries the full first-edge ΔP/ΔQ/ΔIrms (e.g. ON +1000 W, +400 var, +8.75 A). The status gives "spike, cancelling switches, or a jump at the noise limit" as alternatives. At gap 4: two separate rows (split: ON +D, OFF −D) with full signatures and no cancelling flag. | `events.py:806-808` (RETURN reason only when the windowed ΔP < min ΔP, and ΔP = first-edge K); `events.py:719-722, 827-829` (gap ≥ fit = 4 is split into two rows) | Gap 3–4: one row explicitly flagged as a cancelling pair in 24/48; the other 24 (all at gap 4) give two rows. At gap 3 the ΔP shows the full edge in 24/24. | No (no such pair in the 5 recordings) | **Fix.** One dedicated status, e.g. "Uncertain: possible cancelling ON/OFF pair (not an appliance signature)", for both gaps. The row must not look like a 1-edge signature (for example, net ΔP ≈ 0 with the edge size in the status). Keep the Excel columns. |
| 2 | **Blocking** (systematic) | **Soft starts are not detected when the base load wanders slowly.** Base 1200/2500/3500 W; 30–600 W; 0.12–0.5 s; linear, smoothstep and cosine; AR(1) load wander, τ = 0.4 s, sd 0.1 % or 0.4 % of base, plus white noise. In white noise alone: 98.2 %. | The levels must be stable for 1 s (6 block medians within tol/2), with tol = max(3 W, 6σ, 6·local σ) (`events.py:440`, `_stable_level` at `events.py:273-279`). The second-difference local σ (`events.py:287-304`) removes slow wander by construction, so 1–3 W of wander fails even a 600 W rise. | 9/225 detected (0.4 % wander: 8/135; 0.1 % wander: 1/90). 2 rows listed with the wrong direction (Uncertain, 0.4 % wander). | **Possibly.** In quiet 1-s windows of the real recordings, the spread of 10-cycle block medians has a median of 0.77–1.05 W in 1877/2000/2200. The limit is 1.5–2 W, and 8–45 % of quiet windows exceed it (`real_wander_out.txt`). No soft start is listed in the 5 recordings, so the real impact is unproven. | **Fix**: make level stability relative to the rise or to the measured wander, not 6 × the second-difference σ. Otherwise document it as a limitation with this evidence. |
| 3a | **Blocking** (incorrect Verified) | **Verified row covering two switches.** Pair +30 then +150 W, 3 cycles apart, base 900 W, 0.4 % wander plus white noise: one row "Verified +179.1 W". | Merged-switch flags (`several_in_transition`/`merged_neighbour`, `events.py:536-568, 809-811`) are not raised once noise hides the 30 W edge. NMS merge at `jumps.py` `significant_jumps`. | 1 of 27 gap-3 runs with this noise; 0 of 54 in clean/white noise | No | **Fix.** Any onset whose \|K\| differs from the settled change by more than the tolerance at < 5 cycles must not be Verified. |
| 3b | Major (incorrect Verified) | **Verified ΔP outside 3 W / 10 %.** −40 W reported as −45.9 W and −120 W as −135.8 W, on a 0.6 W/cycle ramp, base 1500/3000 W, 0.4 % wander. | The Verified test compares K with the windowed change D_s (`events.py:749-750`). Over the window distance, the base wander adds 6–16 W to both, and the ramp-bias test (`events.py:756-764`) measures σ with the second-difference statistic, which ignores the wander. | 2 of 12 Verified in RAMPJ; 0 of 268 Verified in white/clean grids | No | **Fix or document.** ΔP should be K when the slow wander over the window distance is comparable to the tolerance. |
| 3c | Minor (incorrect Verified, marginal) | **Clean 30 W step 0.3 s after a 0.2 W/cycle ramp starts (base 300 W):** Verified ±33.2 W (error 3.2 W against a 3.0 W limit). | The slope window (`events.py:757-760`) spans the flat stretch before the ramp onset, so the ramp bias is under-estimated. | 2/244 Verified in the H1 battery | No | **Document**, or limit the slope window to the most recent linear stretch. |
| 4 | Major | **Detection floor raised by cycle-length alternation.** 40 W step on a 3000 W base at 50.03 Hz (599/600-sample cycles), white noise: global σ = 5.0 W, so min ΔP = 40 W and the step is lost or flagged "level change below minimum ΔP". At 59.98 Hz σ = 0.6–0.75 W and the step is Verified. | Length normalisation is applied only to jump evidence (`events.py:489`). CUSUM and the global σ use raw P (`cusum.py`; `min_dp` at `events.py:486`), and raw P carries the ±P/N glitches. | 4/4 seeds lost or flagged (`r4_RAMPJ.csv`: 4/40 at 40 W, 3000 W, 50.03 Hz). 24/160 vs 8/160 losses at 50.03 vs 59.98 Hz in RAMPJ. | **Yes, mildly.** In 2200 the raw-P robust sd of differences is 0.944 W, against 0.055 W after normalisation. σ̂ is 0.667 W, so min ΔP is 5.3 W instead of 5.0 W. The effect scales with load. | **Fix**: compute σ̂ and CUSUM on the length-normalised P. |
| 5 | Major | **Rare silent loss of a large switch in a CUSUM cluster.** Steep ramp (±1.2 W/cycle) where CUSUM re-alarms every 12–15 cycles (one cluster), a big step (−150 / −435 W) whose own candidate window misses it by about 1 cycle, and a later candidate in the same cluster that has its own jump. Result: no row, and every candidate is "Rejected … within transition". | `events.py:590-598`: only candidates with their own jump are kept. `events.py:610-612`: the search starts at the first kept candidate, so jumps before it in the cluster are never searched or injected. | 1/538 significant jumps in random scenes (`jump_vanish_out.txt`, −435 W); 1/540 targeted (`cluster_loss_two_out.txt`); 0/540 with a single step (`cluster_loss_out.txt`) | No | **Fix**: search jumps from the first candidate of the cluster, not the first kept one. |
| 6 | Minor | **False rows from strong slow load wander** (0.8 % of base, τ 0.4 s, at 1500/3000 W): no-switch runs give ±18…±44 W Uncertain rows. | Per-cycle innovations of the wander reach 8σ locally | 25 Uncertain rows in 81 SLOWN runs, all at the strongest level; 0 Verified | No (real wander is far smaller) | Document |
| 7 | Minor | **Wrong-direction Uncertain rows**, all under load wander, at 15–30 W or in soft rises: e.g. a −15 W step on a 2 W/cycle ramp listed as +35.6 W. | Wander and ramp contaminate the windowed ΔP and K | 1/320 RAMPJ; 2/450 soft | No | Document |
| 8 | Minor | **15 W switches on steep ramps over large bases** are lost (documented floor) | Local-σ significance (`events.py:492-495`) | 28/80 at 15 W; 4/80 at 40 W (finding 4); 0/160 at ≥ 120 W | No | Documented (`events.py:182-183`) |
| 9 | Minor | **2000 @ 4.507 s:** +14.79 W "switch inside transition" during a smooth run-up decay. The per-cycle P shows no step, so it is probably an artefact. | Run-up curvature passes the jump tests | 1 row (Uncertain) | Yes | Documented (`events.py:172-174`) |

## 3. Round 3 F1–F4, before → after (my round-3 evidence rerun on round 4, `regress/`)

| Item | Round 3 | Round 4 |
|---|---|---|
| F1: `ramp_jump` (15/−200/−50 W steps on ramps) | 0/3 listed | 3/3 listed (Uncertain "background ramp", ΔP = K exact) |
| F1: r3grid H1p (288 runs) | 35 lost | 6 lost (15 W ×4; 25/50 W ×2 found 2.4–2.8 cycles early) |
| F1: `h1_base` (slope 0.5, bases 300–1500) | 2/128 lost | 0/128 |
| F2: r3grid SOFT (108) | 67 found, 2 wrong direction | 100 found, 0 wrong direction |
| F3: `verified_bias` (25 W on a 0.3 W/cycle ramp, base 800) | 10/14 Verified at +29.4…+30.7 W | 0 Verified; Uncertain "background ramp", ΔP 25.0–27.1 |
| F4: `pair_eq` (equal pairs at 5–9 cycles) | Doubled ΔP and phantom row at 7 cycles; silent merge at 6 | 20/20 split exactly, both Uncertain |
| r3grid bad Verified / Verified extras | 2 / 0 | 0 / 0 |

## 4. Independent grid (new parameters; `r4grid.py` → `r4_*.csv`, `r4grid_summary.txt`)

**Generator.** This differs from my round-3 grid and from the engineer's `p2_indep`:
- 120/240 V; 59.98, 50.03 or 60.00 Hz (non-integer samples per cycle); random phase; partial-Q loads.
- Noise types: white; AR(1) base-load wander (0.1–0.8 %, τ 0.4 s); 2.3 + 0.7 Hz modulation.

| Family | Runs | Result |
|---|---|---|
| e. RAMPJ: steps 15/40/120/500 W on ±0.3…2.0 W/cycle ramps, bases 50–3000 W, 50/60 Hz | 320 | 288 found. Lost: 28 at 15 W, 4 at 40 W (finding 4), 0 at ≥ 120 W. 2 Verified ΔP errors (3b); 1 wrong-direction Uncertain row. |
| b. HOLD: ±30/100/400 W switch, then a step (±25 %), a 0.8 s ramp, an exponential or nothing, 0.1–0.5 s later | 240 | 336/336 switches found, none lost. 0 bad Verified out of 232. The 0.33 s hold rule un-verifies only when another change starts ≤ 0.2 s later: 0/24 Verified for steps at 0.1/0.2 s; 24/24 at 0.33/0.5 s; 16/24 at 0.1 s for ramp or exponential. Isolated switches: 48/48 Verified. |
| c. PAIR: 30+150, 150+30, 200−60, −60+200, 500−500, 80−80, −300+100, 250+250, −120−40; 3–10 cycles; 3 noise types | 189 | Gaps 5–10: 0 lost, no doubling, 1 extra Uncertain row. Gaps 3–4: 39 second switches merged (documented), 3 net rows opposite to the first edge (flagged). 1 Verified covering two switches (3a). |
| d. SLOWN: wander / modulation with no switch, +40 or −150 W | 81 | 53/54 switches found; 0 bad Verified out of 24. 25 false Uncertain rows at the strongest level (finding 6). |
| f. SOFT + SOFT2: bases 1200/2500/3500 W, 0.12–0.5 s, 30/150/600 W, ON and OFF, 3 shapes | 450 | **White noise: 221/225 = 98.2 % (ON 133/135, OFF 88/90). With wander: 9/225 = 4 % (finding 2). Overall 230/450 = 51 %.** 0 Verified; 2 wrong direction (wander only). |
| Jump-disappearance search (`jump_vanish.py`, 240 random scenes) | 538 significant jumps | 1 large jump with no row (finding 5); 2 noise-limit jumps correctly "Rejected: jump without CUSUM alarm". |

**Verified rows across all my grids and batteries:** about 545. Rows with |ΔP error| > max(3 W, 10 %), the wrong sign, or more than one switch: 5.
- 1 covering two switches (3a).
- 2 with ΔP errors of 13–15 % under wander (3b).
- 2 marginal at 3.2 W (3c).

## 5. Owner-decision checks

1. **Cancelling pairs: NOT MET** (finding 1).
   - At gap 3 the single row is Uncertain, and "cancelling switches" appears only as one of three alternatives.
   - The row's Event and ΔP/ΔQ/ΔIrms are those of a full genuine edge, so it could be read as a normal appliance signature.
   - At gap 4 there are two normal-looking rows.
2. **1877 timestamp: ACCEPTED.** The OFF moved from 5.6603 s to 5.6770 s with ΔP −48.61 → −48.60, still Verified. It is caused by the length normalisation (with normalisation disabled it returns to 5.6603 s).
3. **85–90 % target:**
   - Met for white-noise soft starts (98.2 %) and for switches ≥ 40 W on ramps at 60 Hz.
   - Not met in two systematic regions: soft starts under wander (4 %), and ≥ 40 W switches on large 50.03 Hz loads (finding 4).
   - Incorrect Verified events exist (finding 3).

## 6. Cycle-length correction on real recordings (`real_r4_out.txt`, `real_events_*.csv`)

- **N per cycle:** 500/501 in 1877 (431/168), 1878, 2200 (413/186) and 2452; 499/500/501 in 2000.
- **Assumption that the extra sample sits at v ≈ 0: valid.** At the window boundary sample, |v| is a median 1.0–1.3 % of peak, with a maximum of 2.1 %.
- **Effect:** the robust sd of per-cycle ΔP falls from 0.944 to 0.055 W (2200), 0.061 → 0.044 (1877) and 0.042 → 0.032 (1878).
- **Rerun with normalisation disabled:** the only differences are the 1877 OFF time (5.677 → 5.6603 s; ΔP −48.60 → −48.61) and the 2000 split values (46.39 / 14.79 → 44.31 / 16.87). No other real Verified ΔP changes.
- The correction is not applied to σ̂ or CUSUM (finding 4).

## 7. Regression (Round 1–3 failures)

- **H1 (720 runs):** 0 lost or wrong; 244 Verified (2 marginal, 3c).
- **M3:** main row never Verified. Second switch lost 22/60, flagged "transient" (documented; same as round 3).
- **M4:** OFF found 27/27 both during and after the tail.
- **3-cycle pairs:** one Uncertain row, never Verified.
- **Oscillations:**
  - Wobble at 0.8/1.6/2.0 s: 0 listings. The 1.2 s rows are the genuine end step created by my gate.
  - Triangle/AM oscillations: 0 rows. Exponentials: Uncertain only.
- **10 W soft start (base 200):** 12/20 listed. 50/300 W: 40/40.
- **Ramps of 0.6–2 s and drift:** 0 rows.
- **Verdict:** no Round 1–3 failure returns.

## 8. pytest (live code, `-p no:cacheprovider`, `pytest_r4.txt`)

- `tests/phase2`: **733 passed in 84.62s**
- Full default suite: **798 passed, 9 deselected in 99.55s**
- `test_p2_round4.py` on the round-3 snapshot: **23 failed, 144 passed**. This matches the engineer's claim (`r4tests_on_r3code.txt`).

## 9. Leakage: PASS

- I ran `disaggregate()` on the 5 recordings with `h5py.File`, `pd.read_excel`/`read_csv`/`read_hdf`, `openpyxl.load_workbook`, `np.load` and `np.fromfile` set to raise. There were no read-mode opens (writes only), and the inputs were unchanged afterwards.
- The forbidden-token test passes. A grep of `src/phase2` finds only docstrings and comments.
- The loader is bit-exact against the Phase 1 `NILMDataset`; fs = 30000. Recordings 1876 and 2453 are rejected.

## 10. Excel: PASS

- My regenerated workbooks are cell-identical to `reports/phase2/recording_*.xlsx` (5/5).
- Sheets: `Input Summary` and `Appliance Events`; same 7 columns; all IDs `Unassigned`.
- ON/OFF = sign(ΔP); no Rejected rows listed; counts consistent.

## 11. Real recordings (regression only)

I compared round 4 against the round-3 snapshot code on the same data (`real_events_r3.csv` vs `real_events_r4.csv`). Listed rows go from 24 to 23; Verified stays at 18, and all 18 are unchanged apart from the accepted 1877 change. Changes:

- **1877:** the OFF timing change accepted by the owner.
- **2000 @ 4.374 s:** ΔP 63.25 → 46.39 (still Uncertain; split).
- **2000 @ 4.507 s:** 16.87 → 14.79 (Uncertain).
- **2000 @ 4.691 s:** row removed.

The 2000 net change (46.39 + 14.79 = 61.18) equals round 2's single value. These changes match the engineer's `real_recordings_r3_vs_r4.csv`.

## 12. Integrity and manifests: PASS

- Master `datasets/processed/nilm_master.h5` SHA-256 = 4e2c4e1f8e5c2d553644318c29a8f177e00d79e4b5390e1b2c876c706494d7bd. It matches at the start and at the end.
- No file in `src/nilm_data`, `scripts`, `datasets`, top-level `tests`, the `reports` root, `pyproject.toml` or `.claude/DATASET_SPECIFICATION.md` is newer than 2026-12-23 04:10.
- `MANIFEST_round4.sha256`: 76/76 OK. `MANIFEST_round3.sha256`: 49/49 OK.
- The live `src/phase2` and `tests/phase2` are byte-identical to `round4/code_snapshot_round4_as_tested`.

## 13. Essential evidence files (in `scratchpad\audit_r4\`)

- **Grid:**
  - `r4grid.py`, `r4sum.py`, `r4grid_summary.txt`
  - `r4_HOLD.csv`, `r4_PAIR.csv`, `r4_RAMPJ.csv`, `r4_SLOWN.csv`, `r4_SOFT.csv`, `r4_SOFT2.csv`
- **Finding evidence:**
  - `cancel_pair.py` + `cancel_pair_out.txt`
  - `jump_vanish.py` + `jump_vanish_out.txt`
  - `cluster_loss.py` + `cluster_loss_out.txt`, `cluster_loss_two_out.txt`
  - `real_wander.py` + `real_wander_out.txt`
- **Real recordings:** `real_r4.py`, `real_r4_out.txt`, `real_events_r3.csv`, `real_events_r4.csv`, `real_events_r4nonorm.csv`
- **Tests:** `pytest_r4.txt`, `r4tests_on_r3code.txt`
- **`regress\`:** round-3/Audit-3 scripts and summaries rerun on round 4 (`*_summary.txt`, `r3grid.csv`, `ramp_jump_out.txt`, `verified_bias_out.txt`, `pair_eq_out.txt`, `h1_base_out.txt`).
- **Removed:** debug scripts, intermediate xlsx, verbose logs, and the temporary round-3 code copy (the original is in `audit_evidence/round3`).
