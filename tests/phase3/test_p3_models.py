import importlib
from functools import partial

import numpy as np
import pandas as pd
import pytest
from sklearn import metrics as skm

from phase3 import models
from phase3.models import FEATURE_SETS, GRIDS, CategoryModel, design_matrix, tune, unit_weights
from phase3.signatures import FEATURES
from phase3.training_data import REPORTS_DIR, house_folds, load_table, training_rows
from phase3_eval import cross_validate as cv

SIZES = ["i1_rms_a", "p_w", "q_var"]
CATEGORIES = ("Fan", "Heater", "Vacuum")
PARAMS = {"majority": {}, "knn": dict(k=3, distance_votes=False, balance=False), "rf": dict(min_samples_leaf=1, max_features="sqrt", balance=True)}
KEYS = ["model", "kind", "features", "split", "train_state"]
GROUPS = ["house", "inferred_unit_id", "recording_id", "waveform"]
needs_table = pytest.mark.skipif(not (REPORTS_DIR / "training_table.csv").exists(), reason="training table not built")


def make_table(houses=12, seed=0):
    """Units with 1 to 3 recordings of both states; only every third house has a vacuum."""
    rng, rows = np.random.default_rng(seed), []
    for h in range(houses):
        campaign = "2013" if h % 2 else "2014"
        for c, category in enumerate(CATEGORIES):
            if category == "Vacuum" and h % 3:
                continue
            for _ in range(rng.integers(1, 4)):
                recording = len(rows) // 2 + 1
                for state in ("early", "late"):
                    rows.append(dict(recording_id=recording, state=state, category=category, campaign=campaign, house=f"{campaign}/house{h}",
                                     inferred_unit_id=f"{campaign}/house{h}/{category}/1", quality="ok", waveform=f"w{recording}",
                                     **dict(zip(FEATURES, rng.normal(c, 1.5, len(FEATURES))))))
    table = pd.DataFrame(rows)
    return table.assign(i1_rms_a=table["i1_rms_a"].abs() + 0.1, p_w=table["p_w"] * 100, q_var=table["q_var"] * 50)


def pq_rows(*specs):
    return pd.DataFrame([dict(inferred_unit_id=u, category=c, p_w=float(p), q_var=0.0) for u, c, p in specs])


def shrink(monkeypatch):
    monkeypatch.setitem(models.GRIDS, "knn", [dict(k=k, distance_votes=False, balance=False) for k in (1, 3)])
    monkeypatch.setitem(models.GRIDS, "rf", [dict(min_samples_leaf=m, max_features="sqrt", balance=False) for m in (1, 4)])
    monkeypatch.setattr(models, "TUNING_TREES", 5)
    monkeypatch.setattr(cv, "CategoryModel", partial(CategoryModel, trees=10))
    monkeypatch.setattr(cv, "BOOTSTRAP", 20)


@pytest.fixture
def small(monkeypatch):
    shrink(monkeypatch)


def task(fold=0, kind="knn", features="combined", **changes):
    return dict(model="A", kind=kind, features=features, split=0, train_state="both", fold=fold) | changes


def test_unit_weights():
    rows = make_table()
    plain, balanced = (pd.Series(unit_weights(rows, b)) for b in (False, True))
    assert plain.groupby(rows["inferred_unit_id"]).sum().to_numpy() == pytest.approx(1)
    n = rows["inferred_unit_id"].nunique()
    assert balanced.groupby(rows["category"]).sum().to_numpy() == pytest.approx(n / 3)
    assert balanced.sum() == pytest.approx(n)
    within = balanced.groupby([rows["category"], rows["inferred_unit_id"]]).sum().groupby("category")
    assert (within.max() - within.min()).to_numpy() == pytest.approx(0)


