"""Synthetic waveform helpers for Phase 2 tests (no dataset values)."""

import numpy as np


def sine_pair(freq=60.0, fs=30000.0, seconds=1.0, vrms=120.0, irms=2.0, phi_deg=0.0, phase0_deg=-37.0):
    """Voltage and current sinusoids; current lags voltage by phi_deg (positive = inductive)."""
    t = np.arange(int(round(seconds * fs))) / fs
    w = 2 * np.pi * freq
    p0 = np.deg2rad(phase0_deg)
    v = np.sqrt(2) * vrms * np.sin(w * t + p0)
    i = np.sqrt(2) * irms * np.sin(w * t + p0 - np.deg2rad(phi_deg))
    return v, i, fs
