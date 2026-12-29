import ast
import hashlib
import json
from functools import partial
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import sklearn

from phase2_1.grouping import UNASSIGNED, group_events
from phase3 import group_identification as gi, models, unknown
from phase3.group_identification import ONE, TWO, UNCERTAIN, GroupIdentifier, decide_group, stand_in_weights, stand_ins
from phase3.models import CategoryModel, multi_house_categories
from phase3.signatures import FEATURES, Signature
from phase3.training_data import REPORTS_DIR, load_table, training_rows
from phase3.unknown import UNKNOWN
from phase3_eval import evaluate_group_rule as ev
from phase3_eval.evaluate_unknown import split
from test_p3_unknown import GROUPS, PARAMS, Serial, assert_disjoint, full_table, shrink

pytestmark = pytest.mark.filterwarnings("ignore:The least populated class:UserWarning")
CLASSES = np.array(["Fan", "Fridge", "Heater"])
LIMITS = {ONE: 0.5, TWO: 0.4}
FAN, FRIDGE, HEATER = [.8, .1, .1], [.1, .8, .1], [.1, .1, .8]


def decide(scores, directions, limits=LIMITS):
    return decide_group(np.array(scores, dtype=float).reshape(-1, 3), directions, CLASSES, limits)


# --- decision rule ---------------------------------------------------------------------------------------------

@pytest.mark.parametrize("direction, other", [("ON", "off"), ("OFF", "on")])
@pytest.mark.parametrize("n", [1, 3])
def test_one_direction_only(direction, other, n):
    out = decide([FAN] * n, [direction] * n)
    assert (out["decision"], out["reason"], out["one_direction_only"]) == ("Fan", gi.ONE_ONLY, True)
    assert out["threshold"] == LIMITS[ONE] and out["directions_agree"] is None
    assert (out[f"{direction.lower()}_category"], out[f"{direction.lower()}_score"]) == ("Fan", .8)
    assert out[f"{other}_category"] is None and np.isnan(out[f"{other}_score"])  # nothing is filled in


def test_agreeing_directions():
    out = decide([FAN, [.6, .3, .1]], ["ON", "OFF"])
    assert (out["decision"], out["reason"], out["directions_agree"], out["one_direction_only"]) == ("Fan", gi.AGREE, True, False)
    assert (out["group_score"], out["on_score"], out["off_score"], out["threshold"]) == (.7, .8, .6, LIMITS[TWO])


@pytest.mark.parametrize("on, off", [(FAN, HEATER), ([1., 0, 0], [.45, .55, 0]), ([.5, .49, .01], [.49, .5, .01]), ([.34, .33, .33], [.33, .34, .33])])
def test_conflict_is_never_accepted_even_when_the_score_passes(on, off):
    out = decide([on, off], ["ON", "OFF"], {ONE: 0.0, TWO: 0.0})
    assert out["group_score"] >= out["threshold"]
    assert (out["decision"], out["reason"], out["directions_agree"]) == (UNCERTAIN, gi.CONFLICT, False)
    assert (out["on_category"], out["off_category"]) == (CLASSES[np.argmax(on)], CLASSES[np.argmax(off)])  # both candidates kept
    assert (out["on_score"], out["off_score"]) == (max(on), max(off))


def test_insufficient_evidence_comes_before_conflict():
    out = decide([[.5, .4, .1], [.1, .5, .4]], ["ON", "OFF"], {ONE: 0., TWO: .46})
    assert (out["decision"], out["reason"], out["directions_agree"], out["group_score"]) == (UNKNOWN, gi.INSUFFICIENT, False, .45)
    assert (out["on_category"], out["off_category"]) == ("Fan", "Fridge")


