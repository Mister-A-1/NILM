"""Full-dataset validation (slow). Run with: pytest -m full -s"""

import collections
import hashlib
import json
import os
import time

import pytest

from nilm_data import plaid_extractor as plaid
from nilm_data.loader import NILMDataset
from nilm_data.schema import REQUIRED_FIELDS
from nilm_data.validation import run_full_validation

from conftest import MASTER_PATH, OFFICIAL_DIR, RAW_DIR, ROOT

pytestmark = [
    pytest.mark.full,
    pytest.mark.skipif(not MASTER_PATH.exists(), reason="master file not built"),
]

SUMMARY_PATH = ROOT / "reports" / "full_validation_results.json"


@pytest.fixture(scope="session")
def results():
    started = time.time()
    results = run_full_validation(MASTER_PATH, RAW_DIR, OFFICIAL_DIR, workers=min(8, os.cpu_count() or 1))
    elapsed = time.time() - started
    diffs = [r["source_h5_max_abs_diff"] for r in results if "source_h5_max_abs_diff" in r]
    summary = {
        "elapsed_seconds": round(elapsed, 1),
        "recordings_checked": len(results),
        "total_rows": sum(r.get("n_rows", 0) for r in results),
        "csv_structure_failures": [r["name"] for r in results if r["csv_errors"]],
        "parser_not_bit_exact": [r["name"] for r in results if not r.get("parser_bit_exact")],
        "master_not_bit_exact": [r["name"] for r in results if not r.get("master_bit_exact")],
        "raw_sha256_changed": [r["name"] for r in results if not r["raw_sha256_unchanged"]],
        "recordings_with_errors": {r["name"]: r["errors"] for r in results if r["errors"]},
        "source_h5_max_abs_diff": max(diffs) if diffs else None,
        "source_h5_max_ulp": max(r.get("source_h5_max_ulp", 0) for r in results),
        "source_h5_differing_values": sum(r.get("source_h5_n_diff", 0) for r in results),
        "source_h5_recordings_identical": sum(1 for r in results if r.get("source_h5_n_diff") == 0),
        "master_file_bytes": MASTER_PATH.stat().st_size,
    }
    SUMMARY_PATH.parent.mkdir(exist_ok=True)
    SUMMARY_PATH.write_text(json.dumps(summary, indent=1))
    print(json.dumps(summary, indent=1))
    return results


def test_record_counts_and_mapping():
    with NILMDataset(MASTER_PATH) as ds:
        names = ds.recording_names()
        keys = [(m["source_subset"], m["source_record_id"]) for m in map(ds.metadata, names)]
    assert len(names) == 2452
    assert names == [f"recording_{i:04d}" for i in range(1, 2453)]
    assert len(set(keys)) == len(keys)
    expected = [(plaid.SUBMETERED, i) for i in range(1, 1877)] + [(plaid.AGGREGATED, i) for i in range(576)]
    assert keys == expected
    csv_count = sum(len(os.listdir(RAW_DIR / d)) for d in plaid.CSV_DIRS.values())
    assert csv_count == len(names)
    counts = collections.Counter(subset for subset, _ in keys)
    assert counts == {plaid.SUBMETERED: 1876, plaid.AGGREGATED: 576}


def test_csv_structure_all_files(results):
    assert len(results) == 2452
    assert [r["name"] for r in results if r["csv_errors"]] == []


def test_parser_bit_exact_vs_python_float(results):
    assert all(r["parser_bit_exact"] for r in results)


def test_master_waveforms_bit_exact(results):
    assert all(r["master_bit_exact"] for r in results)


def test_metadata_and_dimensions_match_source(results):
    assert {r["name"]: r["errors"] for r in results if r["errors"]} == {}


def test_raw_csv_unchanged(results):
    assert all(r["raw_sha256_unchanged"] for r in results)


def test_raw_hdf5_unchanged():
    with NILMDataset(MASTER_PATH) as ds:
        recorded = {f["path"]: f for f in ds.creation_info["source_files"]}
    entry = recorded[f"datasets/raw/plaid/{plaid.SOURCE_HDF5_NAME}"]
    path = RAW_DIR / plaid.SOURCE_HDF5_NAME
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 24), b""):
            digest.update(block)
    assert path.stat().st_size == entry["size"]
    assert digest.hexdigest() == entry["sha256"]


def test_required_fields_and_flags():
    with NILMDataset(MASTER_PATH) as ds:
        metas = [ds.metadata(n) for n in ds.recording_names()]
        info = ds.dataset_info
    assert all(not [f for f in REQUIRED_FIELDS if f not in m] for m in metas)
    assert all(m["sampling_rate_hz"] == 30000.0 for m in metas)
    flags = collections.Counter(f for m in metas for f in m["quality_flags"])
    assert flags[plaid.FLAG_CALIBRATION_2013] == 1026
    assert flags[plaid.FLAG_INDEX_OUT_OF_RANGE] == 44
    assert flags[plaid.FLAG_STATUS_MISMATCH] == 212
    assert flags[plaid.FLAG_EMPTY_OFF] == 1
    assert flags[plaid.FLAG_OFFICIAL_CONFLICT] == 149
    assert flags[plaid.FLAG_OFFICIAL_ABSENT] == 1
    assert info["record_counts"] == {"total": 2452, plaid.SUBMETERED: 1876, plaid.AGGREGATED: 576}


def test_loader_filters_on_master():
    with NILMDataset(MASTER_PATH) as ds:
        assert len(ds.filter(source_dataset="PLAID")) == 2452
        assert len(ds.filter(source_subset=plaid.AGGREGATED)) == 576
        fans = ds.filter(source_subset=plaid.SUBMETERED, label="Fan")
        assert len(fans) == 220
        assert all("Fan" in ds.metadata(n)["labels"] for n in ds.filter(label="Fan"))
