"""Read-only access to the NILM master HDF5 file."""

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
    VOLTAGE,
    Appliance,
    Recording,
    decode_attr,
    recording_number,
)


def _read_attrs(obj: h5py.HLObject) -> dict[str, Any]:
    return {name: decode_attr(name, value) for name, value in obj.attrs.items()}


def _read_text(dataset: h5py.Dataset) -> str:
    value = dataset[()]
    return value.decode("utf-8") if isinstance(value, bytes) else value


class NILMDataset:
    """Read-only view of a master file. Use as a context manager or call close()."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._h5 = h5py.File(self.path, "r")
        self._recordings = self._h5[RECORDINGS_GROUP]
        self._index: dict[str, dict[str, Any]] | None = None

    def close(self) -> None:
        self._h5.close()

    def __enter__(self) -> "NILMDataset":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def __len__(self) -> int:
        return len(self._recordings)

    def __contains__(self, name: str) -> bool:
        return name in self._recordings

    @property
    def schema_version(self) -> str:
        return _read_text(self._h5[FILE_METADATA_GROUP]["schema_version"])

    @property
    def dataset_info(self) -> dict[str, Any]:
        return json.loads(_read_text(self._h5[FILE_METADATA_GROUP]["dataset_info"]))

    @property
    def creation_info(self) -> dict[str, Any]:
        return json.loads(_read_text(self._h5[FILE_METADATA_GROUP]["creation_info"]))

    def recording_names(self) -> list[str]:
        return sorted(self._recordings.keys(), key=recording_number)

    def metadata(self, name: str) -> dict[str, Any]:
        return _read_attrs(self._recordings[name][RECORDING_METADATA_GROUP])

    def waveforms(self, name: str) -> tuple[np.ndarray, np.ndarray]:
        group = self._recordings[name]
        return group[VOLTAGE][()], group[CURRENT][()]

    def waveform_units(self, name: str) -> dict[str, str]:
        group = self._recordings[name]
        return {key: decode_attr("units", group[key].attrs["units"]) for key in (VOLTAGE, CURRENT)}

    def appliances(self, name: str) -> list[Appliance]:
        metadata = self._recordings[name][RECORDING_METADATA_GROUP]
        if APPLIANCES_GROUP not in metadata:
            return []
        result = []
        for key in sorted(metadata[APPLIANCES_GROUP].keys()):
            item = metadata[APPLIANCES_GROUP][key]
            result.append(
                Appliance(
                    _read_attrs(item),
                    item[APPLIANCE_ON_INDICES][()],
                    item[APPLIANCE_OFF_INDICES][()],
                )
            )
        return result

    def recording(self, name: str) -> Recording:
        voltage, current = self.waveforms(name)
        return Recording(recording_number(name), voltage, current, self.metadata(name), self.appliances(name))

    def filter(
        self,
        source_dataset: str | None = None,
        source_subset: str | None = None,
        label: str | None = None,
    ) -> list[str]:
        """Names of recordings matching all given criteria; label matches any appliance label."""
        if self._index is None:
            self._index = {name: self.metadata(name) for name in self.recording_names()}
        return [
            name
            for name, meta in self._index.items()
            if (source_dataset is None or meta["source_dataset"] == source_dataset)
            and (source_subset is None or meta["source_subset"] == source_subset)
            and (label is None or label in meta["labels"])
        ]
