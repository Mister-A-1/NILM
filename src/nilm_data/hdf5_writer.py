"""Writer for the NILM master HDF5 file."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import h5py
import numpy as np

from .schema import (
    APPLIANCE_OFF_INDICES,
    APPLIANCE_ON_INDICES,
    APPLIANCES_GROUP,
    CURRENT,
    FILE_METADATA_GROUP,
    RECORDING_METADATA_GROUP,
    RECORDINGS_GROUP,
    SCHEMA_VERSION,
    VOLTAGE,
    WAVEFORM_UNITS,
    Recording,
    appliance_name,
    encode_attr,
    check_mains_frequency,
    missing_required_fields,
)

COMPRESSION = "gzip"
COMPRESSION_LEVEL = 4
MAX_CHUNK_SAMPLES = 1 << 17


def _write_attrs(obj: h5py.HLObject, attrs: dict[str, Any]) -> None:
    for name, value in attrs.items():
        obj.attrs[name] = encode_attr(name, value)


def _write_text(group: h5py.Group, name: str, text: str) -> None:
    group.create_dataset(name, data=text, dtype=h5py.string_dtype("utf-8"))


def _write_waveform(group: h5py.Group, name: str, data: np.ndarray) -> None:
    if data.ndim != 1 or data.dtype != np.float64 or data.size == 0:
        raise ValueError(f"{name} must be a non-empty 1-D float64 array")
    dataset = group.create_dataset(
        name,
        data=data,
        chunks=(min(data.size, MAX_CHUNK_SAMPLES),),
        compression=COMPRESSION,
        compression_opts=COMPRESSION_LEVEL,
        shuffle=True,
    )
    dataset.attrs["units"] = WAVEFORM_UNITS[name]


def write_recording(recordings: h5py.Group, recording: Recording) -> None:
    missing = missing_required_fields(recording.metadata)
    if missing:
        raise ValueError(f"{recording.name} lacks required fields: {missing}")
    try:
        check_mains_frequency(recording.metadata)
    except ValueError as exc:
        raise ValueError(f"{recording.name}: {exc}") from exc
    if recording.voltage.shape != recording.current.shape:
        raise ValueError(f"{recording.name}: voltage and current lengths differ")
    group = recordings.create_group(recording.name)
    _write_waveform(group, VOLTAGE, recording.voltage)
    _write_waveform(group, CURRENT, recording.current)
    metadata = group.create_group(RECORDING_METADATA_GROUP)
    _write_attrs(metadata, recording.metadata)
    if recording.appliances:
        appliances = metadata.create_group(APPLIANCES_GROUP)
        for index, appliance in enumerate(recording.appliances):
            item = appliances.create_group(appliance_name(index))
            _write_attrs(item, appliance.attrs)
            item.create_dataset(APPLIANCE_ON_INDICES, data=appliance.on_indices.astype(np.int64))
            item.create_dataset(APPLIANCE_OFF_INDICES, data=appliance.off_indices.astype(np.int64))


class MasterWriter:
    """Creates a new master file; refuses to overwrite an existing one."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._h5 = h5py.File(self.path, "w-")
        self._file_metadata = self._h5.create_group(FILE_METADATA_GROUP)
        _write_text(self._file_metadata, "schema_version", SCHEMA_VERSION)
        self._recordings = self._h5.create_group(RECORDINGS_GROUP)
        self.count = 0

    def add(self, recording: Recording) -> None:
        write_recording(self._recordings, recording)
        self.count += 1

    def finalize(self, dataset_info: dict[str, Any], creation_info: dict[str, Any]) -> None:
        _write_text(self._file_metadata, "dataset_info", json.dumps(dataset_info, ensure_ascii=False, indent=1))
        _write_text(self._file_metadata, "creation_info", json.dumps(creation_info, ensure_ascii=False, indent=1))

    def close(self) -> None:
        self._h5.close()

    def __enter__(self) -> "MasterWriter":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
