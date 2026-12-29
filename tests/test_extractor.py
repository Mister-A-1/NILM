import numpy as np
import pytest

from nilm_data import plaid_extractor as plaid
from nilm_data.validation import bit_equal, check_csv_structure

from conftest import RAW_DIR


def test_parse_marker_formats():
    assert plaid.parse_marker("[41149]").tolist() == [41149]
    assert plaid.parse_marker("[ 40178 225669]").tolist() == [40178, 225669]
    assert plaid.parse_marker("[40178 225669]").tolist() == [40178, 225669]
    empty = plaid.parse_marker("[]")
    assert empty.size == 0 and empty.dtype == np.int64


@pytest.mark.parametrize("raw", ["", "41149", "[1.5]", "[-3]", "[a]"])
def test_parse_marker_rejects_unknown(raw):
    with pytest.raises(ValueError):
        plaid.parse_marker(raw)


def test_parse_sampling_rate():
    assert plaid.parse_sampling_rate("30000Hz") == 30000.0
    with pytest.raises(ValueError):
        plaid.parse_sampling_rate("30 kHz")


def test_csv_parsing_is_correctly_rounded_and_column_order():
    content = b"0.1,-163.89\n-0.26,135.3386451\n0.00367899,-164.4572877\n"
    voltage, current = plaid.parse_csv_waveforms(content)
    assert voltage.tolist() == [float("-163.89"), float("135.3386451"), float("-164.4572877")]
    assert current.tolist() == [float("0.1"), float("-0.26"), float("0.00367899")]
    errors, reference = check_csv_structure(content)
    assert errors == []
    assert bit_equal(voltage, reference[:, 1].copy()) and bit_equal(current, reference[:, 0].copy())


@pytest.mark.parametrize(
    "content",
    [b"1.0,2.0\n\n3.0,4.0\n", b"1.0,2.0,3.0\n", b"1.0\n", b"1.0,abc\n", b"1.0,nan\n", b"1.0,2.0"],
)
def test_csv_structure_detects_problems(content):
    errors, _ = check_csv_structure(content)
    assert errors


def test_real_csv_parser_matches_python_float():
    for relative in ("submetered_new/1.csv", "submetered_new/1745.csv", "aggregated/0.csv"):
        content = (RAW_DIR / relative).read_bytes()
        errors, reference = check_csv_structure(content)
        assert errors == []
        voltage, current = plaid.parse_csv_waveforms(content)
        assert bit_equal(voltage, reference[:, 1].copy())
        assert bit_equal(current, reference[:, 0].copy())


def test_sources_numbering(extractor):
    sources = extractor.sources
    assert len(sources) == 2452
    assert [s.number for s in sources] == list(range(1, 2453))
    sub = [s for s in sources if s.subset == plaid.SUBMETERED]
    agg = [s for s in sources if s.subset == plaid.AGGREGATED]
    assert [s.record_id for s in sub] == list(range(1, 1877))
    assert [s.record_id for s in agg] == list(range(0, 576))
    assert agg[0].number == 1877 and agg[-1].number == 2452


def _source(extractor, subset, record_id):
    return next(s for s in extractor.sources if s.subset == subset and s.record_id == record_id)


def test_submetered_metadata(extractor):
    source = _source(extractor, plaid.SUBMETERED, 1)
    meta, appliances = extractor.build_metadata(source, 60000)
    assert appliances == []
    assert meta["labels"] == ["Compact Fluorescent Lamp"]
    assert meta["recording_type"] == "single" and meta["n_appliances"] == 1
    assert meta["sampling_rate_hz"] == 30000.0 and meta["sampling_rate_raw"] == "30000Hz"
    assert meta["mains_frequency_hz"] == 60.0
    assert plaid.FLAG_CALIBRATION_2013 in meta["quality_flags"]
    assert meta["source_raw_metadata"] == extractor.raw_metadata[source]
    assert {"field": "appliance.brand", "status": "empty"} in meta["missing_fields"]
    assert {"field": "appliance.appliance_notes", "status": "absent"} in meta["missing_fields"]
    assert meta["appliance.notes"] == ""


def test_appliance_notes_key_kept_separate(extractor):
    meta, _ = extractor.build_metadata(_source(extractor, plaid.SUBMETERED, 1745), 21000)
    assert "appliance.appliance_notes" in meta and "appliance.notes" not in meta
    assert {"field": "appliance.notes", "status": "absent"} in meta["missing_fields"]
    assert plaid.FLAG_CALIBRATION_2013 not in meta["quality_flags"]


def test_aggregated_markers_kept_and_flagged(extractor):
    meta, appliances = extractor.build_metadata(_source(extractor, plaid.AGGREGATED, 360), 300000)
    assert meta["labels"] == ["Fan", "Coffee maker"]
    assert appliances[0].off_indices.tolist() == [357776]
    assert appliances[0].attrs["off"] == "[357776]"
    assert plaid.FLAG_INDEX_OUT_OF_RANGE in appliances[0].attrs["quality_flags"]
    for flag in (plaid.FLAG_INDEX_OUT_OF_RANGE, plaid.FLAG_STATUS_MISMATCH, plaid.FLAG_OFFICIAL_CONFLICT):
        assert flag in meta["quality_flags"]


def test_official_metadata_flags(extractor):
    meta0, _ = extractor.build_metadata(_source(extractor, plaid.AGGREGATED, 0), 300000)
    meta1, _ = extractor.build_metadata(_source(extractor, plaid.AGGREGATED, 1), 300000)
    assert plaid.FLAG_OFFICIAL_ABSENT in meta0["quality_flags"]
    assert not {plaid.FLAG_OFFICIAL_ABSENT, plaid.FLAG_OFFICIAL_CONFLICT} & set(meta1["quality_flags"])


def test_empty_off_marker_flag(extractor):
    flagged = []
    for source in extractor.sources:
        if source.subset == plaid.AGGREGATED:
            meta, _ = extractor.build_metadata(source, 10**9)
            if plaid.FLAG_EMPTY_OFF in meta["quality_flags"]:
                flagged.append(source.record_id)
    assert len(flagged) == 1