def test_knn_votes_by_units_at_their_closest_row():
    far = [("a2", "A", 5000), ("a3", "A", 9000), ("b1", "B", 7000)]
    rows = pq_rows(*[("a1", "A", 101)] * 50, ("b1", "B", 105), ("b2", "B", 106), *far)
    query = pq_rows(("q", "?", 100))
    model = CategoryModel("knn", "pq", PARAMS["knn"], rows)
    assert model.predict_proba(query)[0] == pytest.approx([1 / 3, 2 / 3])
    assert model.predict(query)[0] == "B"
    assert CategoryModel("knn", "pq", PARAMS["knn"] | {"k": 1}, rows).predict(query)[0] == "A"


def reference_votes(train, x_train, x_test, k, distance_votes, balance):
    category = train.groupby("inferred_unit_id")["category"].first()
    size = category.value_counts()
    result = []
    for q in x_test:
        distance = {}
        for unit, x in zip(train["inferred_unit_id"], x_train):
            distance[unit] = min(distance.get(unit, np.inf), float(np.linalg.norm(x - q)))
        total = dict.fromkeys(sorted(size.index), 0.0)
        for unit in sorted(distance, key=distance.get)[:k]:
            total[category[unit]] += (1 / distance[unit] if distance_votes else 1) / (size[category[unit]] if balance else 1)
        result.append(np.array(list(total.values())) / sum(total.values()))
    return np.array(result)


@pytest.mark.parametrize("k", [1, 4, 9, 1000])
@pytest.mark.parametrize("distance_votes", [False, True])
@pytest.mark.parametrize("balance", [False, True])
def test_knn_matches_brute_force(k, distance_votes, balance):
    train = make_table().sample(frac=1, random_state=3).reset_index(drop=True)
    test = make_table(4, seed=9)
    x, w = design_matrix(train, "combined"), unit_weights(train)
    mean = np.average(x, axis=0, weights=w)
    std = np.sqrt(np.average((x - mean) ** 2, axis=0, weights=w))
    expected = reference_votes(train, (x - mean) / std, (design_matrix(test, "combined") - mean) / std, k, distance_votes, balance)
    model = CategoryModel("knn", "combined", dict(k=k, distance_votes=distance_votes, balance=balance), train)
    np.testing.assert_allclose(model.predict_proba(test), expected, atol=1e-5)


@pytest.mark.parametrize("kind", ["knn", "rf"])
def test_predictions_do_not_depend_on_the_other_test_rows(kind):
    train, test = make_table(), make_table(4, seed=9)
    model = CategoryModel(kind, "combined", PARAMS[kind], train, trees=10)
    outliers = test.assign(p_w=1e6)
    together = model.predict_proba(pd.concat([test, outliers]))[: len(test)]
    alone = np.vstack([model.predict_proba(test.iloc[[i]]) for i in range(len(test))])
    np.testing.assert_allclose(together, alone, atol=1e-9)
    if kind == "knn":
        x = design_matrix(train, "combined")
        np.testing.assert_allclose(model.scaler.mean_, np.average(x, axis=0, weights=unit_weights(train)))


@pytest.mark.parametrize("name", FEATURE_SETS)
def test_design_matrix_uses_exactly_the_feature_set(name):
    rows = make_table(3)
    x = design_matrix(rows, name)
    assert x.shape == (len(rows), len(FEATURE_SETS[name]))
    for column in [c for c in rows.columns if c in FEATURES]:
        changed = (design_matrix(rows.assign(**{column: rows[column] * 2 + 1}), name) != x).any(axis=0)
        assert changed.tolist() == [c == column for c in FEATURE_SETS[name]]
    rows.loc[1, FEATURE_SETS[name][0]] = np.nan
    with pytest.raises(ValueError, match="unusable"):
        design_matrix(rows, name)


