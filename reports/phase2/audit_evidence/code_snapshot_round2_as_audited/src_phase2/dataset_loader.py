"""Read-only loader for aggregate recordings in the Phase 1 master file.

Only the voltage and current arrays and the sampling-rate attribute are read. Ground-truth fields
(appliance groups, switching markers, label lists) are never opened here, so nothing downstream can
receive them from this module. Waveform values are returned exactly as stored (no copy-modify,
no scaling, no filtering, dtype preserved).
"""

from __future__ import annotations

from pathlib import Path

import h5py
import numpy as np

from nilm_data.schema import CURRENT, RECORDING_METADATA_GROUP, RECORDINGS_GROUP, VOLTAGE, recording_name

MASTER_PATH = Path(__file__).resolve().parents[2] / "datasets" / "processed" / "nilm_master.h5"
AGGREGATE_FIRST, AGGREGATE_LAST = 1877, 2452
AGGREGATE_SUBSET = "aggregated"
EXPECTED_UNITS = {VOLTAGE: "V", CURRENT: "A"}


def _text(value) -> str:
    return value.decode("utf-8") if isinstance(value, bytes) else str(value)


def load_aggregate_recording(
    recording_id: int, master_path: str | Path = MASTER_PATH
) -> tuple[np.ndarray, np.ndarray, float]:
    """Return (voltage [V], current [A], sampling_rate [Hz]) for one aggregate recording.

    Raises ValueError for ids outside 1877-2452 or if the stored recording is not an aggregate
    recording or has unexpected units.
    """
    if isinstance(recording_id, bool) or not isinstance(recording_id, (int, np.integer)):
        raise TypeError(f"recording_id must be an integer, got {recording_id!r}")
    if not AGGREGATE_FIRST <= recording_id <= AGGREGATE_LAST:
        raise ValueError(
            f"recording {recording_id} is not an aggregate recording ({AGGREGATE_FIRST}-{AGGREGATE_LAST})"
        )
    with h5py.File(master_path, "r") as h5:
        group = h5[RECORDINGS_GROUP][recording_name(int(recording_id))]
        meta_attrs = group[RECORDING_METADATA_GROUP].attrs
        subset = _text(meta_attrs["source_subset"])
        if subset != AGGREGATE_SUBSET:
            raise ValueError(f"recording {recording_id} has source_subset {subset!r}, expected {AGGREGATE_SUBSET!r}")
        for key, unit in EXPECTED_UNITS.items():
            stored = _text(group[key].attrs["units"])
            if stored != unit:
                raise ValueError(f"recording {recording_id} {key} units are {stored!r}, expected {unit!r}")
        sampling_rate = float(meta_attrs["sampling_rate_hz"])
        voltage = group[VOLTAGE][()]
        current = group[CURRENT][()]
    return voltage, current, sampling_rate
