import hashlib
import json
from functools import partial

import numpy as np
import pandas as pd
import pytest
import sklearn

from phase3 import models, unknown
from phase3.models import GRIDS, CategoryModel, multi_house_categories, unit_weights
from phase3.signatures import FEATURES
from phase3.training_data import REPORTS_DIR, load_table, training_rows
from phase3.unknown import UNKNOWN, Identifier, calibrate, decide, held_out_probabilities, threshold_for
from phase3_eval import evaluate_unknown as ev
from test_p3_models import make_table

pytestmark = pytest.mark.filterwarnings("ignore:The least populated class:UserWarning")
GROUPS = ["house", "inferred_unit_id", "recording_id", "waveform"]
PARAMS = dict(min_samples_leaf=1, max_features="sqrt", balance=False)
FEATURE_SET = {"A": "scale_free", "B": "scale_free_i1"}
TRAINING_TABLE = REPORTS_DIR / "training_table.csv"
needs_settings = pytest.mark.skipif(not unknown.SETTINGS_PATH.exists(), reason="settings not frozen yet")


def full_table():
    """make_table plus the lab (a shared and a lab-only category), a Blender, a single-house category and excluded rows."""
    home, rng = make_table(), np.random.default_rng(1)
    extra = [("2014/CMU lab", "Heater", 1), ("2014/CMU lab", "Solder", 5), ("2014/house0", "Blender", 8), ("2013/house1", "Washer", 4)]
    rows, recording = [], home["recording_id"].max()
    for house, category, centre in extra:
        for i in range(4):
            recording += 1
            for state in ("early", "late"):
                rows.append(dict(recording_id=recording, state=state, category=category, campaign=house[:4], house=house,
                                 inferred_unit_id=f"{house}/{category}/{1 + i // 2}", quality="ok", waveform=f"w{recording}",
                                 **dict(zip(FEATURES, rng.normal(centre, 1.5, len(FEATURES))))))
    table = pd.concat([home, pd.DataFrame(rows)], ignore_index=True)
    table = table.assign(i1_rms_a=table["i1_rms_a"].abs() + 0.1, reason="", cycles_after_onset=1.0, switch_on_recorded=True)
    bad = table.groupby("category").tail(1).index
    table.loc[bad, "quality"], table.loc[bad, "reason"] = "excluded", "no steady window"
    table.loc[bad, FEATURES] = np.nan
    return table


def shrink(monkeypatch):
    monkeypatch.setitem(models.GRIDS, "rf", [PARAMS, PARAMS | {"min_samples_leaf": 4}])
    monkeypatch.setattr(models, "TUNING_TREES", 3)
    monkeypatch.setattr(unknown, "TREES", 8)
    for module in (unknown, ev):
        monkeypatch.setattr(module, "CategoryModel", partial(CategoryModel, trees=8))


@pytest.fixture
def small(monkeypatch):
    shrink(monkeypatch)


def record_models(monkeypatch, *modules):
    """Every fitted model as [training rows, rows it was applied to, ...]."""
    fitted = []

    class Recorder(CategoryModel):
        def __init__(self, kind, features, params, rows, seed=0, trees=8):
            super().__init__(kind, features, params, rows, seed, trees)
            self.calls = [rows]
            fitted.append(self.calls)

        def predict_proba(self, rows):
            self.calls.append(rows)
            return super().predict_proba(rows)

    for module in modules:
        monkeypatch.setattr(module, "CategoryModel", Recorder)
    return fitted


def assert_disjoint(a, b, columns=GROUPS):
    assert len(a) and len(b)
    for column in columns:
        assert not set(a[column]) & set(b[column]), column


