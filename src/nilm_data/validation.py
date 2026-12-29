"""Full-dataset validation of the master file against the raw PLAID files."""

from __future__ import annotations

import hashlib
import json
import re
from multiprocessing import Pool
from pathlib import Path
from typing import Any

import h5py
import numpy as np

from . import plaid_extractor as plaid
from .loader import NILMDataset
from .schema import REQUIRED_FIELDS, SCHEMA_VERSION, WAVEFORM_UNITS, check_mains_frequency, missing_required_fields

CSV_ALPHABET = frozenset(b"0123456789.-+eE,\n")
_INT_RE = re.compile(r"-?\d+")
_MAPPED_PATHS = ("location", "header.collection_time", "header.sampling_frequency")


def check_csv_structure(content: bytes) -> tuple[list[str], np.ndarray | None]:
    """Strictly validate PLAID CSV bytes; return (errors, values parsed with Python float())."""
    errors = []
    alphabet = set(content)
    if not alphabet <= CSV_ALPHABET:
        errors.append(f"unexpected bytes {sorted(bytes([b]) for b in alphabet - CSV_ALPHABET)}")
    if alphabet & set(b"eE"):
        errors.append("exponent notation present")
    lines = content.split(b"\n")
    if lines and lines[-1] == b"":
        lines.pop()
    else:
        errors.append("no trailing newline")
    if not lines:
        return errors + ["empty file"], None
    blank = sum(1 for line in lines if line == b"")
    if blank:
        errors.append(f"{blank} blank lines")
    bad = sum(1 for line in lines if line.count(b",") != 1)
    if bad:
        errors.append(f"{bad} lines without exactly 2 columns")
    if errors:
        return errors, None
    try:
        values = np.array([float(token) for line in lines for token in line.split(b",")])
    except ValueError as exc:
        return [f"non-numeric value: {exc}"], None
    values = values.reshape(-1, 2)
    if not np.all(np.isfinite(values)):
        errors.append("NaN or inf present")
    return errors, values


def source_leaves(obj: dict, prefix: str = "") -> dict[str, Any]:
    """Dotted-path scalar leaves of a JSON object, skipping lists (independent of the extractor)."""
    out: dict[str, Any] = {}
    stack = [(prefix, obj)]
    while stack:
        base, node = stack.pop()
        for key, value in node.items():
            if isinstance(value, dict):
                stack.append((f"{base}{key}.", value))
            elif not isinstance(value, list):
                out[f"{base}{key}"] = value
    return out


def marker_values(raw: str) -> list[int]:
    return [int(v) for v in _INT_RE.findall(raw)]


def expected_quality_flags(
    subset: str, body: dict, n_rows: int, official: dict | None
) -> tuple[list[str], list[list[str]]]:
    """Re-derive recording- and appliance-level flags from raw metadata as unordered checks."""
    flags = set()
    if body["header"].get("collection_time") == "July, 2013":
        flags.add(plaid.FLAG_CALIBRATION_2013)
    if official is None:
        flags.add(plaid.FLAG_OFFICIAL_ABSENT)
    elif official != body:
        flags.add(plaid.FLAG_OFFICIAL_CONFLICT)
    appliance_flags = []
    total_on = total_off = 0
    for appliance in body.get("appliances", []):
        on, off = marker_values(appliance["on"]), marker_values(appliance["off"])
        total_on, total_off = total_on + len(on), total_off + len(off)
        own = set()
        if any(not 0 <= v < n_rows for v in on + off):
            own.add(plaid.FLAG_INDEX_OUT_OF_RANGE)
        if not on:
            own.add(plaid.FLAG_EMPTY_ON)
        if not off:
            own.add(plaid.FLAG_EMPTY_OFF)
        flags |= own
        appliance_flags.append(sorted(own))
    if subset == plaid.AGGREGATED:
        tokens = body["instances"]["status"].split("-")
        if tokens.count("on") != total_on or tokens.count("off") != total_off:
            flags.add(plaid.FLAG_STATUS_MISMATCH)
    return sorted(flags), appliance_flags