def test_directions_have_equal_weight():
    """Four ON signatures for Fan do not outvote one OFF signature."""
    out = decide([FAN] * 4 + [[.4, .6, 0]], ["ON"] * 4 + ["OFF"])
    assert out["group_score"] == .6 and out["decision"] == UNCERTAIN  # a plain mean over the five would be 0.72
    out = decide([[.9, .1, 0], [.5, .5, 0], [.6, .4, 0]], ["ON", "OFF", "ON"])
    assert (out["on_score"], out["off_score"], out["group_score"], out["decision"]) == (.75, .5, .625, "Fan")


def test_event_order_does_not_matter():
    rng = np.random.default_rng(0)
    for _ in range(50):
        n = rng.integers(1, 8)
        scores, directions = rng.dirichlet([1, 1, 1], n), rng.choice(["ON", "OFF"], n)
        order = rng.permutation(n)
        assert repr(decide(scores, directions)) == repr(decide(scores[order], directions[order]))


def test_rule_against_a_plain_reimplementation():
    rng, seen = np.random.default_rng(1), set()
    for _ in range(500):
        n = rng.integers(0, 6)
        scores, directions = rng.dirichlet([.7] * 3, n), rng.choice(["ON", "OFF"], n).tolist()
        means = [np.mean([s for s, d in zip(scores, directions) if d == side], axis=0) for side in ("ON", "OFF") if side in directions]
        if not means:
            expected = UNKNOWN
        elif max(sum(means) / len(means)) < (LIMITS[TWO] if len(means) == 2 else LIMITS[ONE]):
            expected = UNKNOWN
        else:
            tops = {CLASSES[m.argmax()] for m in means}
            expected = tops.pop() if len(tops) == 1 else UNCERTAIN
        assert decide(scores, directions)["decision"] == expected
        seen.add(expected)
    assert seen == {UNKNOWN, UNCERTAIN, *CLASSES}


def test_no_usable_signature():
    out = decide([], [])
    assert (out["decision"], out["reason"], out["one_direction_only"], out["directions_agree"]) == (UNKNOWN, gi.NO_EVIDENCE, False, None)
    assert np.isnan(out["group_score"]) and out["on_category"] is None and out["off_category"] is None


@pytest.mark.parametrize("scores, directions, key", [([FAN], ["ON"], ONE), ([FAN, FAN], ["ON", "OFF"], TWO)])
def test_threshold_boundary_and_separate_thresholds(scores, directions, key):
    other = {ONE: TWO, TWO: ONE}[key]
    assert decide(scores, directions, {key: .8, other: 2.})["decision"] == "Fan"  # equality accepts, the other threshold is not used
    assert decide(scores, directions, {key: .8 + 1e-6, other: 0.})["decision"] == UNKNOWN


def test_floating_point_noise_does_not_decide():
    third = decide([[1 / 3, 2 / 3, 0], [1 / 3, 2 / 3, 0], [1 / 3 + 1e-15, 2 / 3 - 1e-15, 0]], ["ON"] * 3, {ONE: round(2 / 3, 9), TWO: 0})
    assert third["decision"] == "Fridge"


@pytest.mark.parametrize("directions", [["on"], ["ON", "OFF"], [None]])
def test_bad_directions_are_refused(directions):
    with pytest.raises(ValueError, match="direction"):
        decide([FAN], directions)


# --- groups of Phase 2.1 ---------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def frozen(tmp_path_factory):
    folder = tmp_path_factory.mktemp("frozen")
    table = folder / "table.csv"
    full_table().to_csv(table, index=False)
    with pytest.MonkeyPatch.context() as m:
        shrink(m)
        m.setattr(gi, "CategoryModel", partial(CategoryModel, trees=8))
        for module, name, path in ((unknown, "SETTINGS_PATH", folder / "cp4.json"), (unknown, "TABLE_PATH", table),
                                   (gi, "SETTINGS_PATH", folder / "cp4.json"), (gi, "TABLE_PATH", table), (gi, "GROUP_SETTINGS_PATH", folder / "groups.json")):
            m.setattr(module, name, path)
        unknown.main()
        before = (folder / "cp4.json").read_bytes()
        gi.main()
        assert (folder / "cp4.json").read_bytes() == before
        written = (folder / "groups.json").read_bytes()
        with pytest.raises(FileExistsError):
            gi.main()
        assert (folder / "groups.json").read_bytes() == written
    return folder / "groups.json", table