# --- threshold -------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("ties", [False, True])
@pytest.mark.parametrize("equal", [False, True])
def test_threshold_matches_brute_force(ties, equal):
    rng = np.random.default_rng(0)
    for _ in range(150):
        n = rng.integers(1, 40)
        scores = rng.integers(0, 6, n) / 5 if ties else rng.random(n)
        weights = np.ones(n) if equal else rng.random(n) + 0.01
        budget = rng.choice([0.0, 0.05, 0.1, 0.2, 0.5])
        allowed = [t for t in scores if sum(w for s, w in zip(scores, weights) if s < t) / sum(weights) <= budget + 1e-9]
        assert threshold_for(scores, weights, budget) == max(allowed)


def test_threshold_uses_exactly_the_budget_and_zero_rejects_nothing():
    scores = np.array([.9, .1, .5, .2, .8, .3, .7, .4, .6, 1.])
    assert [threshold_for(scores, np.ones(10), b) for b in (0, .05, .1, .2)] == [.1, .1, .2, .3]
    assert threshold_for(np.array([.4, .4, .9]), np.ones(3), 0.5) == .4
    assert not (scores < threshold_for(scores, np.ones(10), 0)).any()


def test_calibration_counts_units_not_rows(monkeypatch):
    monkeypatch.setattr(unknown, "tune", lambda *a: PARAMS)
    monkeypatch.setattr(unknown, "held_out_probabilities", lambda kind, features, params, rows: (rows, rows["score"].to_numpy()))
    rows = pd.DataFrame(dict(inferred_unit_id=[f"u{i:02}" for i in range(20)], score=np.arange(1, 21) / 20))
    repeated = pd.concat([rows, *[rows.iloc[[0]]] * 200, *[rows.iloc[[12]]] * 50], ignore_index=True)
    assert calibrate("rf", "scale_free", rows, 0.10) == (PARAMS, 0.15)  # two of 20 units lie below
    assert calibrate("rf", "scale_free", repeated, 0.10) == (PARAMS, 0.15)


def test_calibration_scores_come_from_models_without_the_house(monkeypatch, small):
    fitted = record_models(monkeypatch, unknown)
    rows = training_rows(full_table(), "B")
    known, best = held_out_probabilities("rf", "scale_free_i1", PARAMS, rows)
    assert len(fitted) == models.INNER_FOLDS and all(len(calls) == 2 for calls in fitted)
    for train, scored in fitted:
        assert_disjoint(train, scored)
        assert set(train.index) | set(scored.index) == set(rows.index)
    assert sorted(i for _, scored in fitted for i in scored.index) == list(rows.index)
    assert {"Solder", "Washer"} <= set(rows["category"]) and set(known["category"]) == {"Fan", "Heater", "Vacuum"}
    pd.testing.assert_frame_equal(known, rows[rows["category"].isin(known["category"])])
    for train, scored in fitted:
        expected = CategoryModel("rf", "scale_free_i1", PARAMS, train, trees=8).predict_proba(scored).max(axis=1)
        here = known.index.isin(scored.index)
        np.testing.assert_array_equal(best[here], expected[scored.index.isin(known.index)])


def test_calibrate_combines_tuning_scores_and_threshold(small):
    rows = training_rows(full_table(), "A")
    params, threshold = calibrate("rf", "scale_free", rows)
    known, best = held_out_probabilities("rf", "scale_free", params, rows)
    w = unit_weights(known)
    assert params == models.tune("rf", "scale_free", rows) and threshold in best
    assert w[best < threshold].sum() / w.sum() <= 0.10 + 1e-9 < w[best <= threshold].sum() / w.sum()


# --- decision rule and frozen model ----------------------------------------------------------------------------

def test_decide():
    classes = np.array(["Fan", "Heater"])
    assert decide(np.array([[.75, .25]]), classes, .75) == ("Fan", .75)  # equality accepts
    assert decide(np.array([[.75, .25]]), classes, np.nextafter(.75, 1)) == (UNKNOWN, .75)
    assert decide(np.array([[.5, .5], [0, 1.]]), classes, .7) == ("Heater", .75)
    category, confidence = decide(np.array([[.95, .05], [.1, .9]]), classes, .6)
    assert category == UNKNOWN and confidence == pytest.approx(.525)


