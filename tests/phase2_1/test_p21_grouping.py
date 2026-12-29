"""Phase 2.1 grouping on SYNTHETIC event tables and waveforms (not real dataset results)."""

import ast
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import phase2_1
from phase2.disaggregation import disaggregate
from phase2_1.grouping import (HIGH, INPUT_COLUMNS, MEDIUM, UNASSIGNED, GroupingConfig, appliance_groups, group_events,
                               status_reasons)

V = "Verified"
TRANSIENT = "Uncertain: transient after switch (inrush or another switch; ΔP = settled change); unsteady post-window"


def ev(t, p, q=0.0, status=V, i=None):
    return dict(time_s=float(t), event="ON" if p > 0 else "OFF", dp_w=float(p), dq_var=float(q),
                dirms_a=float(p / 120 if i is None else i), status=status)


def ids(*events, config=None):
    return group_events(pd.DataFrame(events), config)["appliance_id"].tolist()


U = UNASSIGNED


def test_single_pair_is_one_high_confidence_group():
    out = group_events(pd.DataFrame([ev(1, 100, 10), ev(5, -98, -10)]))
    assert out["appliance_id"].tolist() == ["App1", "App1"]
    assert out["confidence"].tolist() == [HIGH, HIGH]


def test_distinct_appliances_nested_and_numbered_by_first_appearance():
    assert ids(ev(1, 500), ev(2, 60, 14), ev(3, -58, -13), ev(4, 60, -14), ev(5, -495), ev(6, -61, 14)) == [
        "App1", "App2", "App2", "App3", "App1", "App3"]


def test_repeated_switching_keeps_one_id_despite_variation():
    out = group_events(pd.DataFrame([ev(1, 100), ev(2, -95), ev(3, 106), ev(4, -92), ev(5, 97), ev(6, -99)]))
    assert out["appliance_id"].tolist() == ["App1"] * 6
    assert out["event"].tolist() == ["ON", "OFF"] * 3


def test_repeated_switching_inside_another_appliance():
    assert ids(ev(1, 500), ev(2, 60), ev(3, -60), ev(4, 61), ev(5, -500), ev(6, -59)) == [
        "App1", "App2", "App2", "App2", "App1", "App2"]


@pytest.mark.parametrize("offs", [(-100, -101), (-101, -100)])
def test_overlapping_lookalikes_stay_unassigned(offs):
    out = group_events(pd.DataFrame([ev(1, 100), ev(2, 101), ev(3, offs[0]), ev(4, offs[1])]))
    assert out["appliance_id"].tolist() == [U] * 4
    assert out["decision"].str.startswith("Ambiguous").all()


def test_similar_power_is_separated_by_reactive_power():
    assert ids(ev(1, 60, 14), ev(2, 60, -8), ev(3, -60, -14), ev(4, -60, 8)) == ["App1", "App2", "App1", "App2"]


def test_same_power_but_contradicting_q_or_irms_is_not_a_match():
    assert ids(ev(1, 60, 14), ev(2, -60, 8)) == [U, U]
    assert ids(ev(1, 60, i=0.5), ev(2, -60, i=-0.9)) == [U, U]


def test_sequential_pairs_with_different_signatures_get_different_ids():
    # Same ON signature, clearly different OFF: like is compared with like
    assert ids(ev(1, 51, 12), ev(2, -48, -11), ev(3, 45, 7), ev(4, -42, -3)) == ["App1", "App1", "App2", "App2"]


@pytest.mark.parametrize("on, off, same", [
    (100, 80, True), (100, 79.9, False),  # 20 %
    (10, 7, True), (10, 6.9, False),  # 3 W minimum
])
def test_dp_tolerance_boundaries(on, off, same):
    assert ids(ev(1, on), ev(2, -off)) == (["App1"] * 2 if same else [U, U])


@pytest.mark.parametrize("p, dq, same", [(20, 2.9, True), (20, 3.1, False), (400, 39.9, True), (400, 41, False)])
def test_dq_tolerance_boundaries(p, dq, same):
    assert ids(ev(1, p, 0), ev(2, -p, -dq)) == (["App1"] * 2 if same else [U, U])


def test_thresholds_are_configurable():
    assert ids(ev(1, 100), ev(2, -75), config=GroupingConfig(dp_tol_rel=0.3)) == ["App1", "App1"]


def test_air_conditioner_like_mismatch_is_not_paired_by_elimination():
    out = group_events(pd.DataFrame([ev(1.358, 51.5, 12.1), ev(2.942, 67.9, 16.7), ev(5.677, -48.6, -11.6), ev(7.111, -43.7, 1.0)]))
    assert out["appliance_id"].tolist() == ["App1", U, "App1", U]
    assert out["decision"][3].startswith("No match: closest ON")


