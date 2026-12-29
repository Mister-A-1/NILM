"""Extraction of PLAID recordings into the source-independent schema."""

from __future__ import annotations

import io
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator

import h5py
import numpy as np

from .schema import (
    RECORDING_TYPE_MULTI,
    RECORDING_TYPE_SINGLE,
    Appliance,
    Recording,
)

SOURCE_DATASET = "PLAID"
SUBMETERED = "submetered"
AGGREGATED = "aggregated"
SUBSETS = (SUBMETERED, AGGREGATED)
CSV_DIRS = {SUBMETERED: "submetered_new", AGGREGATED: "aggregated"}
SOURCE_HDF5_NAME = "plaid_new_.hdf5"
OFFICIAL_METADATA_FILES = {
    SUBMETERED: "metadata_submetered.json",
    AGGREGATED: "metadata_aggregated.json",
}
OFFICIAL_METADATA_MD5 = {
    SUBMETERED: "d9ff7b76fd5ea837f9694b360bb200d3",
    AGGREGATED: "4874a53e3235fe03ff0177bd5e287f49",
}

MAINS_FREQUENCY_HZ = 60.0
MAINS_FREQUENCY_STATUS = "documented nominal frequency — not measured"

CALIBRATION_2013_COLLECTION_TIME = "July, 2013"

FLAG_CALIBRATION_2013 = "calibration_warning_2013"
FLAG_OFFICIAL_CONFLICT = "metadata_conflicts_with_official_online_metadata"
FLAG_OFFICIAL_ABSENT = "absent_from_official_online_metadata"
FLAG_INDEX_OUT_OF_RANGE = "on_off_index_out_of_range"
FLAG_STATUS_MISMATCH = "status_event_count_mismatch"
FLAG_EMPTY_ON = "empty_on_marker"
FLAG_EMPTY_OFF = "empty_off_marker"

_SAMPLING_RE = re.compile(r"^(\d+(?:\.\d+)?)Hz$")
_MARKER_RE = re.compile(r"^\[\s*(\d+(?:\s+\d+)*)?\s*\]$")


@dataclass(frozen=True)
class PlaidSource:
    subset: str
    record_id: int
    number: int

    @property
    def original_filename(self) -> str:
        return f"{CSV_DIRS[self.subset]}/{self.record_id}.csv"

    @property
    def hdf5_key(self) -> str:
        return f"{self.subset}/{self.record_id}"


def _csv_ids(raw_dir: Path, subset: str) -> list[int]:
    directory = raw_dir / CSV_DIRS[subset]
    ids = []
    for path in directory.iterdir():
        if path.suffix != ".csv" or not path.stem.isdigit():
            raise ValueError(f"Unexpected file in {directory}: {path.name}")
        ids.append(int(path.stem))
    return sorted(ids)


def list_sources(raw_dir: Path) -> list[PlaidSource]:
    raw_dir = Path(raw_dir)
    sources = []
    with h5py.File(raw_dir / SOURCE_HDF5_NAME, "r") as h5:
        for subset in SUBSETS:
            csv_ids = _csv_ids(raw_dir, subset)
            h5_ids = sorted(int(key) for key in h5[subset].keys())
            if csv_ids != h5_ids:
                raise ValueError(f"CSV and HDF5 record IDs differ for subset {subset}")
            for record_id in csv_ids:
                sources.append(PlaidSource(subset, record_id, len(sources) + 1))
    return sources


def parse_csv_waveforms(content: bytes) -> tuple[np.ndarray, np.ndarray]:
    """Return (voltage, current) from PLAID CSV bytes (col 1 current, col 2 voltage)."""
    data = np.loadtxt(io.BytesIO(content), delimiter=",", dtype=np.float64, ndmin=2)
    if data.shape[1] != 2:
        raise ValueError(f"Expected 2 columns, found {data.shape[1]}")
    return np.ascontiguousarray(data[:, 1]), np.ascontiguousarray(data[:, 0])


def read_csv_waveforms(path: Path) -> tuple[np.ndarray, np.ndarray]:
    return parse_csv_waveforms(Path(path).read_bytes())


