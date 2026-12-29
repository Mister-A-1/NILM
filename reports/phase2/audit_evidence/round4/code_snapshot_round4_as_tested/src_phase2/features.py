"""Stages 2-3: cycle windowing and cycle-level electrical features.

Preprocessing
-------------
No filtering, resampling or scaling is applied. The only derived signal is a mean-removed copy of the
voltage, used solely to locate zero crossings; all features are computed from the original samples.

Cycle windowing
---------------
The mains frequency is NOT assumed. Cycles are the intervals between consecutive rising zero crossings
of the voltage, so window length follows the measured period. Crossings closer together than the
shortest plausible mains period (1/70 Hz) are treated as noise and skipped. Samples before the first
and after the last crossing (partial cycles) are excluded and counted.

Features per cycle (window of N samples)
----------------------------------------
- Vrms, Irms: sqrt(mean(x^2)).
- P (W): mean(v * i). Positive = power drawn by the load.
- S (VA): Vrms * Irms.
- Q (var): fundamental reactive power Q1 = 0.5 * Im(V1 * conj(I1)), with V1, I1 the single-cycle DFT
  fundamental phasors (peak amplitude). Positive = current lags voltage (inductive). Harmonic
  reactive/distortion power is not included. Because N is an integer number of samples, a small
  spectral-leakage error exists when the true period is fractional; see tests for validation.

Sign/units conventions: volts, amperes, watts, var, VA; time in seconds from the first sample.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from nilm_data.schema import MAINS_FREQUENCY_RANGE_HZ

PERIOD_TOLERANCE = 0.05  # a cycle is "regular" if within 5 % of the median cycle length
CONSISTENCY_LIMIT = 0.01  # windowing passes if period relative std < 1 %

FEATURE_COLUMNS = ["cycle", "start_sample", "n_samples", "time_s", "vrms_v", "irms_a", "p_w", "q_var", "s_va", "regular"]


def rising_zero_crossings(voltage: np.ndarray, sampling_rate: float) -> tuple[np.ndarray, np.ndarray]:
    """Return (integer sample index, fractional crossing position) of rising voltage zero crossings."""
    centred = voltage - voltage.mean()
    idx = np.flatnonzero((centred[:-1] < 0) & (centred[1:] >= 0)) + 1
    min_gap = sampling_rate / MAINS_FREQUENCY_RANGE_HZ[1]
    kept = []
    for k in idx:
        if not kept or k - kept[-1] >= min_gap:
            kept.append(k)
    idx = np.asarray(kept, dtype=np.int64)
    if idx.size == 0:
        return idx, idx.astype(float)
    before, after = centred[idx - 1], centred[idx]
    frac = (idx - 1) + (-before) / (after - before)
    return idx, frac


def cycle_windowing(voltage: np.ndarray, sampling_rate: float) -> dict:
    """Locate cycle boundaries and report whether the windowing is consistent."""
    idx, frac = rising_zero_crossings(voltage, sampling_rate)
    if idx.size < 3:
        raise ValueError(f"only {idx.size} rising zero crossings found; need at least 3 for cycle windowing")
    periods = np.diff(frac)
    median_period = float(np.median(periods))
    rel_std = float(np.std(periods) / median_period)
    freq = sampling_rate / median_period
    lengths = np.diff(idx)
    regular = np.abs(lengths - median_period) <= PERIOD_TOLERANCE * median_period
    low, high = MAINS_FREQUENCY_RANGE_HZ
    consistent = bool(rel_std < CONSISTENCY_LIMIT and low <= freq <= high and regular.all())
    return {
        "boundaries": idx,
        "regular": regular,
        "median_period_samples": median_period,
        "period_rel_std": rel_std,
        "estimated_frequency_hz": freq,
        "n_cycles": int(lengths.size),
        "n_irregular_cycles": int((~regular).sum()),
        "n_excluded_samples": int(idx[0] + (voltage.size - idx[-1])),
        "consistent": consistent,
    }


def cycle_features(voltage: np.ndarray, current: np.ndarray, sampling_rate: float) -> tuple[pd.DataFrame, dict]:
    """Return (per-cycle feature table, windowing info). Inputs are not modified."""
    win = cycle_windowing(voltage, sampling_rate)
    bounds = win["boundaries"]
    starts, lengths = bounds[:-1], np.diff(bounds)
    seg_v, seg_i = voltage[bounds[0] : bounds[-1]], current[bounds[0] : bounds[-1]]
    rel_starts = starts - bounds[0]

    def cycle_mean(x):
        return np.add.reduceat(x, rel_starts) / lengths

    # Phase of each sample within its own cycle, for the one-cycle DFT fundamental.
    n_in_cycle = np.arange(seg_v.size) - np.repeat(rel_starts, lengths)
    phase = 2 * np.pi * n_in_cycle / np.repeat(lengths, lengths)
    cos, sin = np.cos(phase), np.sin(phase)
    v1 = 2 * (cycle_mean(seg_v * cos) - 1j * cycle_mean(seg_v * sin))
    i1 = 2 * (cycle_mean(seg_i * cos) - 1j * cycle_mean(seg_i * sin))

    vrms = np.sqrt(cycle_mean(seg_v**2))
    irms = np.sqrt(cycle_mean(seg_i**2))
    features = pd.DataFrame(
        {
            "cycle": np.arange(lengths.size),
            "start_sample": starts,
            "n_samples": lengths,
            "time_s": starts / sampling_rate,
            "vrms_v": vrms,
            "irms_a": irms,
            "p_w": cycle_mean(seg_v * seg_i),
            "q_var": 0.5 * np.imag(v1 * np.conj(i1)),
            "s_va": vrms * irms,
            "regular": win["regular"],
        },
        columns=FEATURE_COLUMNS,
    )
    return features, win