@pytest.fixture
def frozen(tmp_path, monkeypatch, small):
    table, settings = tmp_path / "table.csv", tmp_path / "settings.json"
    full_table().to_csv(table, index=False)
    monkeypatch.setattr(unknown, "TABLE_PATH", table)
    monkeypatch.setattr(unknown, "SETTINGS_PATH", settings)
    unknown.main()
    return settings, table


def test_main_freezes_both_models_once(frozen):
    path, table_path = frozen
    before, table = path.read_bytes(), load_table(table_path)
    settings = json.loads(before)
    assert settings["training_table_sha256"] == hashlib.sha256(table_path.read_bytes()).hexdigest()
    assert (settings["trees"], settings["false_rejection_budget"], settings["scikit_learn"]) == (8, 0.10, sklearn.__version__)
    for name, m in settings["models"].items():
        assert (m["kind"], m["features"]) == ("rf", FEATURE_SET[name])
        assert (m["params"], m["threshold"]) == calibrate("rf", m["features"], training_rows(table, name))
    with pytest.raises(FileExistsError):
        unknown.main()
    assert path.read_bytes() == before


@pytest.mark.parametrize("model", ["A", "B"])
def test_identifier_is_the_frozen_model_and_deterministic(frozen, model):
    first, second = Identifier(model, *frozen), Identifier(model, *frozen)
    chosen = json.loads(frozen[0].read_text())["models"][model]
    rows = training_rows(load_table(frozen[1]), model)
    reference = CategoryModel("rf", FEATURE_SET[model], chosen["params"], rows, trees=8)
    answers = set()
    trained = full_table().query("quality == 'ok'")
    new = make_table(4, seed=9)
    for _, signatures in [*trained.groupby("recording_id"), *new.groupby("recording_id")]:
        answer = first.identify(signatures)
        assert answer == second.identify(signatures)
        assert answer[:2] == decide(reference.predict_proba(signatures), reference.classes, chosen["threshold"])
        assert (answer[2] == "confidence below the threshold") == (answer[0] == UNKNOWN)
        answers.add(answer[0])
    assert UNKNOWN in answers and len(answers) > 2


def test_identifier_handles_excluded_signatures(frozen):
    model = Identifier("A", *frozen)
    good = full_table().query("quality == 'ok'").iloc[[0]]
    bad = good.assign(quality="excluded", reason="too short", **dict.fromkeys(FEATURES, np.nan))
    assert model.identify(pd.concat([bad, good, bad])) == model.identify(good)
    category, confidence, reason = model.identify(pd.concat([bad, bad, bad.assign(reason="clipped")]))
    assert category == UNKNOWN and np.isnan(confidence) and reason == "too short; clipped"
    assert model.identify(good.iloc[:0])[::2] == (UNKNOWN, "no signature")


def test_identifier_refuses_another_table_or_library_version(frozen):
    path, table = frozen
    changed = table.with_name("changed.csv")
    changed.write_bytes(table.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="training table"):
        Identifier("A", path, changed)
    path.write_text(json.dumps(json.loads(path.read_text()) | {"scikit_learn": "0.0"}))
    with pytest.raises(ValueError, match="scikit-learn"):
        Identifier("A", path, table)


@needs_settings
def test_real_frozen_settings():
    settings = json.loads(unknown.SETTINGS_PATH.read_text(encoding="utf-8"))
    assert {n: (m["kind"], m["features"]) for n, m in settings["models"].items()} == {n: ("rf", f) for n, f in FEATURE_SET.items()}
    assert settings["false_rejection_budget"] == 0.10 and settings["trees"] == 300
    assert settings["training_table_sha256"] == hashlib.sha256(TRAINING_TABLE.read_bytes()).hexdigest()
    for m in settings["models"].values():
        assert m["params"] in GRIDS["rf"] and 0 < m["threshold"] < 1