def events():
    """Two appliances (App1 switched twice, App2 once) and an event without partner."""
    rows = [(1., "ON", 100.), (2., "ON", 500.), (3., "OFF", -101.), (4., "OFF", -502.), (5., "ON", 99.), (6., "OFF", -100.), (7., "ON", 1500.)]
    table = pd.DataFrame(rows, columns=["time_s", "event", "dp_w"]).assign(dq_var=0., status="Verified", label="SECRET")
    return table.assign(dirms_a=table["dp_w"] / 120)


def signature(category, usable=True, reasons=()):
    rows = full_table().query("category == @category and quality == 'ok'")
    features = {f: float(v) for f, v in rows[FEATURES].mean().items()} if usable else dict.fromkeys(FEATURES, float("nan"))
    return Signature(features, usable, tuple(reasons), None)


@pytest.fixture
def grouped():
    out = group_events(events())
    assert out["appliance_id"].tolist() == ["App1", "App2", "App1", "App2", "App1", "App1", UNASSIGNED]
    return out


def test_groups_ids_and_membership_are_preserved(frozen, grouped):
    signatures = [signature(c) for c in ("Fan", "Heater", "Fan", "Heater", "Fan", "Fan", "Vacuum")]
    before = grouped.copy(deep=True)
    results = GroupIdentifier("A", "rf", *frozen).identify(grouped, signatures)
    pd.testing.assert_frame_equal(grouped, before)
    assert [r.appliance_id for r in results] == ["App1", "App2"]  # one result per group; the Unassigned event has none
    assert [r.evidence["event_no"].tolist() for r in results] == [[1, 3, 5, 6], [2, 4]]
    assert [r.evidence["direction"].tolist() for r in results] == [["ON", "OFF", "ON", "OFF"], ["ON", "OFF"]]
    assert [r.decision for r in results] == ["Fan", "Heater"]
    assert [r.grouping_confidence for r in results] == ["High", "High"]
    assert [(r.usable_signatures, r.unusable_signatures) for r in results] == [(4, 0), (2, 0)]


@pytest.mark.parametrize("missing, kept", [([0, 4], "off"), ([2, 5], "on")])
def test_missing_direction(frozen, grouped, missing, kept):
    signatures = [signature("Fan", k not in missing, [f"why {k}"] if k in missing else []) for k in range(7)]
    result = GroupIdentifier("A", "rf", *frozen).identify(grouped, signatures)[0]
    other = {"on": "off", "off": "on"}[kept]
    assert result.one_direction_only and getattr(result, f"{kept}_category") and getattr(result, f"{other}_category") is None
    assert (result.usable_signatures, result.unusable_signatures) == (2, 2)
    assert result.unusable_reasons == tuple(f"event {k + 1}: why {k}" for k in missing)
    scores = result.evidence.filter(like="score:")
    assert scores.isna().all(axis=1).tolist() == [k in missing for k in (0, 2, 4, 5)]


def test_unusable_signatures_do_not_change_the_decision(frozen, grouped):
    model = GroupIdentifier("A", "rf", *frozen)
    good = [signature("Fan") for _ in range(7)]
    noisy = [signature("Fan", k != 4, ["too short"] if k == 4 else []) for k in range(7)]
    a, b = model.identify(grouped, good)[0], model.identify(grouped, noisy)[0]
    assert (a.decision, a.group_score) == (b.decision, b.group_score) and b.unusable_reasons == ("event 5: too short",)