def test_near_rival_blocks_and_clearly_worse_rival_does_not():
    assert ids(ev(1, 100), ev(2, 105), ev(3, -100)) == [U] * 3
    assert ids(ev(1, 100), ev(2, 116), ev(3, -100)) == ["App1", U, "App1"]
    # a rival just outside the tolerance is still nearly as good as a poor match
    assert ids(ev(1, 100), ev(2, 110), ev(3, -84)) == [U] * 3


def test_uncertain_with_meaningful_signature_is_capped_at_medium():
    out = group_events(pd.DataFrame([ev(1, 480, status=TRANSIENT), ev(2, -480), ev(3, 60), ev(4, -60)]))
    assert out["appliance_id"].tolist() == ["App1", "App1", "App2", "App2"]
    assert out["confidence"].tolist() == [MEDIUM, MEDIUM, HIGH, HIGH]
    assert [(a, c) for a, c, _ in appliance_groups(out)] == [("App1", MEDIUM), ("App2", HIGH)]


@pytest.mark.parametrize("reason", [
    "possible cancelling ON/OFF pair (not an appliance signature; ΔP = net change) (excursion about 60 W)",
    "2 overlapping candidates merged", "transient after switch (x; y); contains another switch during settling (split)",
    "switch inside transition of previous candidate", "closely spaced switches (ΔP from jump)",
    "closely spaced opposite switches (first ΔP from its jump, second ΔP = net change minus the first)",
    "possible multiple switches within the transition", "next candidate too close", "ΔP from jump",
    "level change below minimum ΔP (spike, cancelling switches, or a jump at the noise limit)",
    "post-switch level not sustained (x)", "some future reason",
])
def test_unreliable_or_unknown_status_is_never_assigned(reason):
    out = group_events(pd.DataFrame([ev(1, 60), ev(2, -60, status=f"Uncertain: {reason}")]))
    assert out["appliance_id"].tolist() == [U, U]
    assert out["decision"][1].startswith("Unreliable signature")
    assert "unreliable" in out["decision"][0]


def test_unreliable_lookalike_still_blocks_a_guess():
    assert ids(ev(1, 60), ev(2, 60, status="Uncertain: ΔP from jump"), ev(3, -60)) == [U] * 3


def test_status_reasons_ignore_nested_detail_and_numbers():
    assert status_reasons("Uncertain: soft transition over 12 cycles; near boundary (a (b; c) d)") == [
        "soft transition over N cycles", "near boundary"]


def test_missing_transitions():
    assert ids(ev(1, 60)) == [U]
    assert ids(ev(1, -60), ev(2, 60)) == [U, U]  # OFF before ON is not a pair
    # leading OFF and trailing ON of an established group join it with Medium confidence
    out = group_events(pd.DataFrame([ev(1, -60), ev(2, 60), ev(3, -60), ev(4, 60)]))
    assert out["appliance_id"].tolist() == ["App1"] * 4
    assert out["confidence"].tolist() == [MEDIUM, HIGH, HIGH, MEDIUM]


def test_missing_off_in_the_middle_is_not_guessed():
    out = group_events(pd.DataFrame([ev(1, 60), ev(2, -60), ev(3, 60), ev(4, 60), ev(5, -60)]))
    assert out["appliance_id"].tolist() == ["App1", "App1", U, U, U]
    assert ids(ev(1, 60), ev(2, -60), ev(3, 60), ev(4, 61)) == ["App1", "App1", U, U]


def test_missing_dq_is_skipped_and_caps_confidence():
    out = group_events(pd.DataFrame([ev(1, 60, np.nan), ev(2, -60, np.nan)]))
    assert out["appliance_id"].tolist() == ["App1", "App1"]
    assert out["confidence"].tolist() == [MEDIUM, MEDIUM]


def test_empty_and_rejected_only_tables():
    table = pd.DataFrame([ev(1, 60, status="Rejected: gradual change")])
    assert len(group_events(table)) == 0
    assert len(group_events(table.iloc[:0])) == 0


def random_table(seed):
    rng = np.random.default_rng(seed)
    powers = rng.choice([15, 40, 50, 60, 70, 370, 480, 520], 12) * rng.normal(1, 0.06, 12) * rng.choice([-1, 1], 12)
    status = rng.choice([V, V, TRANSIENT, "Uncertain: ΔP from jump"], 12)
    return pd.DataFrame([ev(t, p, p * rng.choice([-0.12, 0.05, 0.24]), s)
                         for t, p, s in zip(np.sort(rng.uniform(0, 20, 12)), powers, status)])