# --- evaluation ------------------------------------------------------------------------------------------------

def task(test, withheld="", fold=0, model="A"):
    return dict(model=model, test=test, withheld=withheld, fold=fold)


@pytest.mark.parametrize("model", ["A", "B"])
def test_split_known_and_withheld(model):
    table = full_table()
    rows = training_rows(table, model)
    tested = {}
    for withheld in ("", "Heater", "Vacuum"):
        parts = []
        for fold in range(5):
            train, test = ev.split(task("withheld" if withheld else "known", withheld, fold, model), table)
            if test.empty:
                continue
            assert_disjoint(train, test)
            assert "excluded" not in set(train["quality"]) | set(test["quality"])
            if withheld:
                assert withheld not in set(train["category"]) and set(test["category"]) == {withheld}
                assert set(train["category"]) >= {"Fan"}
            parts += zip(test["recording_id"], test["state"])
        expected = rows[rows["category"] == withheld] if withheld else rows
        assert sorted(parts) == sorted(zip(expected["recording_id"], expected["state"]))
        tested[withheld] = parts
    assert len(tested) == 3


@pytest.mark.parametrize("withheld", ["Heater", "Solder"])
def test_split_lab(withheld):
    table = full_table()
    train, test = ev.split(task("lab", withheld, model="B"), table)
    assert_disjoint(train, test, ["inferred_unit_id", "recording_id", "waveform"])
    assert set(test["house"]) == {"2014/CMU lab"} and set(test["category"]) == {withheld}
    rows = training_rows(table, "B")
    pd.testing.assert_frame_equal(train, rows[rows["category"] != withheld])


@pytest.mark.parametrize("model, expected", [("A", {"Blender", "Solder"}), ("B", {"Blender"})])
def test_split_external(model, expected):
    table = full_table()
    train, test = ev.split(task("external", model=model), table)
    pd.testing.assert_frame_equal(train, training_rows(table, model))
    assert set(test["category"]) == expected and not expected & set(train["category"])
    assert "excluded" not in set(test["quality"])
    assert len(test) == ((table["quality"] == "ok") & table["category"].isin(expected)).sum()


@pytest.mark.parametrize("t", [task("withheld", "Heater", 1), task("lab", "Heater", model="B")], ids=["withheld", "lab"])
def test_withheld_category_never_reaches_tuning_fitting_or_calibration(monkeypatch, small, t):
    table = full_table()
    fitted, seen, scored = record_models(monkeypatch, ev, models), [], []

    def spy(name, position):
        original = getattr(ev, name)

        def wrapped(*args):
            seen.append((name, args[position]))
            return original(*args)
        monkeypatch.setattr(ev, name, wrapped)

    spy("tune", 2)
    spy("thresholds", 3)
    spy("multi_house_categories", 0)
    monkeypatch.setattr(ev, "threshold_for", lambda s, w, b: scored.append(len(s)) or threshold_for(s, w, b))
    out = ev.run(t, table)
    train, test = ev.split(t, table)
    assert set(out["category"]) == {"Heater"} and not out["known"].any() and len(out) == len(test)
    assert {name for name, _ in seen} == {"tune", "thresholds", "multi_house_categories"}
    groups = GROUPS if t["test"] == "withheld" else GROUPS[1:]
    for rows in [rows for _, rows in seen] + [calls[0] for calls in fitted]:
        assert "Heater" not in set(rows["category"])
        assert_disjoint(rows, test, groups)
    # only the final forest is applied to the withheld rows (the distance model scores them without predict_proba)
    assert sum("Heater" in set(rows["category"]) for calls in fitted for rows in calls[1:]) == 1
    assert set(scored) == {int(train["category"].isin(multi_house_categories(train)).sum())}