def test_no_usable_signature_in_a_group(frozen, grouped):
    signatures = [signature("Fan", False, ["weak"]) for _ in range(7)]
    for result in GroupIdentifier("B", "knn", *frozen).identify(grouped, signatures):
        assert (result.decision, result.reason, result.usable_signatures) == (UNKNOWN, gi.NO_EVIDENCE, 0)
        assert len(result.unusable_reasons) == result.unusable_signatures == len(result.evidence)


def test_on_off_conflict_in_a_group(frozen, grouped):
    signatures = [signature(c) for c in ("Fan", "Heater", "Heater", "Heater", "Fan", "Heater", "Fan")]
    model = GroupIdentifier("A", "rf", *frozen)
    model.thresholds = {ONE: 0., TWO: 0.}
    result = model.identify(grouped, signatures)[0]
    assert (result.decision, result.on_category, result.off_category) == (UNCERTAIN, "Fan", "Heater")


def test_classifiers_are_independent(frozen, grouped, monkeypatch):
    signatures = [signature(c) for c in ("Fan", "Heater", "Fan", "Heater", "Fan", "Fan", "Vacuum")]
    settings = json.loads(frozen[0].read_text())["models"]["A"]
    results = {}
    for kind in ("rf", "knn"):
        model = GroupIdentifier("A", kind, *frozen)
        assert model.thresholds == {c: settings[kind]["calibration"][c]["threshold"] for c in (ONE, TWO)}
        results[kind] = model.identify(grouped, signatures)
        rows = training_rows(load_table(frozen[1]), "A")
        reference = CategoryModel(kind, settings[kind]["features"], settings[kind]["params"], rows, trees=8)
        expected = reference.predict_proba(pd.DataFrame([signatures[k].features for k in (0, 2, 4, 5)]))
        np.testing.assert_array_equal(results[kind][0].evidence.filter(like="score:"), expected)
    assert not results["rf"][0].evidence.equals(results["knn"][0].evidence)
    loaded = GroupIdentifier("A", "rf", *frozen)
    monkeypatch.setattr(CategoryModel, "_votes", lambda *a: pytest.fail("KNN used by RF"))
    assert loaded.identify(grouped, signatures)[0].decision == results["rf"][0].decision


def test_labels_in_the_event_table_have_no_effect(frozen, grouped):
    signatures = [signature("Fan") for _ in range(7)]
    model = GroupIdentifier("A", "rf", *frozen)
    results = [model.identify(t, signatures) for t in (grouped, grouped.assign(label="Heater", marker=1), grouped.drop(columns="label"))]
    assert len({repr(r) for r in results}) == 1 and "SECRET" not in repr(results[0]) + results[0][0].evidence.to_string()


def test_module_cannot_reach_aggregate_recordings_or_labels():
    source = Path(gi.__file__).read_text(encoding="utf-8")
    imported = {(n.module or "") for n in ast.walk(ast.parse(source)) if isinstance(n, ast.ImportFrom)}
    imported |= {a.name for n in ast.walk(ast.parse(source)) if isinstance(n, ast.Import) for a in n.names}
    assert not [m for m in imported if "eval" in m or "loader" in m or "nilm_data" in m or m == "phase2_1.run"]
    assert "h5" not in source and "marker" not in source


def test_other_index_values_do_not_change_the_result(frozen, grouped):
    signatures = [signature(c) for c in ("Fan", "Heater", "Fan", "Heater", "Fan", "Fan", "Vacuum")]
    model = GroupIdentifier("A", "rf", *frozen)
    expected = repr(model.identify(grouped, signatures))
    for index in ([6, 5, 4, 3, 2, 1, 0], [10, 20, 30, 40, 50, 60, 70]):
        assert repr(model.identify(grouped.set_axis(index), signatures)) == expected


def test_grouping_confidence_is_the_one_of_phase_2_1(frozen):
    table = events()
    table.loc[1, "status"] = "Uncertain: near boundary"
    results = GroupIdentifier("A", "rf", *frozen).identify(group_events(table), [signature("Fan")] * 7)
    assert [(r.appliance_id, r.grouping_confidence) for r in results] == [("App1", "High"), ("App2", "Medium")]