def check_master_basic(path: Path, expected_count: int) -> None:
    """Light structural check of a freshly written master file; raises ValueError on failure."""
    with NILMDataset(path) as ds:
        if ds.schema_version != SCHEMA_VERSION:
            raise ValueError(f"schema_version {ds.schema_version!r} != {SCHEMA_VERSION!r}")
        if len(ds) != expected_count:
            raise ValueError(f"{len(ds)} recordings written, {expected_count} expected")
        if not isinstance(ds.dataset_info, dict) or not isinstance(ds.creation_info, dict):
            raise ValueError("dataset_info and creation_info must be JSON objects")
        for name in ds.recording_names():
            meta = ds.metadata(name)
            missing = missing_required_fields(meta)
            if missing:
                raise ValueError(f"{name} lacks required fields {missing}")
            check_mains_frequency(meta)


def bit_equal(a: np.ndarray, b: np.ndarray) -> bool:
    return a.dtype == b.dtype == np.float64 and a.shape == b.shape and np.array_equal(
        a.view(np.uint64), b.view(np.uint64)
    )


def _ulp_distance(a: np.ndarray, b: np.ndarray) -> int:
    ia, ib = a.view(np.int64), b.view(np.int64)
    ia = np.where(ia < 0, np.int64(-(2**63)) - ia, ia)
    ib = np.where(ib < 0, np.int64(-(2**63)) - ib, ib)
    return int(np.abs(ia - ib).max()) if a.size else 0


def check_metadata(
    meta: dict, appliances: list, subset: str, raw: str, n_rows: int, official: dict | None
) -> list[str]:
    errors = []
    missing = [f for f in REQUIRED_FIELDS if f not in meta]
    if missing:
        errors.append(f"missing required fields {missing}")
    if meta.get("source_raw_metadata") != raw:
        errors.append("source_raw_metadata differs from source string")
    parsed = json.loads(raw)
    body = parsed["meta"] if subset == plaid.AGGREGATED else parsed
    header = body["header"]
    expected = {
        "source_dataset": "PLAID",
        "sampling_rate_raw": header["sampling_frequency"],
        "sampling_rate_hz": float(header["sampling_frequency"].removesuffix("Hz")),
        "mains_frequency_hz": 60.0,
        "mains_frequency_status": "documented nominal frequency — not measured",
        "n_samples": n_rows,
        "location": body.get("location"),
        "collection_time": header.get("collection_time"),
    }
    if subset == plaid.SUBMETERED:
        expected.update(labels=[body["appliance"]["type"]], n_appliances=1, recording_type="single")
    else:
        if parsed["id"] != meta.get("source_record_id"):
            errors.append("aggregated id differs from source_record_id")
        expected.update(
            labels=[a["type"] for a in body["appliances"]],
            n_appliances=len(body["appliances"]),
            recording_type="multi",
        )
    for key, value in expected.items():
        if meta.get(key) != value:
            errors.append(f"{key}: {meta.get(key)!r} != {value!r}")

    leaves = source_leaves(body)
    for path, value in leaves.items():
        if path not in _MAPPED_PATHS:
            if meta.get(path) != value:
                errors.append(f"field {path} differs from source")

    source_appliances = body.get("appliances", [])
    if len(appliances) != len(source_appliances):
        errors.append("appliance count differs")
    for stored, source in zip(appliances, source_appliances):
        for key, value in source.items():
            if stored.attrs.get(key) != value:
                errors.append(f"appliance field {key} differs from source")
        for key, indices in (("on", stored.on_indices), ("off", stored.off_indices)):
            expected_idx = marker_values(source[key])
            if indices.dtype != np.int64 or indices.tolist() != expected_idx:
                errors.append(f"appliance {key} indices differ from source")

    empty = {p for p, v in leaves.items() if v == ""}
    for i, a in enumerate(source_appliances):
        empty |= {f"appliances[{i}].{k}" for k, v in a.items() if v == ""}
    listed = {m["field"]: m["status"] for m in meta.get("missing_fields", [])}
    if {f for f, s in listed.items() if s == "empty"} != empty:
        errors.append("missing_fields (empty) inconsistent with source")
    for field, status in listed.items():
        if status == "absent" and (field in leaves or field.startswith("appliances[")):
            errors.append(f"missing_fields lists present field {field} as absent")

    flags, appliance_flags = expected_quality_flags(subset, body, n_rows, official)
    if sorted(meta.get("quality_flags", [])) != flags:
        errors.append(f"quality_flags {meta.get('quality_flags')} != re-derived {flags}")
    if [sorted(a.attrs.get("quality_flags", [])) for a in appliances] != appliance_flags:
        errors.append("appliance quality_flags differ from re-derived flags")
    return errors