@pytest.mark.parametrize("t", [task("withheld", "Heater", 1), task("lab", "Heater", model="B")], ids=["withheld", "lab"])
def test_withheld_features_do_not_change_any_threshold(small, t):
    table = full_table()
    heater = table["category"] == "Heater"
    changed = table.copy()
    changed.loc[heater, FEATURES] = table.loc[heater, FEATURES] * 3 + 2
    a, b = ev.run(t, table), ev.run(t, changed)
    limits = [c for c in a if c.startswith("t:")]
    assert len(limits) == len(ev.SCORES) * len(ev.BUDGETS)
    pd.testing.assert_frame_equal(a[limits], b[limits])
    assert (a["probability"] != b["probability"]).any()


def test_run_uses_the_thresholds_and_scores_of_the_frozen_procedure(small):
    table, t = full_table(), task("known", fold=2)
    out = ev.run(t, table)
    train, test = ev.split(t, table)
    train = train.reset_index(drop=True)
    params, _ = calibrate("rf", "scale_free", train)
    for budget in ev.BUDGETS:
        assert out[f"t:probability:{budget}"].unique().tolist() == [calibrate("rf", "scale_free", train, budget)[1]]
    model = CategoryModel("rf", "scale_free", params, train, trees=8)
    proba = np.sort(model.predict_proba(test), axis=1)
    np.testing.assert_array_equal(out["probability"], proba[:, -1])
    np.testing.assert_array_equal(out["margin"], proba[:, -1] - proba[:, -2])
    assert out["predicted"].tolist() == model.predict(test).tolist()
    assert (out["distance"] <= 0).all()
    assert out["known"].tolist() == test["category"].isin(train["category"]).tolist()


def test_experiments_cover_every_category_and_fold():
    table = full_table()
    tasks = pd.DataFrame(ev.experiments(table))
    assert not tasks.duplicated().any()
    for model, categories in (("A", {"Fan", "Heater", "Vacuum", "Washer"}), ("B", {"Fan", "Heater", "Vacuum", "Washer", "Solder"})):
        t = tasks[tasks["model"] == model]
        assert sorted(t.loc[t["test"] == "known", "fold"]) == list(range(5))
        folds = t[t["test"] == "withheld"].groupby("withheld")["fold"].agg(sorted)
        assert set(folds.index) == categories and all(f == list(range(5)) for f in folds)
        assert (t["test"] == "external").sum() == 1
        assert set(t.loc[t["test"] == "lab", "withheld"]) == ({"Heater", "Solder"} if model == "B" else set())


def test_rates_match_a_hand_calculation():
    rows = [("known", "Fan", "u1", "Fan", .9), ("known", "Fan", "u1", "Fan", .8), ("known", "Fan", "u1", "Heater", .7), ("known", "Fan", "u1", "Fan", .5),
            ("known", "Fan", "u2", "Fan", .4), ("known", "Heater", "u3", "Heater", .6),
            ("withheld", "Fan", "u1", "Heater", .9), ("withheld", "Fan", "u2", "Heater", .1)]
    p = pd.DataFrame(rows, columns=["test", "category", "inferred_unit_id", "predicted", "probability"]).assign(**{"t:probability:0.1": .6})
    assert ev.rejected(p).tolist() == [False, False, False, True, True, False, False, True]
    out = ev.rates(p, ["test", "category"]).set_index(["test", "category"])
    columns = ["units", "signatures", "rejected", "rejected_unit_weighted", "correct", "wrong"]
    assert out.loc[("known", "Fan"), columns].tolist() == pytest.approx([2, 5, .4, (1 / 4 + 1) / 2, .4, .2])
    assert out.loc[("known", "Heater"), columns].tolist() == pytest.approx([1, 1, 0, 0, 1, 0])
    assert out.loc[("withheld", "Fan"), columns].tolist() == pytest.approx([2, 2, .5, .5, 0, .5])
    assert out.loc[("known", "Fan"), "accepted_as"] == "Fan 2, Heater 1"