def test_input_length_and_changed_table_are_refused(frozen, grouped):
    with pytest.raises(ValueError, match="one signature"):
        GroupIdentifier("A", "rf", *frozen).identify(grouped, [signature("Fan")])
    changed = frozen[1].with_name("changed.csv")
    changed.write_bytes(frozen[1].read_bytes() + b"\n")
    with pytest.raises(ValueError, match="training table"):
        GroupIdentifier("A", "rf", frozen[0], changed)


# --- calibration -----------------------------------------------------------------------------------------------

@pytest.fixture
def small(monkeypatch):
    shrink(monkeypatch)
    for module in (gi, ev):
        monkeypatch.setattr(module, "CategoryModel", partial(CategoryModel, trees=8))


def recording_table():
    rows = [(1, "early", "u1", FAN), (1, "late", "u1", FAN), (2, "early", "u1", FAN), (2, "late", "u1", HEATER), (3, "late", "u2", [.45, .3, .25])]
    table = pd.DataFrame([dict(recording_id=r, state=s, inferred_unit_id=u, house="h", category="Fan") for r, s, u, _ in rows])
    return table, np.array([p for *_, p in rows], dtype=float)


def test_stand_ins_follow_the_group_rule():
    table, scores = recording_table()
    groups = stand_ins(table, scores, CLASSES, LIMITS)
    assert groups["configuration"].value_counts().to_dict() == {ONE: 5, TWO: 2}
    two = groups[groups["configuration"] == TWO].set_index("recording_id")
    assert two["decision"].to_dict() == {1: "Fan", 2: UNCERTAIN} and two["group_score"].to_dict() == {1: .8, 2: .45}
    assert two.loc[2, ["on_category", "off_category"]].tolist() == ["Fan", "Heater"]  # early -> ON, late -> OFF
    assert groups[groups["recording_id"] == 3]["decision"].tolist() == [UNKNOWN]
    one = groups[groups["configuration"] == ONE]
    assert stand_in_weights(one).tolist() == [.25, .25, .25, .25, 1.] and stand_in_weights(groups[groups["configuration"] == TWO]).tolist() == [.5, .5]


def test_recordings_are_never_pooled():
    table, scores = recording_table()
    with pytest.raises(ValueError, match="at most one early"):
        stand_ins(table.assign(recording_id=1), scores, CLASSES, LIMITS)


@pytest.mark.parametrize("kind", ["rf", "knn"])
def test_calibration_never_mixes_houses_units_or_recordings(monkeypatch, small, kind):
    fitted = []

    class Recorder(CategoryModel):
        def __init__(self, k, f, p, rows):
            super().__init__(k, f, p, rows, trees=8)
            self.rows = rows

        def predict_proba(self, rows):
            fitted.append((self.rows, rows))
            return super().predict_proba(rows)

    monkeypatch.setattr(gi, "CategoryModel", Recorder)
    rows = training_rows(full_table(), "B")
    params = PARAMS if kind == "rf" else dict(k=3, distance_votes=False, balance=False)
    scores, classes = gi.held_out_scores(kind, "scale_free_i1", params, rows)
    assert len(fitted) == models.INNER_FOLDS
    for train, test in fitted:
        assert_disjoint(train, test, GROUPS)
    assert sorted(i for _, test in fitted for i in test.index) == list(rows.index)
    np.testing.assert_allclose(scores.sum(axis=1), 1)
    for train, test in fitted:
        absent = ~np.isin(classes, train["category"].unique())
        assert (scores[np.ix_(test.index, absent)] == 0).all()