def parse_sampling_rate(raw: str) -> float:
    match = _SAMPLING_RE.match(raw)
    if match is None:
        raise ValueError(f"Unrecognised sampling frequency: {raw!r}")
    return float(match.group(1))


def parse_marker(raw: str) -> np.ndarray:
    match = _MARKER_RE.match(raw)
    if match is None:
        raise ValueError(f"Unrecognised ON/OFF marker: {raw!r}")
    values = match.group(1)
    return np.array(values.split() if values else [], dtype=np.int64)


def flatten_leaves(obj: Any, prefix: str = "") -> dict[str, Any]:
    leaves: dict[str, Any] = {}
    for key, value in obj.items():
        path = f"{prefix}{key}"
        if isinstance(value, dict):
            leaves.update(flatten_leaves(value, f"{path}."))
        elif not isinstance(value, list):
            leaves[path] = value
    return leaves


def metadata_body(subset: str, raw: dict[str, Any]) -> dict[str, Any]:
    return raw["meta"] if subset == AGGREGATED else raw


def status_event_counts(status: str) -> tuple[int, int]:
    tokens = status.split("-")
    return tokens.count("on"), tokens.count("off")


class PlaidExtractor:
    """Builds schema recordings from PLAID CSV waveforms and local HDF5 metadata."""

    def __init__(self, raw_dir: Path, official_metadata_dir: Path):
        self.raw_dir = Path(raw_dir)
        self.sources = list_sources(self.raw_dir)
        self.raw_metadata = self._read_raw_metadata()
        self.official = {
            subset: json.loads((Path(official_metadata_dir) / name).read_text("utf-8"))
            for subset, name in OFFICIAL_METADATA_FILES.items()
        }
        self.field_union = self._field_union()

    def _read_raw_metadata(self) -> dict[PlaidSource, str]:
        with h5py.File(self.raw_dir / SOURCE_HDF5_NAME, "r") as h5:
            return {source: h5[source.hdf5_key].attrs["metadata"] for source in self.sources}

    def _field_union(self) -> dict[str, tuple[list[str], list[str]]]:
        union: dict[str, tuple[set[str], set[str]]] = {s: (set(), set()) for s in SUBSETS}
        for source, raw in self.raw_metadata.items():
            body = metadata_body(source.subset, json.loads(raw))
            union[source.subset][0].update(flatten_leaves(body))
            for appliance in body.get("appliances", []):
                union[source.subset][1].update(appliance)
        return {s: (sorted(r), sorted(a)) for s, (r, a) in union.items()}

    def csv_path(self, source: PlaidSource) -> Path:
        return self.raw_dir / source.original_filename

    def official_flags(self, source: PlaidSource, body: dict[str, Any]) -> list[str]:
        official = self.official[source.subset].get(str(source.record_id))
        if official is None:
            return [FLAG_OFFICIAL_ABSENT]
        return [] if official == body else [FLAG_OFFICIAL_CONFLICT]

    def missing_fields(self, subset: str, body: dict[str, Any]) -> list[dict[str, str]]:
        record_paths, appliance_keys = self.field_union[subset]
        leaves = flatten_leaves(body)
        missing = [_missing(path, leaves) for path in record_paths]
        for index, appliance in enumerate(body.get("appliances", [])):
            missing += [_missing(key, appliance, f"appliances[{index}].") for key in appliance_keys]
        return [entry for entry in missing if entry is not None]

    def build_metadata(
        self, source: PlaidSource, n_samples: int
    ) -> tuple[dict[str, Any], list[Appliance]]:
        raw = self.raw_metadata[source]
        parsed = json.loads(raw)
        if source.subset == AGGREGATED and parsed["id"] != source.record_id:
            raise ValueError(f"Metadata id {parsed['id']} does not match {source.hdf5_key}")
        body = metadata_body(source.subset, parsed)
        header = body["header"]
        flags: list[str] = []
        if header.get("collection_time") == CALIBRATION_2013_COLLECTION_TIME:
            flags.append(FLAG_CALIBRATION_2013)
        flags += self.official_flags(source, body)

        if source.subset == SUBMETERED:
            labels = [body["appliance"]["type"]]
            appliances: list[Appliance] = []
        else:
            appliances = [_build_appliance(a, n_samples) for a in body["appliances"]]
            labels = [a["type"] for a in body["appliances"]]
            flags += _aggregated_flags(body, appliances)

        metadata: dict[str, Any] = {
            "source_dataset": SOURCE_DATASET,
            "source_subset": source.subset,
            "source_record_id": source.record_id,
            "original_filename": source.original_filename,
            "sampling_rate_hz": parse_sampling_rate(header["sampling_frequency"]),
            "sampling_rate_raw": header["sampling_frequency"],
            "mains_frequency_hz": MAINS_FREQUENCY_HZ,
            "mains_frequency_status": MAINS_FREQUENCY_STATUS,
            "n_samples": n_samples,
            "n_appliances": len(labels),
            "recording_type": RECORDING_TYPE_SINGLE if source.subset == SUBMETERED else RECORDING_TYPE_MULTI,
            "labels": labels,
            "missing_fields": self.missing_fields(source.subset, body),
            "quality_flags": flags,
            "source_raw_metadata": raw,
            "source_metadata_ref": f"{SOURCE_HDF5_NAME}:/{source.hdf5_key}@metadata",
        }
        if "location" in body:
            metadata["location"] = body["location"]
        if "collection_time" in header:
            metadata["collection_time"] = header["collection_time"]
        for path, value in flatten_leaves(body).items():
            if path not in ("location", "header.collection_time", "header.sampling_frequency"):
                metadata[path] = value
        return metadata, appliances

    def extract(self, source: PlaidSource) -> Recording:
        voltage, current = read_csv_waveforms(self.csv_path(source))
        metadata, appliances = self.build_metadata(source, voltage.shape[0])
        return Recording(source.number, voltage, current, metadata, appliances)

    def iter_recordings(self) -> Iterator[Recording]:
        for source in self.sources:
            yield self.extract(source)