@pytest.mark.parametrize("seed", range(40))
def test_invariants_on_random_tables(seed):
    table = random_table(seed)
    before = table.copy(deep=True)
    out = group_events(table)
    pd.testing.assert_frame_equal(table, before, check_exact=True)
    pd.testing.assert_frame_equal(out[list(table.columns)], before, check_exact=True)  # measurements unchanged
    pd.testing.assert_frame_equal(out, group_events(table))  # deterministic
    pd.testing.assert_frame_equal(out, group_events(table.sample(frac=1, random_state=seed)))  # row order irrelevant
    assert (out["decision"] != "").all()
    assert out.loc[out["confidence"] == HIGH, "status"].eq(V).all()
    groups = appliance_groups(out)
    assert [a for a, _, _ in groups] == [f"App{k + 1}" for k in range(len(groups))]
    for _, _, rows in groups:
        kinds = rows["event"].tolist()
        assert all(a != b for a, b in zip(kinds, kinds[1:]))
        assert "ON" in kinds and "OFF" in kinds[kinds.index("ON"):]


def test_labels_in_the_table_have_no_effect():
    table = random_table(3)
    plain = group_events(table)
    for labels in (["Fan"] * 12, [f"L{k}" for k in range(12)]):
        out = group_events(table.assign(label=labels, gt_appliance=labels, appliance_id=labels))
        for column in ("appliance_id", "confidence", "decision"):
            assert out[column].tolist() == plain[column].tolist()
    assert group_events(table[INPUT_COLUMNS])["appliance_id"].tolist() == plain["appliance_id"].tolist()


def test_grouping_package_imports_no_ground_truth_code():
    allowed = {"phase2.events", "phase2.dataset_loader", "phase2.disaggregation"}
    for path in Path(phase2_1.__file__).parent.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else (
                [node.module or ""] if isinstance(node, ast.ImportFrom) and node.level == 0 else [])
            for name in names:
                assert not name.startswith(("phase2", "nilm_data")) or name in allowed, f"{path.name}: {name}"
                assert name != "h5py"


def test_synthetic_waveform_through_the_real_detector(tmp_path):
    fs, f0 = 30000.0, 60.0
    t = np.arange(int(12 * fs)) / fs
    level = np.full(t.size, 20.0)
    for start, stop, power in ((2, 4, 100.0), (6, 8, 100.0), (3, 10, 400.0)):
        level[(t >= start) & (t < stop)] += power
    v = 120 * np.sqrt(2) * np.sin(2 * np.pi * f0 * t)
    i = level / 120 * np.sqrt(2) * np.sin(2 * np.pi * f0 * t) + np.random.default_rng(0).normal(0, 0.005, t.size)
    out = group_events(disaggregate(v, i, fs, tmp_path / "d.xlsx")["events"])
    assert out["event"].tolist() == ["ON", "ON", "OFF", "ON", "OFF", "OFF"]
    assert out["appliance_id"].tolist() == ["App1", "App2", "App1", "App1", "App1", "App2"]


JUMP = "Uncertain: ΔP from jump"


def lookalikes(pattern):
    """Events of 100 W at 1 s intervals: '+' ON, '-' OFF; 'p' / 'm' the same with an unreliable status."""
    return [ev(t, 100 if c in "+p" else -100, status=JUMP if c in "pm" else V) for t, c in enumerate(pattern, 1)]


@pytest.mark.parametrize("pattern", ["++-+-+--", "p+-+-+-m", "++-+-+-", "+-+-+--"])
def test_cycles_inside_an_overlap_are_not_a_repetition(pattern):
    assert ids(*lookalikes(pattern)) == [U] * len(pattern)


@pytest.mark.parametrize("pattern, expected", [
    ("+-p+", ["App1", "App1", U, U]), ("+-++-+", ["App1", "App1", U, U, U, U]), ("m-+-", [U, U, "App1", "App1"]),
    ("+-m+", [U, U, U, U]), ("-+-+-+", ["App1"] * 6),
])
def test_leftover_does_not_join_when_a_lookalike_competes(pattern, expected):
    assert ids(*lookalikes(pattern)) == expected


def test_leftover_with_a_looser_lookalike_still_on_does_not_join():
    assert ids(ev(1, 100), ev(2, -100), ev(3, 118), ev(4, 101)) == ["App1", "App1", U, U]


@pytest.mark.parametrize("seed", range(200))
def test_two_identical_appliances_are_never_cross_paired(seed):
    rng = np.random.default_rng(seed)
    events = []
    for appliance in "AB":
        times = np.sort(rng.uniform(0, 20, 2 * rng.integers(1, 5)))
        events += [dict(ev(t, (100 if k % 2 == 0 else -100) * rng.normal(1, 0.01)), truth=(appliance, k // 2))
                   for k, t in enumerate(times)]
    out = group_events(pd.DataFrame(events))
    for _, _, rows in appliance_groups(out):
        truth, kinds = rows["truth"].tolist(), rows["event"].tolist()
        assert all(truth[k] == truth[k + 1] for k in range(len(kinds) - 1) if kinds[k] == "ON")


def test_reason_names_a_contradicting_irms():
    out = group_events(pd.DataFrame([ev(1, 60, i=0.5), ev(2, -60, i=-0.9)]))
    assert "ΔIrms by 0.40 A" in out["decision"][0]
