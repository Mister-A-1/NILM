"""Source-independent schema of the NILM master HDF5 file."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

import numpy as np

SCHEMA_VERSION = "1.0.0"

RECORDINGS_GROUP = "recordings"
FILE_METADATA_GROUP = "metadata"
RECORDING_METADATA_GROUP = "metadata"
APPLIANCES_GROUP = "appliances"

VOLTAGE = "voltage"
CURRENT = "current"
WAVEFORM_UNITS = {VOLTAGE: "V", CURRENT: "A"}

MAINS_FREQUENCY_UNKNOWN = float("nan")
MAINS_FREQUENCY_STATUS_MISSING = "missing"
MAINS_FREQUENCY_RANGE_HZ = (40.0, 70.0)

RECORDING_TYPE_SINGLE = "single"
RECORDING_TYPE_MULTI = "multi"

REQUIRED_FIELDS = (
    "source_dataset",
    "source_subset",
    "source_record_id",
    "original_filename",
    "sampling_rate_hz",
    "sampling_rate_raw",
    "mains_frequency_hz",
    "mains_frequency_status",
    "n_samples",
    "n_appliances",
    "recording_type",
    "labels",
    "missing_fields",
    "quality_flags",
    "source_raw_metadata",
)

JSON_FIELDS = frozenset({"labels", "missing_fields", "quality_flags"})

APPLIANCE_ON_INDICES = "on_indices"
APPLIANCE_OFF_INDICES = "off_indices"


def recording_name(number: int) -> str:
    """Zero-padded to at least 4 digits; order recordings with recording_number()."""
    return f"recording_{number:04d}"


def recording_number(name: str) -> int:
    return int(name.rsplit("_", 1)[1])


def appliance_name(index: int) -> str:
    return f"appliance_{index:02d}"


@dataclass
class Appliance:
    attrs: dict[str, Any]
    on_indices: np.ndarray
    off_indices: np.ndarray


@dataclass
class Recording:
    number: int
    voltage: np.ndarray
    current: np.ndarray
    metadata: dict[str, Any]
    appliances: list[Appliance] = field(default_factory=list)

    @property
    def name(self) -> str:
        return recording_name(self.number)


def missing_required_fields(metadata: dict[str, Any]) -> list[str]:
    return [name for name in REQUIRED_FIELDS if name not in metadata]


def check_mains_frequency(metadata: dict[str, Any]) -> None:
    """Raise ValueError unless the mains frequency is a plausible finite value or NaN with status 'missing'.

    Known values must be real numbers within MAINS_FREQUENCY_RANGE_HZ (40-70 Hz, which covers 50 Hz and 60 Hz grids)
    with a non-empty status other than 'missing'.
    """
    value = metadata.get("mains_frequency_hz")
    status = metadata.get("mains_frequency_status")
    if isinstance(value, bool) or not isinstance(value, (int, float, np.integer, np.floating)):
        raise ValueError(f"mains_frequency_hz must be numeric, got {value!r}")
    if not isinstance(status, str) or not status:
        raise ValueError(f"mains_frequency_status must be a non-empty string, got {status!r}")
    if status == MAINS_FREQUENCY_STATUS_MISSING:
        if not np.isnan(value):
            raise ValueError("mains_frequency_hz must be NaN when status is 'missing'")
        return
    low, high = MAINS_FREQUENCY_RANGE_HZ
    if not np.isfinite(value) or not low <= value <= high:
        raise ValueError(f"mains_frequency_hz {value!r} outside plausible range {low}-{high} Hz")


def mains_frequency_consistent(metadata: dict[str, Any]) -> bool:
    try:
        check_mains_frequency(metadata)
    except ValueError:
        return False
    return True


def encode_attr(name: str, value: Any) -> Any:
    if name in JSON_FIELDS:
        return json.dumps(value, ensure_ascii=False)
    return value


def decode_attr(name: str, value: Any) -> Any:
    if isinstance(value, bytes):
        value = value.decode("utf-8")
    if isinstance(value, np.generic):
        value = value.item()
    if name in JSON_FIELDS:
        return json.loads(value)
    return value