def _missing(key: str, values: dict[str, Any], prefix: str = "") -> dict[str, str] | None:
    if key not in values:
        return {"field": prefix + key, "status": "absent"}
    if values[key] == "":
        return {"field": prefix + key, "status": "empty"}
    return None


def _build_appliance(source: dict[str, Any], n_samples: int) -> Appliance:
    on = parse_marker(source["on"])
    off = parse_marker(source["off"])
    flags = []
    if np.any((on < 0) | (on >= n_samples)) or np.any((off < 0) | (off >= n_samples)):
        flags.append(FLAG_INDEX_OUT_OF_RANGE)
    if on.size == 0:
        flags.append(FLAG_EMPTY_ON)
    if off.size == 0:
        flags.append(FLAG_EMPTY_OFF)
    attrs = dict(source)
    attrs["quality_flags"] = flags
    return Appliance(attrs, on, off)


def _aggregated_flags(body: dict[str, Any], appliances: list[Appliance]) -> list[str]:
    flags = []
    appliance_flags = {flag for a in appliances for flag in a.attrs["quality_flags"]}
    for flag in (FLAG_INDEX_OUT_OF_RANGE, FLAG_EMPTY_ON, FLAG_EMPTY_OFF):
        if flag in appliance_flags:
            flags.append(flag)
    n_on, n_off = status_event_counts(body["instances"]["status"])
    if n_on != sum(a.on_indices.size for a in appliances) or n_off != sum(
        a.off_indices.size for a in appliances
    ):
        flags.append(FLAG_STATUS_MISMATCH)
    return flags


