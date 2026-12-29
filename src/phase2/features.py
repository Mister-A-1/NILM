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
- P (W): mean(v * i) corrected for the window-length quantisation (see below); the uncorrected value
  is kept as p_raw_w. Positive = power drawn by the load. Every later stage (noise estimate, CUSUM,
  jump statistics, windowed ΔP) uses the corrected P.
- S (VA): Vrms * Irms.
- Q (var): fundamental reactive power Q1 = 0.5 * Im(V1 * conj(I1)), with V1, I1 the single-cycle DFT
  fundamental phasors (peak amplitude). Positive = current lags voltage (inductive). Harmonic
  reactive/distortion power is not included. Because N is an integer number of samples, a small
  spectral-leakage error exists when the true period is fractional; see tests for validation.

Window-length (quantisation) correction of P
---------------------------------------------
A cycle window holds a whole number N of samples, while the true period is fractional (e.g. 500.3
samples at 59.96 Hz, 600.4 at 49.97 Hz), so consecutive windows alternate between N and N + 1. The
extra (or missing) sample sits at the rising voltage zero crossing where v ~ 0 and adds almost no
energy, but the mean divides by N + 1: P of a long window is low by about P / N and P of a short one
high by as much (+-0.2 % at 500 samples: +-6 W at 3 kW). These alternating glitches would raise the
noise estimate (and so the detection floor) and look like small switches. The correction is
P = P_raw * N / N_mean, with N_mean the mean window length of the regular windows (within 2 samples of
the median); windows further from the median are left uncorrected. A constant load then gives a
constant P whatever the cycle lengths; a genuine change of P is unaffected (the factor is within
+-0.2 % of 1). Irms is not corrected: the boundary sample's i^2 depends on the current's phase (for a
lagging load i is not 0 at the voltage zero), so its window error is between -1/N and +1/N of Irms^2;
ΔIrms uses 10-cycle medians or the jump fits, which average it out. Q uses a DFT over each window's own
length (one period by construction) and needs no correction.

Sign/units conventions: volts, amperes, watts, var, VA; time in seconds from the first sample.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from nilm_data.schema import MAINS_FREQUENCY_RANGE_HZ

PERIOD_TOLERANCE = 0.05  # a cycle is "regular" if within 5 % of the median cycle length
CONSISTENCY_LIMIT = 0.01  # windowing passes if period relative std < 1 %

FEATURE_COLUMNS = ["cycle", "start_sample", "n_samples", "time_s", "vrms_v", "irms_a", "p_w", "p_raw_w", "q_var", "s_va",
                   "regular"]
LENGTH_CORRECTION_SPAN = 2  # samples: windows within this of the median length are length-corrected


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


def length_corrected_power(p_raw: np.ndarray, lengths: np.ndarray) -> np.ndarray:
    """P_raw * N / N_mean for windows within LENGTH_CORRECTION_SPAN samples of the median length."""
    p_raw = np.asarray(p_raw, dtype=float)
    nn = np.asarray(lengths, dtype=float)
    if nn.size == 0:
        return p_raw.copy()
    ok = np.abs(nn - np.median(nn)) <= LENGTH_CORRECTION_SPAN
    ref = float(np.mean(nn[ok]))
    return np.where(ok, p_raw * nn / ref, p_raw)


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

    p_raw = cycle_mean(seg_v * seg_i)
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
            "p_w": length_corrected_power(p_raw, lengths),
            "p_raw_w": p_raw,
            "q_var": 0.5 * np.imag(v1 * np.conj(i1)),
            "s_va": vrms * irms,
            "regular": win["regular"],
        },
        columns=FEATURE_COLUMNS,
    )
    return features, win