def test_feature_sets_hold_signature_features_only():
    assert not set(FEATURE_SETS["scale_free"]) & set(SIZES)
    assert FEATURE_SETS["pq"] == ["p_w", "q_var"]
    assert set(FEATURE_SETS["scale_free_i1"]) - set(FEATURE_SETS["scale_free"]) == {"i1_rms_a"}
    assert set(FEATURE_SETS["combined"]) == set(FEATURE_SETS["scale_free"]) | set(SIZES)
    identity = {"recording_id", "house", "inferred_unit_id", "unit_basis", "campaign", "state", "category", "brand", "model", "rated_wattage",
                "rated_current", "rated_voltage", "manufacture_year", "mode", "quality", "reason", "waveform", "switch_on_recorded", "cycles_after_onset"}
    for columns in FEATURE_SETS.values():
        assert len(set(columns)) == len(columns) and set(columns) <= set(FEATURES) - identity


@pytest.mark.parametrize("kind", ["knn", "rf"])
def test_scale_free_model_ignores_sizes(kind):
    train, test = make_table(), make_table(4, seed=9)
    other = [t.assign(i1_rms_a=7.0, p_w=-t["p_w"] * 9, q_var=3.0) for t in (train, test)]
    first, second = (CategoryModel(kind, "scale_free", PARAMS[kind], a, trees=10).predict_proba(b) for a, b in ((train, test), other))
    np.testing.assert_array_equal(first, second)


def test_majority_counts_units_not_rows():
    rows = pq_rows(*[("a1", "A", 1)] * 20, ("b1", "B", 1), ("b2", "B", 1))
    assert CategoryModel("majority", "pq", {}, rows).predict(rows).tolist() == ["B"] * 22


@pytest.mark.parametrize("kind", PARAMS)
def test_probabilities_sum_to_one(kind):
    train, test = make_table(), make_table(4, seed=9)
    train = train[~((train["house"] == "2014/house0") & (train["category"] == "Heater"))]
    proba = CategoryModel(kind, "combined", PARAMS[kind], train, trees=10).predict_proba(test)
    assert proba.shape == (len(test), 3) and proba.sum(axis=1) == pytest.approx(1)


def test_majority_probabilities_sum_to_one_when_categories_tie():
    rows = pq_rows(("a1", "A", 1), ("b1", "B", 1))
    assert CategoryModel("majority", "pq", {}, rows).predict_proba(rows).sum(axis=1) == pytest.approx(1)


def test_forest_is_deterministic_and_unknown_kind_is_refused():
    train, test = make_table(), make_table(4, seed=9)
    a, b, c = (CategoryModel("rf", "combined", PARAMS["rf"], train, seed=s, trees=10).predict_proba(test) for s in (0, 0, 1))
    assert (a == b).all() and (a != c).any()
    with pytest.raises(ValueError, match="unknown"):
        CategoryModel("svm", "combined", {}, train)


@pytest.mark.parametrize("kind", GRIDS)
def test_tune_returns_a_grid_member(kind, small):
    assert tune(kind, "scale_free", make_table()) in models.GRIDS[kind]


@pytest.mark.parametrize("change", [{}, {"train_state": "early"}, {"split": "campaign", "fold": "2013"}])
def test_only_training_rows_reach_tuning_and_fitting(monkeypatch, small, change):
    seen = []

    def spy_tune(kind, features, rows):
        seen.append(rows)
        return PARAMS[kind]

    def spy_model(kind, features, params, rows):
        seen.append(rows)
        return CategoryModel(kind, features, params, rows)

    monkeypatch.setattr(cv, "tune", spy_tune)
    monkeypatch.setattr(cv, "CategoryModel", spy_model)
    table = make_table()
    out = cv.run_fold(task(**change), table)
    tested = table[table["recording_id"].isin(out["recording_id"])]
    assert len(seen) == 2 and len(out) == len(tested) > 0
    for rows in seen:
        assert len(rows) and not any(set(rows[c]) & set(tested[c]) for c in GROUPS)
        assert set(rows["state"]) == ({"early"} if "train_state" in change else {"early", "late"})


