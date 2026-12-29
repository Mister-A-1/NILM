import numpy as np
import pandas as pd
import pytest

from nilm_data.loader import NILMDataset
from nilm_data.schema import recording_name
from phase2.dataset_loader import MASTER_PATH
from phase3.signatures import FEATURES, submetered_signatures
from phase3.training_data import (BY_METADATA, BY_TYPE, EXCLUDED, RATINGS, REPORTS_DIR, add_units, check_no_leakage, exclude_duplicates,
                                  house_folds, load_table, main, recording_rows, training_rows, unit_summary)

FS = 30000.0
needs_master = pytest.mark.skipif(not MASTER_PATH.exists(), reason="master dataset not available")
needs_table = pytest.mark.skipif(not (REPORTS_DIR / "training_table.csv").exists(), reason="training table not built")


def row(recording, house="2014/house1", category="Fan", brand="", mode="off-on", state="early", quality="ok", **ratings):
    base = dict.fromkeys(RATINGS.values(), "") | {"brand": brand} | ratings
    return dict(recording_id=recording, waveform=f"w{recording}", house=house, category=category, mode=mode, state=state, quality=quality, **base)


def units(*rows):
    return add_units(pd.DataFrame(rows)).set_index("recording_id")["inferred_unit_id"]


def synthetic(duration, step=None, on_at=0.2):
    t = np.arange(int(duration * FS)) / FS
    size = np.where(t > on_at, 1.0, 0.0) * (1.0 if step is None else np.where(t > step, 0.5, 1.0))
    return 170 * np.sin(2 * np.pi * 60 * t), size * np.sin(2 * np.pi * 60 * t), FS


def test_same_location_name_in_two_campaigns_is_two_units():
    u = units(row(1, "2013/house1"), row(2, "2014/house1"))
    assert u[1] != u[2]


def test_different_metadata_splits_and_mode_does_not():
    u = units(row(1, brand="A", mode="high"), row(2, brand="A", mode="low"), row(3, brand="B"), row(4, brand="A", rated_wattage="40"))
    assert u[1] == u[2] and len({u[1], u[3], u[4]}) == 3


def test_missing_metadata_is_marked_and_kept_missing():
    table = add_units(pd.DataFrame([row(1), row(2, "2014/house2", brand="A")]))
    assert table["unit_basis"].tolist() == [BY_TYPE, BY_METADATA]
    assert table["brand"].tolist() == ["", "A"]


def test_review_marks_large_units_without_metadata_only():
    rows = [row(k) for k in range(1, 8)] + [row(k, "2014/house2", brand="A") for k in range(8, 15)]
    rows += [row(k, "2014/house3", mode="high" if k < 20 else "low") for k in range(15, 25)]
    review = unit_summary(add_units(pd.DataFrame(rows))).set_index("house")["review"]
    assert review["2014/house1"].startswith("possible merge")
    assert review["2014/house2"] == review["2014/house3"] == ""


def test_early_and_late_windows_do_not_overlap():
    onset, early, late = submetered_signatures(*synthetic(1.0))
    assert early.usable and late.usable and early.window[1] <= late.window[0]
    assert early.window[0] - onset == 18


def test_short_recording_has_no_late_signature():
    _, early, late = submetered_signatures(*synthetic(0.7))
    assert early.usable and not late.usable
    assert late.reasons == ("recording too short for a late window",) and np.isnan(list(late.features.values())).all()


def test_operating_state_change_is_preserved():
    _, early, late = submetered_signatures(*synthetic(3.0, step=1.5))
    assert late.features["i1_rms_a"] == pytest.approx(0.5 * early.features["i1_rms_a"], rel=0.01)


def many_rows():
    rows = [row(100 * h + 10 * c + r, f"2014/house{h}", category, state=state)
            for h in range(12) for c, category in enumerate(("Fan", "Heater", "Vacuum")) for r in range(3) for state in ("early", "late")]
    return add_units(pd.DataFrame(rows))


