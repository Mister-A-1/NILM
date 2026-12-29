"""Ground-truth switching markers of an aggregate recording, read with the Phase 1 reader.

Markers are PLAID sample indices (per appliance, separate ON and OFF lists) exactly as stored by
Phase 1; time = index / sampling rate. Nothing is repaired or removed:
- a marker outside 0..n_samples-1 is kept with valid=False and flag "index_out_of_range" (Phase 1
  flags such appliances "on_off_index_out_of_range"); invalid markers are excluded from TP/FN and
  counted separately by the evaluation;
- the Phase 1 per-appliance and per-recording quality flags are returned unchanged, so that metrics
  can also be reported for recordings without marker-quality flags.
The appliance label is returned for the error analysis only; it is never given to the detector.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
from nilm_data.loader import NILMDataset
from nilm_data.schema import recording_name

# Phase 1 flags that concern the ON/OFF markers (other recording flags concern descriptive metadata)
MARKER_FLAGS = ("on_off_index_out_of_range", "empty_on_marker", "empty_off_marker", "status_event_count_mismatch")
MARKER_COLUMNS = ["recording", "appliance", "label", "event", "sample", "time_s", "valid", "flag"]


def load_markers(dataset: NILMDataset, recording_id: int) -> tuple[pd.DataFrame, dict]:
    """(markers table, info) for one recording; info has n_samples, sampling_rate_hz, status and flags."""
    name = recording_name(int(recording_id))
    meta = dataset.metadata(name)
    n, fs = int(meta["n_samples"]), float(meta["sampling_rate_hz"])
    rows = []
    for k, app in enumerate(dataset.appliances(name)):
        for event, idx in (("ON", app.on_indices), ("OFF", app.off_indices)):
            for x in idx.tolist():
                ok = 0 <= int(x) < n
                rows.append(dict(recording=int(recording_id), appliance=k, label=str(app.attrs.get("type", "")),
                                 event=event, sample=int(x), time_s=int(x) / fs, valid=ok,
                                 flag="" if ok else "index_out_of_range"))
    markers = pd.DataFrame(rows, columns=MARKER_COLUMNS).sort_values(["time_s", "appliance"], kind="mergesort")
    flags = [f for f in meta.get("quality_flags", []) if f in MARKER_FLAGS]
    info = dict(n_samples=n, sampling_rate_hz=fs, status=str(meta.get("instances.status", "")), marker_flags=flags)
    return markers.reset_index(drop=True), info


def open_master(path: str | Path) -> NILMDataset:
    return NILMDataset(path)