@pytest.mark.parametrize("kind", ["majority", "knn", "rf"])
def test_test_labels_do_not_influence_predictions(monkeypatch, small, kind):
    table = make_table()
    is_test = table["house"].isin(["2014/house0", "2013/house1", "2014/house6"])
    split = [(np.flatnonzero(~is_test), np.flatnonzero(is_test))]
    monkeypatch.setattr(cv, "house_folds", lambda rows, seed: split)
    corrupted = table.copy()
    corrupted.loc[is_test, "category"] = table.loc[is_test, "category"].map(dict(zip(CATEGORIES, CATEGORIES[1:] + CATEGORIES[:1])))
    a, b = (cv.run_fold(task(kind=kind), t) for t in (table, corrupted))
    assert (a["category"] != b["category"]).all()
    pd.testing.assert_frame_equal(a.drop(columns="category"), b.drop(columns="category"))


@pytest.fixture(scope="module")
def predictions():
    table = make_table()
    tasks = [task(f, "majority", "pq") for f in range(5)]
    tasks += [task(f, k, s) for k in ("knn", "rf") for s in ("pq", "scale_free") for f in range(5)]
    tasks += [task(f, "knn", "scale_free", train_state="late") for f in range(5)]
    with pytest.MonkeyPatch.context() as monkeypatch:
        shrink(monkeypatch)
        return table, pd.concat([cv.run_fold(t, table) for t in tasks], ignore_index=True)


def test_all_experiments_use_the_same_folds_and_every_row_once(predictions):
    table, pred = predictions
    folds = []
    for _, p in pred.groupby(KEYS):
        assert sorted(zip(p["recording_id"], p["state"])) == sorted(zip(table["recording_id"], table["state"]))
        folds.append(p.groupby("fold")["recording_id"].agg(lambda r: frozenset(r)).to_dict())
    assert len(folds) == 6 and all(f == folds[0] for f in folds)


def test_experiment_list_gives_every_variant_the_same_splits():
    tasks = pd.DataFrame(cv.experiments(None))
    assert not tasks.duplicated().any()
    main = tasks[(tasks["split"] == 0) & (tasks["train_state"] == "both")]
    counts = main.groupby(["model", "kind", "features"])["fold"].agg(sorted)
    assert len(counts) == 2 * (1 + 2 * len(FEATURE_SETS)) and all(f == list(range(5)) for f in counts)


def test_summary_matches_sklearn_on_pooled_predictions(predictions, small):
    _, pred = predictions
    metrics, categories = cv.summarise(pred)
    table = metrics[metrics["tested_on"] == "all"].set_index(KEYS)
    assert set(metrics["tested_on"]) == {"all", "early", "late", "fused", "2013", "2014"}
    for key, p in pred.groupby(KEYS):
        assert table.loc[key, "macro_f1"] == pytest.approx(skm.f1_score(p["category"], p["predicted"], average="macro", zero_division=0))
        assert table.loc[key, "unit_weighted_macro_f1"] == pytest.approx(
            skm.f1_score(p["category"], p["predicted"], average="macro", zero_division=0, sample_weight=unit_weights(p)))
    assert len(categories) == 3 * len(metrics)


def random_labels(n=300):
    rng = np.random.default_rng(5)
    return pd.DataFrame(dict(category=rng.choice(list("ABCD"), n, p=[.5, .3, .15, .05]), predicted=rng.choice(list("ABC"), n),
                             recording_id=range(n), inferred_unit_id=rng.integers(0, 40, n)))


def test_scores_and_per_category_agree_with_sklearn():
    p, labels = random_labels(), list("ABCD")
    truth, predicted = p["category"], p["predicted"]
    result = cv.scores(truth, predicted, labels)
    assert result == pytest.approx(dict(
        macro_f1=skm.f1_score(truth, predicted, average="macro"), weighted_f1=skm.f1_score(truth, predicted, average="weighted"),
        accuracy=skm.accuracy_score(truth, predicted), balanced_accuracy=skm.balanced_accuracy_score(truth, predicted)))
    table = cv.per_category(p, labels)
    expected = skm.precision_recall_fscore_support(truth, predicted, labels=labels, zero_division=0)
    np.testing.assert_allclose(table[["precision", "recall", "f1", "signatures"]].to_numpy().T, expected)
    assert table["units"].tolist() == [p.loc[truth == c, "inferred_unit_id"].nunique() for c in labels]