def test_folds_keep_units_recordings_and_houses_together():
    table = many_rows()
    folds = house_folds(table)
    assert sorted(np.concatenate([test for _, test in folds])) == list(range(len(table)))
    for train, test in folds:
        for column in ("house", "inferred_unit_id", "recording_id"):
            assert not set(table[column].iloc[train]) & set(table[column].iloc[test])


def test_later_copies_of_a_waveform_are_excluded():
    rows = [row(1, "2013/house1"), row(2, "2013/house2"), row(3, "2013/house3")]
    rows[2]["waveform"] = rows[0]["waveform"]
    table = exclude_duplicates(pd.DataFrame(rows).assign(reason="", **dict.fromkeys(FEATURES, 1.0)))
    assert table["quality"].tolist() == ["ok", "ok", EXCLUDED]
    assert table["reason"][2] == "identical waveform to recording 1" and table.loc[2, FEATURES].isna().all()


@pytest.mark.parametrize("column", ["house", "inferred_unit_id", "recording_id", "waveform"])
def test_leakage_check_detects_a_shared_group(column):
    table = many_rows()
    train, test = table[table["house"] == "2014/house0"], table[table["house"] == "2014/house1"].copy()
    check_no_leakage(train, test)
    test.iloc[0, test.columns.get_loc(column)] = train[column].iloc[0]
    with pytest.raises(ValueError, match=column):
        check_no_leakage(train, test)


def test_training_rows_leave_out_excluded_restricted_and_lab():
    table = add_units(pd.DataFrame([row(1), row(2, quality=EXCLUDED), row(3, "2017/CMU lab", "Blender"), row(4, "2017/CMU lab")]))
    assert training_rows(table, "A")["recording_id"].tolist() == [1]
    assert training_rows(table, "B")["recording_id"].tolist() == [1, 4]


@pytest.mark.parametrize("recording", [0, 1877, 2452])
def test_aggregate_recordings_are_refused(recording):
    with pytest.raises(ValueError, match="not a submetered"):
        recording_rows(recording)


def test_existing_reports_are_not_overwritten(tmp_path):
    (tmp_path / "training_table.csv").write_text("keep")
    with pytest.raises(FileExistsError):
        main(["--output-dir", str(tmp_path)])
    assert (tmp_path / "training_table.csv").read_text() == "keep"


@needs_master
@needs_table
def test_saved_table_matches_the_master_dataset():
    table = load_table(REPORTS_DIR / "training_table.csv")
    assert table.groupby("recording_id")["state"].agg(list).tolist() == [["early", "late"]] * 1876
    assert table["recording_id"].unique().tolist() == list(range(1, 1877))
    first = table[table["state"] == "early"].set_index("recording_id")
    with NILMDataset(MASTER_PATH) as dataset:
        for r in first.itertuples():
            meta = dataset.metadata(recording_name(r.Index))
            assert (r.category, r.mode, r.house) == (meta["appliance.type"], meta["appliance.status"],
                                                     f"{meta['collection_time'][-4:]}/{meta['location']}")
            assert [getattr(r, column) for column in RATINGS.values()] == [meta[key] for key in RATINGS]
    for recording in (1, 1057, 1805):
        for new in recording_rows(recording):
            saved = table[(table["recording_id"] == recording) & (table["state"] == new["state"])].iloc[0]
            np.testing.assert_allclose(saved[FEATURES].astype(float), [new[f] for f in FEATURES], rtol=1e-9)


@needs_table
def test_saved_table_is_consistent():
    table = load_table(REPORTS_DIR / "training_table.csv")
    excluded = table["quality"] == EXCLUDED
    assert table.loc[excluded, FEATURES].isna().all().all() and table.loc[~excluded, FEATURES].notna().all().all()
    assert ((table["reason"] != "") == (table["quality"] != "ok")).all()
    assert (table.groupby("inferred_unit_id")[["house", "category"]].nunique() == 1).all().all()
    for model in "AB":
        rows = training_rows(table, model)
        assert rows.groupby("waveform")["recording_id"].nunique().max() == 1
        house_folds(rows)
