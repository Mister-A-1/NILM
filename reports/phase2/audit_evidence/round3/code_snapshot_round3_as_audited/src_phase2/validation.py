"""Stage 1: input validation. Invalid input raises ValueError; nothing is silently repaired or dropped."""

from __future__ import annotations

import numpy as np

MIN_DURATION_S = 0.1  # needs several mains cycles at any plausible frequency


def validate_inputs(voltage, current, sampling_rate) -> tuple[np.ndarray, np.ndarray, float]:
    """Check waveform arrays and sampling rate; return them as float arrays (no value changes)."""
    if isinstance(sampling_rate, bool) or not isinstance(sampling_rate, (int, float, np.integer, np.floating)):
        raise ValueError(f"sampling_rate must be a number, got {sampling_rate!r}")
    sampling_rate = float(sampling_rate)
    if not np.isfinite(sampling_rate) or sampling_rate <= 0:
        raise ValueError(f"sampling_rate must be positive and finite, got {sampling_rate!r}")

    arrays = []
    for name, data in (("voltage", voltage), ("current", current)):
        arr = np.asarray(data)
        if arr.ndim != 1:
            raise ValueError(f"{name} must be 1-D, got shape {arr.shape}")
        if not np.issubdtype(arr.dtype, np.number) or np.issubdtype(arr.dtype, np.complexfloating):
            raise ValueError(f"{name} must be real numeric, got dtype {arr.dtype}")
        n_bad = int(np.count_nonzero(~np.isfinite(arr)))
        if n_bad:
            raise ValueError(f"{name} contains {n_bad} non-finite samples")
        arrays.append(arr if np.issubdtype(arr.dtype, np.floating) else arr.astype(np.float64))
    voltage_arr, current_arr = arrays

    if voltage_arr.shape != current_arr.shape:
        raise ValueError(f"voltage and current lengths differ: {voltage_arr.size} vs {current_arr.size}")
    if voltage_arr.size < MIN_DURATION_S * sampling_rate:
        raise ValueError(
            f"recording too short: {voltage_arr.size} samples (< {MIN_DURATION_S} s at {sampling_rate} Hz)"
        )
    if np.ptp(voltage_arr) == 0:
        raise ValueError("voltage is constant; cannot locate mains cycles")
    return voltage_arr, current_arr, sampling_rate