def test_macro_f1_is_pooled_not_averaged_over_folds():
    truth, predicted = list("AAAB" "ABBB"), list("AAAA" "BBBB")
    pred = pd.DataFrame(dict(category=truth, predicted=predicted, fold=list("00001111"), recording_id=range(8), inferred_unit_id=range(8),
                             house=range(8), model="A", kind="knn", features="pq", split="1", train_state="both"))
    of_folds = np.mean([skm.f1_score(g["category"], g["predicted"], average="macro", zero_division=0) for _, g in pred.groupby("fold")])
    result = cv.summarise(pred)[0]["macro_f1"].item()
    assert result == pytest.approx(0.75) and of_folds < 0.5


def test_fuse_averages_the_probabilities_of_both_states():
    pred = pd.DataFrame([dict(recording_id=r, state=s, category="A", predicted="?", **{"p:A": a, "p:B": 1 - a})
                         for r, s, a in ((2, "late", .1), (1, "early", .95), (3, "early", .9), (1, "late", .4), (2, "early", .6))])
    fused = cv.fuse(pred).set_index("recording_id")
    assert fused["predicted"].to_dict() == {1: "A", 2: "B"}


def test_house_resamples():
    houses = pd.Series(["a", "b", "b", "c", "d"])
    counts = cv.house_resamples(houses)
    assert counts.shape == (cv.BOOTSTRAP, 4) and (counts.sum(axis=1) == 4).all() and (counts >= 0).all()
    np.testing.assert_array_equal(counts, cv.house_resamples(houses))


def test_resampled_macro_f1_equals_repeating_the_houses(monkeypatch):
    monkeypatch.setattr(cv, "BOOTSTRAP", 10)
    p = random_labels().assign(house=lambda t: t["inferred_unit_id"] % 6)
    expected = []
    for counts in cv.house_resamples(p["house"]):
        drawn = pd.concat([p[p["house"] == h] for h, n in enumerate(counts) for _ in range(n)])
        expected.append(skm.f1_score(drawn["category"], drawn["predicted"], labels=sorted(drawn["category"].unique()), average="macro", zero_division=0))
    np.testing.assert_allclose(cv.macro_f1_resamples(p, list("ABCD")), expected)


def test_existing_output_directory_is_refused(tmp_path):
    with pytest.raises(FileExistsError):
        cv.main(["--output-dir", str(tmp_path)])
    assert not list(tmp_path.iterdir())


def test_pilot_check_imports_and_refuses_an_existing_file(tmp_path):
    pilot_check = importlib.import_module("phase3_eval.pilot_check")
    path = tmp_path / "pilot.csv"
    path.write_text("keep")
    with pytest.raises(FileExistsError):
        pilot_check.main(["--output", str(path)])
    assert path.read_text() == "keep"


@needs_table
@pytest.mark.parametrize("model, categories, houses, units, size", [("A", 11, 64, 305, 3407), ("B", 15, 65, 315, 3517)])
@pytest.mark.filterwarnings("ignore:The least populated class:UserWarning")
def test_saved_table_sizes(model, categories, houses, units, size):
    rows = training_rows(load_table(REPORTS_DIR / "training_table.csv"), model)
    assert (rows["category"].nunique(), rows["house"].nunique(), rows["inferred_unit_id"].nunique(), len(rows)) == (categories, houses, units, size)
    assert np.isfinite(design_matrix(rows, "combined")).all()
    tested = np.concatenate([test for _, test in house_folds(rows)])
    assert sorted(tested) == list(range(size))