@pytest.fixture(scope="module")
def predictions():
    table = full_table()
    tasks = [task("known"), task("withheld", "Heater", 1), task("external"), task("known", model="B"), task("lab", "Solder", model="B")]
    with pytest.MonkeyPatch.context() as monkeypatch:
        shrink(monkeypatch)
        return pd.concat([ev.run(t, table) for t in tasks], ignore_index=True)


@pytest.mark.parametrize("score", ev.SCORES)
def test_rates_of_real_runs_are_consistent(predictions, score):
    for budget in ev.BUDGETS:
        out = ev.rates(predictions, ["model", "test", "category"], score, budget)
        assert (out["rejected"] + out["correct"] + out["wrong"]).to_numpy(float) == pytest.approx(1)
        assert (out.loc[out["test"] != "known", "correct"] == 0).all()
        assert out["signatures"].sum() == len(predictions)


def assert_fuse_equals_decide(predictions):
    keys = ["model", "test", "withheld", "fold", "recording_id"]
    fused = ev.fuse(predictions)
    assert not fused.duplicated(keys).any() and len(fused) == len(predictions.drop_duplicates(keys))
    refused = ev.rejected(fused)
    for i, row in fused.iterrows():
        own = predictions[(predictions[keys] == row[keys]).all(axis=1)]
        proba = own.filter(regex="^p:").dropna(axis=1)
        proba = proba[sorted(proba)]
        classes = np.array([c[2:] for c in proba])
        category, confidence = decide(proba.to_numpy(), classes, row["t:probability:0.1"])
        assert row["probability"] == pytest.approx(confidence)
        assert (UNKNOWN if refused[i] else row["predicted"]) == category


def test_fuse_equals_the_frozen_rule(predictions):
    assert predictions.filter(regex="^p:").isna().any(axis=None)  # runs with different known categories
    assert_fuse_equals_decide(predictions)


def test_fuse_breaks_ties_like_the_frozen_rule():
    """Model B adds categories after those of Model A, so the columns are not in sorted order."""
    base = dict(test="known", withheld="", fold=0, category="Fan", inferred_unit_id="u") | {"t:probability:0.1": .4}
    predictions = pd.DataFrame([base | {"model": "A", "recording_id": 1, "p:Fan": .75, "p:Heater": .25},
                                base | {"model": "B", "recording_id": 1, "p:Drill": .5, "p:Fan": .5, "p:Heater": 0.}])
    assert_fuse_equals_decide(predictions)


class Serial:
    def __init__(self, max_workers):
        self.map = map

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_main_writes_once(monkeypatch, tmp_path, small):
    path, out = tmp_path / "table.csv", tmp_path / "out"
    full_table().to_csv(path, index=False)
    monkeypatch.setattr(ev, "TABLE_PATH", path)
    monkeypatch.setattr(ev, "ProcessPoolExecutor", Serial)
    monkeypatch.setattr(ev, "experiments", lambda table: [task("known"), task("withheld", "Washer", 0), task("external")])
    ev.main(["--output-dir", str(out)])
    assert {p.name for p in out.iterdir()} == {"predictions.csv", "rejection_rates.csv"}
    results = pd.read_csv(out / "rejection_rates.csv")
    assert set(results["level"]) == {"signature", "recording"} and set(results["budget"]) == set(ev.BUDGETS)
    before = {p: p.read_bytes() for p in out.iterdir()}
    with pytest.raises(FileExistsError):
        ev.main(["--output-dir", str(out)])
    assert {p: p.read_bytes() for p in out.iterdir()} == before


def test_main_refuses_an_existing_directory_before_any_work(monkeypatch, tmp_path):
    monkeypatch.setattr(ev, "load_table", lambda path: pytest.fail("work started"))
    with pytest.raises(FileExistsError):
        ev.main(["--output-dir", str(tmp_path)])
    assert not list(tmp_path.iterdir())