_STATE: dict[str, Any] = {}


def load_official(official_dir: Path) -> dict[str, dict]:
    return {
        subset: json.loads((Path(official_dir) / name).read_text("utf-8"))
        for subset, name in plaid.OFFICIAL_METADATA_FILES.items()
    }


def _init_worker(master: str, source_h5: str, official_dir: str) -> None:
    _STATE["master"] = NILMDataset(master)
    _STATE["source"] = h5py.File(source_h5, "r")
    _STATE["official"] = load_official(Path(official_dir))


def validate_recording(task: tuple[str, str, str, str, str]) -> dict[str, Any]:
    name, subset, record_id, csv_path, expected_sha = task
    master: NILMDataset = _STATE["master"]
    source: h5py.File = _STATE["source"]
    result: dict[str, Any] = {"name": name, "errors": []}
    errors = result["errors"]

    content = Path(csv_path).read_bytes()
    result["raw_sha256_unchanged"] = hashlib.sha256(content).hexdigest() == expected_sha
    structure_errors, reference = check_csv_structure(content)
    result["csv_errors"] = structure_errors
    if reference is None:
        errors.append("csv structure check failed")
        return result
    ref_current, ref_voltage = reference[:, 0].copy(), reference[:, 1].copy()
    result["n_rows"] = reference.shape[0]

    loaded_voltage, loaded_current = plaid.parse_csv_waveforms(content)
    result["parser_bit_exact"] = bit_equal(loaded_voltage, ref_voltage) and bit_equal(
        loaded_current, ref_current
    )

    voltage, current = master.waveforms(name)
    result["master_bit_exact"] = bit_equal(voltage, ref_voltage) and bit_equal(current, ref_current)
    if master.waveform_units(name) != WAVEFORM_UNITS:
        errors.append("waveform units attributes wrong")

    source_data = source[f"{subset}/{record_id}"][()]
    if source_data.shape != (reference.shape[0], 2):
        errors.append(f"plaid_new_.hdf5 shape {source_data.shape} != CSV ({reference.shape[0]}, 2)")
    else:
        stacked = np.column_stack([ref_current, ref_voltage])
        result["source_h5_max_abs_diff"] = float(np.abs(source_data - stacked).max())
        result["source_h5_n_diff"] = int(np.count_nonzero(source_data != stacked))
        result["source_h5_max_ulp"] = _ulp_distance(source_data.ravel(), stacked.ravel())

    meta = master.metadata(name)
    raw = source[f"{subset}/{record_id}"].attrs["metadata"]
    official = _STATE["official"][subset].get(record_id)
    errors += check_metadata(meta, master.appliances(name), subset, raw, reference.shape[0], official)
    if meta.get("source_subset") != subset or str(meta.get("source_record_id")) != record_id:
        errors.append("source mapping differs")
    if meta.get("original_filename") != f"{plaid.CSV_DIRS[subset]}/{record_id}.csv":
        errors.append("original_filename differs")
    return result


def build_tasks(master_path: Path, raw_dir: Path) -> list[tuple[str, str, str, str, str]]:
    with NILMDataset(master_path) as master:
        hashes = {f["path"]: f["sha256"] for f in master.creation_info["source_files"]}
        tasks = []
        for name in master.recording_names():
            meta = master.metadata(name)
            filename = meta["original_filename"]
            sha = next(v for k, v in hashes.items() if k.endswith("/plaid/" + filename))
            tasks.append(
                (name, meta["source_subset"], str(meta["source_record_id"]), str(raw_dir / filename), sha)
            )
    return tasks


def run_full_validation(
    master_path: Path, raw_dir: Path, official_dir: Path, workers: int = 8, names: list[str] | None = None
) -> list[dict[str, Any]]:
    tasks = build_tasks(master_path, raw_dir)
    if names is not None:
        tasks = [t for t in tasks if t[0] in set(names)]
    initargs = (str(master_path), str(Path(raw_dir) / plaid.SOURCE_HDF5_NAME), str(official_dir))
    with Pool(workers, initializer=_init_worker, initargs=initargs) as pool:
        return pool.map(validate_recording, tasks, chunksize=4)