@pytest.mark.parametrize("kind", ["rf", "knn"])
def test_thresholds_meet_the_budget_and_use_known_categories_only(small, kind):
    rows = training_rows(full_table(), "B")
    params = PARAMS if kind == "rf" else dict(k=3, distance_votes=True, balance=False)
    result = gi.calibrate_groups(kind, "scale_free_i1", params, rows)
    scores, classes = gi.held_out_scores(kind, "scale_free_i1", params, rows)
    known = rows["category"].isin(multi_house_categories(rows)).to_numpy()
    assert not known.all()
    for configuration in (ONE, TWO):
        limit = result[configuration]["threshold"]
        g = stand_ins(rows[known], scores[known], classes, {ONE: limit, TWO: limit}).query("configuration == @configuration")
        w = stand_in_weights(g)
        assert w.sum() == pytest.approx(g["inferred_unit_id"].nunique())
        rejected = np.average(g["decision"] == UNKNOWN, weights=w)
        assert rejected == pytest.approx(result[configuration]["unknown_share_unit_weighted"]) and rejected <= .10 + 1e-9
        assert np.average(g["group_score"] <= limit, weights=w) > .10  # the next higher score would break the budget
        assert result[configuration]["uncertain_share"] == pytest.approx((g["decision"] == UNCERTAIN).mean())
        assert result[configuration]["stand_ins"] == len(g)


def test_settings_file(frozen):
    settings = json.loads(frozen[0].read_text())
    cp4 = json.loads(frozen[0].with_name("cp4.json").read_text())
    table = load_table(frozen[1])
    for name in "AB":
        rows, chosen = training_rows(table, name), settings["models"][name]
        assert chosen["rf"]["params"] == cp4["models"][name]["params"] and chosen["knn"]["features"] == cp4["models"][name]["features"]
        assert chosen["knn"]["params"] == models.tune("knn", chosen["knn"]["features"], rows)
        assert chosen["knn"]["calibration"] == gi.calibrate_groups("knn", chosen["knn"]["features"], chosen["knn"]["params"], rows)
    assert settings["scikit_learn"] == sklearn.__version__ and settings["false_rejection_budget"] == .10


@pytest.mark.skipif(not gi.GROUP_SETTINGS_PATH.exists(), reason="settings not frozen yet")
def test_real_group_settings_match_checkpoint_4():
    settings, cp4 = (json.loads(p.read_text(encoding="utf-8")) for p in (gi.GROUP_SETTINGS_PATH, unknown.SETTINGS_PATH))
    assert settings["checkpoint4_settings_sha256"] == hashlib.sha256(unknown.SETTINGS_PATH.read_bytes()).hexdigest()
    assert settings["training_table_sha256"] == hashlib.sha256((REPORTS_DIR / "training_table.csv").read_bytes()).hexdigest()
    for name, chosen in settings["models"].items():
        assert {k: chosen["rf"][k] for k in ("features", "params")} == {k: cp4["models"][name][k] for k in ("features", "params")}
        assert chosen["knn"]["params"] in models.GRIDS["knn"]
        for kind in chosen.values():
            assert all(kind["calibration"][c]["unknown_share_unit_weighted"] <= .10 for c in (ONE, TWO))


# --- evaluation on stand-ins -----------------------------------------------------------------------------------

@pytest.mark.parametrize("kind", ["rf", "knn"])
def test_withheld_category_does_not_influence_thresholds(small, kind):
    task = dict(model="A", kind=kind, test="withheld", withheld="Heater", fold=1)
    table = full_table()
    changed = table.copy()
    heater = table["category"] == "Heater"
    changed.loc[heater, FEATURES] = table.loc[heater, FEATURES] * 3 + 2
    a, b = ev.run(task, table), ev.run(task, changed)
    assert set(a["category"]) == {"Heater"} and not a["known"].any() and "Heater" not in set(a["decision"])
    assert a["threshold"].tolist() == b["threshold"].tolist()
    assert not a["group_score"].equals(b["group_score"])


