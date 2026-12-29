import importlib.util
import json

import numpy as np
import pytest

from nilm_data import plaid_extractor as plaid
from nilm_data.hdf5_writer import MasterWriter
from nilm_data.loader import NILMDataset
from nilm_data.schema import (
    MAINS_FREQUENCY_STATUS_MISSING,
    MAINS_FREQUENCY_UNKNOWN,
    Recording,
    check_mains_frequency,
    mains_frequency_consistent,
    recording_name,
    recording_number,
)
from nilm_data.validation import expected_quality_flags, load_official, marker_values, source_leaves

from conftest import OFFICIAL_DIR, ROOT


def test_recording_names_beyond_9999():
    assert recording_name(1) == "recording_0001"
    assert recording_name(2452) == "recording_2452"
    assert recording_name(12345) == "recording_12345"
    names = ["recording_10000", "recording_0002", "recording_9999"]
    assert sorted(names, key=recording_number) == ["recording_0002", "recording_9999", "recording_10000"]


def test_mains_frequency_unknown_allowed_only_as_missing():
    assert mains_frequency_consistent({"mains_frequency_hz": 60.0, "mains_frequency_status": plaid.MAINS_FREQUENCY_STATUS})
    assert mains_frequency_consistent(
        {"mains_frequency_hz": MAINS_FREQUENCY_UNKNOWN, "mains_frequency_status": MAINS_FREQUENCY_STATUS_MISSING}
    )
    assert not mains_frequency_consistent({"mains_frequency_hz": float("nan"), "mains_frequency_status": "measured"})
    assert not mains_frequency_consistent({"mains_frequency_hz": 50.0, "mains_frequency_status": MAINS_FREQUENCY_STATUS_MISSING})


@pytest.fixture(scope="module")
def real_recording(extractor):
    source = next(s for s in extractor.sources if (s.subset, s.record_id) == (plaid.SUBMETERED, 1745))
    return extractor.extract(source)


def test_writer_rejects_inconsistent_mains(real_recording, tmp_path):
    metadata = {**real_recording.metadata, "mains_frequency_hz": float("nan")}
    with MasterWriter(tmp_path / "x.h5") as writer:
        with pytest.raises(ValueError):
            writer.add(Recording(1, real_recording.voltage, real_recording.current, metadata))


def test_loader_orders_numerically(real_recording, tmp_path):
    path = tmp_path / "order.h5"
    r = real_recording
    with MasterWriter(path) as writer:
        for number in (10000, 2, 9999):
            writer.add(Recording(number, r.voltage, r.current, r.metadata))
        writer.finalize({}, {})
    with NILMDataset(path) as ds:
        assert ds.recording_names() == ["recording_0002", "recording_9999", "recording_10000"]
        assert ds.recording("recording_10000").number == 10000


def test_build_refuses_existing_output_without_overwrite(tmp_path):
    spec = importlib.util.spec_from_file_location("build_master", ROOT / "scripts" / "build_master.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    existing = tmp_path / "exists.h5"
    existing.write_bytes(b"")
    with pytest.raises(FileExistsError):
        module.build(tmp_path, tmp_path, existing, workers=1)
    assert existing.exists()


def test_marker_values_sign_aware():
    assert marker_values("[ 40178 225669]") == [40178, 225669]
    assert marker_values("[-5 7]") == [-5, 7]
    assert marker_values("[]") == []


def test_source_leaves_independent_of_extractor(extractor):
    for raw in list(extractor.raw_metadata.values())[::97]:
        parsed = json.loads(raw)
        body = parsed.get("meta", parsed)
        assert source_leaves(body) == plaid.flatten_leaves(body)


def test_rederived_flags_match_extractor_for_all_records(extractor):
    official = load_official(OFFICIAL_DIR)
    for source in extractor.sources:
        parsed = json.loads(extractor.raw_metadata[source])
        body = parsed.get("meta", parsed)
        n = 300000 if source.subset == plaid.AGGREGATED else 60000
        meta, appliances = extractor.build_metadata(source, n)
        flags, appliance_flags = expected_quality_flags(source.subset, body, n, official[source.subset].get(str(source.record_id)))
        assert sorted(meta["quality_flags"]) == flags
        assert [sorted(a.attrs["quality_flags"]) for a in appliances] == appliance_flags


def test_rederived_out_of_range_detects_negative():
    body = {
        "header": {"collection_time": "August, 2017"},
        "instances": {"status": "on-off"},
        "appliances": [{"on": "[-1]", "off": "[10]"}],
    }
    flags, appliance_flags = expected_quality_flags(plaid.AGGREGATED, body, 100, body)
    assert appliance_flags == [[plaid.FLAG_INDEX_OUT_OF_RANGE]]
    assert flags == [plaid.FLAG_INDEX_OUT_OF_RANGE]


@pytest.mark.parametrize(
    "value, status",
    [
        (0.0, "measured"),
        (-60.0, "measured"),
        (float("nan"), "measured"),
        (float("inf"), "measured"),
        (float("-inf"), "measured"),
        (None, "measured"),
        ("60", "measured"),
        (True, "measured"),
        (39.9, "measured"),
        (70.1, "measured"),
        (1000.0, "measured"),
        (60.0, MAINS_FREQUENCY_STATUS_MISSING),
        (60.0, ""),
        (60.0, None),
        (float("nan"), None),
    ],
)
def test_check_mains_frequency_rejects_invalid(value, status):
    with pytest.raises(ValueError):
        check_mains_frequency({"mains_frequency_hz": value, "mains_frequency_status": status})


@pytest.mark.parametrize("value", [40.0, 50.0, 60.0, 70.0, np.float64(59.98), 60])
def test_check_mains_frequency_accepts_plausible(value):
    check_mains_frequency({"mains_frequency_hz": value, "mains_frequency_status": "measured"})


def test_plaid_mains_values_unchanged(real_recording):
    assert real_recording.metadata["mains_frequency_hz"] == 60.0
    assert real_recording.metadata["mains_frequency_status"] == "documented nominal frequency \u2014 not measured"
    check_mains_frequency(real_recording.metadata)