def source_info() -> dict[str, Any]:
    return {
        "name": SOURCE_DATASET,
        "full_name": "Plug-Load Appliance Identification Dataset",
        "version": "PLAID 2018 (figshare article 10084619, version 2; local files plaid_new_.hdf5, submetered_new/, aggregated/)",
        "doi": "10.6084/m9.figshare.10084619.v2",
        "url": "https://figshare.com/articles/dataset/PLAID_-_A_Voltage_and_Current_Measurement_Dataset_for_Plug_Load_Appliance_Identification_in_Households/10084619",
        "reference": "Medico R. et al. (2020). A voltage and current measurement dataset for plug load appliance identification in households. Scientific Data 7, 49. doi:10.1038/s41597-020-0389-7",
        "license": "Not stated in the figshare API record of the dataset; the associated Scientific Data article is CC BY 4.0",
        "subsets": {
            SUBMETERED: {"csv_dir": CSV_DIRS[SUBMETERED], "recording_type": RECORDING_TYPE_SINGLE},
            AGGREGATED: {"csv_dir": CSV_DIRS[AGGREGATED], "recording_type": RECORDING_TYPE_MULTI},
        },
        "csv_columns": {"1": "current (A)", "2": "voltage (V)"},
        "metadata_source": f"JSON string attribute 'metadata' of each dataset in local {SOURCE_HDF5_NAME}",
        "official_online_metadata": {
            "files": OFFICIAL_METADATA_FILES,
            "md5": OFFICIAL_METADATA_MD5,
            "origin": "figshare article 10084619 v2 (downloaded copies in datasets/reference/plaid_figshare_10084619_v2)",
        },
    }


def known_issues() -> list[dict[str, str]]:
    return [
        {
            "issue": "waveform_source",
            "decision": "Waveforms are parsed from the CSV files with a correctly rounded decimal-to-float64 parser (numpy.loadtxt). "
            f"{SOURCE_HDF5_NAME} stores the same samples with differences of up to 2 ULP (max abs diff 2.84e-14); it is used only for metadata.",
        },
        {
            "issue": "metadata_source",
            "decision": f"Metadata comes verbatim from the local {SOURCE_HDF5_NAME} 'metadata' attributes, which are self-consistent with the waveforms. "
            f"Aggregated records whose metadata differ from the official online metadata_aggregated.json are flagged '{FLAG_OFFICIAL_CONFLICT}' "
            f"(observed for aggregated IDs 325-473; the local entries match other official keys, i.e. the online file appears permuted). "
            f"Aggregated ID 0 is absent from the online file and is flagged '{FLAG_OFFICIAL_ABSENT}'.",
        },
        {
            "issue": "mains_frequency",
            "decision": f"mains_frequency_hz = {MAINS_FREQUENCY_HZ} is the documented nominal US mains frequency, not a measurement. "
            "No waveform-derived frequency estimate is stored.",
        },
        {
            "issue": "on_off_markers",
            "decision": "Aggregated ON/OFF markers are kept exactly as supplied (raw strings and parsed int64 indices), never clipped or dropped. "
            f"Flags: '{FLAG_INDEX_OUT_OF_RANGE}' (index outside [0, n_samples)), '{FLAG_STATUS_MISMATCH}' "
            "(count of 'on'/'off' tokens in instances.status differs from the number of ON/OFF markers), "
            f"'{FLAG_EMPTY_ON}', '{FLAG_EMPTY_OFF}'.",
        },
        {
            "issue": "aggregated_load_field",
            "decision": "The aggregated appliance 'load' field is preserved verbatim but is considered unreliable; it is not reinterpreted.",
        },
        {
            "issue": "notes_keys",
            "decision": "Submetered records use either 'appliance.notes' (IDs 1-1744) or 'appliance.appliance_notes' (IDs 1745-1876); both are kept as separate keys as supplied. "
            "Values such as manufacture_year '7/3/1905' are kept as-is.",
        },
        {
            "issue": "calibration_2013",
            "decision": f"Records collected '{CALIBRATION_2013_COLLECTION_TIME}' carry the official note 'some instances are not well calibrated, meta data are not complete' "
            f"and are flagged '{FLAG_CALIBRATION_2013}'. No records are filtered.",
        },
        {
            "issue": "metadata_paths",
            "decision": "Source fields are stored as attributes named by their dotted JSON path relative to the record body "
            "(the 'meta' object for aggregated records). missing_fields lists paths that are absent (relative to the union of paths in the subset) or empty strings.",
        },
    ]