@pytest.mark.parametrize("frozen_parameters", [False, True])
@pytest.mark.parametrize("task", [dict(test="known", withheld="", fold=2), dict(test="withheld", withheld="Heater", fold=1)])
def test_only_training_rows_are_tuned_calibrated_and_fitted(monkeypatch, small, task, frozen_parameters):
    task, table, seen = dict(task, model="A", kind="knn"), full_table(), []
    params = dict(k=1, distance_votes=False, balance=False)
    train, test = split(task, table)

    def spy(name, position, answer):
        original = getattr(ev, name)
        monkeypatch.setattr(ev, name, lambda *a: seen.append((name, a[position])) or (answer or original(*a)))

    spy("tune", 2, params)
    spy("calibrate_groups", 3, None)
    spy("CategoryModel", 3, None)
    ev.run(task, table, {"A": {"knn": {"params": params}}} if frozen_parameters else None)
    assert [name for name, _ in seen] == ["tune"] * (not frozen_parameters) + ["calibrate_groups", "CategoryModel"]
    for _, rows in seen:
        assert_disjoint(rows, test, GROUPS)
        pd.testing.assert_frame_equal(rows, train.reset_index(drop=True))


def test_frozen_parameters_are_those_of_the_model_and_classifier(monkeypatch, small):
    frozen = {m: {"knn": {"params": dict(k=k, distance_votes=False, balance=False)}, "rf": {"params": PARAMS | {"min_samples_leaf": k}}}
              for m, k in (("A", 1), ("B", 2))}
    used = []
    monkeypatch.setattr(ev, "tune", lambda *a: pytest.fail("tuned"))
    monkeypatch.setattr(ev, "calibrate_groups", lambda kind, features, params, rows: used.append((kind, params)) or gi.calibrate_groups(kind, features, params, rows))
    for m in "AB":
        for kind in ("knn", "rf"):
            ev.run(dict(model=m, kind=kind, test="known", withheld="", fold=2), full_table(), frozen)
            assert used[-1] == (kind, frozen[m][kind]["params"])


@pytest.mark.parametrize("arguments, expected", [([], None), (["--parameters", "tuned"], None), (["--parameters", "frozen"], {"A": "settings"})])
def test_main_selects_the_parameters(monkeypatch, tmp_path, arguments, expected):
    settings, seen = tmp_path / "settings.json", []
    settings.write_text(json.dumps({"models": {"A": "settings"}}))
    row = dict(recording_id=1, inferred_unit_id="u", category="Fan", decision="Fan", configuration=TWO, known=True)
    monkeypatch.setattr(ev, "GROUP_SETTINGS_PATH", settings)
    monkeypatch.setattr(ev, "load_table", lambda path: None)
    monkeypatch.setattr(ev, "experiments", lambda table: [dict(model="A", test="known", withheld="", fold=0)])
    monkeypatch.setattr(ev, "ProcessPoolExecutor", Serial)
    monkeypatch.setattr(ev, "run", lambda task, table, frozen: seen.append(frozen) or pd.DataFrame([row | task]))
    ev.main(["--output-dir", str(tmp_path / "out"), *arguments])
    assert seen == [expected] * len(ev.KINDS)


def test_rates():
    groups = pd.DataFrame(dict(recording_id=[1, 2, 3, 4], inferred_unit_id=["a", "a", "a", "b"], category="Fan", decision=["Fan", "Heater", UNKNOWN, UNCERTAIN]))
    row = ev.rates(groups, ["category"]).iloc[0]
    assert row[ev.OUTCOMES].tolist() == [.25] * 4 and row["accepted_as"] == "Fan 1, Heater 1"
    assert row[[f"{o}_unit_weighted" for o in ev.OUTCOMES]].tolist() == pytest.approx([1 / 6, 1 / 6, 1 / 6, .5])


def test_evaluation_refuses_an_existing_directory(monkeypatch, tmp_path):
    monkeypatch.setattr(ev, "load_table", lambda path: pytest.fail("work started"))
    with pytest.raises(FileExistsError):
        ev.main(["--output-dir", str(tmp_path)])
