"""Synthetic aggregate waveforms built from known load steps (no dataset values)."""

import numpy as np


def step_waveform(loads, seconds=4.0, freq=60.0, fs=30000.0, vrms=120.0, phase0_deg=-37.0,
                  i_noise=0.0, v_noise=0.0, jitter=0.0, seed=0, ramps=(), soft=(), inrush=(), drift=None):
    """Build (v, i, fs) from loads = [(irms_A, phi_deg, t_on_s, t_off_s), ...].

    Each load is a sinusoidal current of irms_A lagging the voltage by phi_deg (positive = inductive),
    present for t_on_s <= t < t_off_s (None = until the end). Steps happen at the exact sample, not on
    cycle boundaries. ramps = [(irms_from_A, irms_to_A, phi_deg, t0_s, t1_s), ...] adds a load whose
    current is irms_from before t0, changes linearly to irms_to at t1 and stays there (gradual change,
    no step). soft = [(irms_A, t0_s, rise_s), ...] is a resistive load whose current rises linearly from
    0 to irms_A over rise_s (soft start). inrush = [(irms_A, t0_s, mult, tau_s), ...] is a resistive
    load switched on at t0 whose current starts at mult * irms_A and decays exponentially (time
    constant tau_s) to irms_A. drift = (irms_A_per_s, irms0_A) adds a resistive load whose current
    grows linearly in time from irms0 (slow background drift). i_noise / v_noise are white Gaussian noise std (A / V); jitter is a per-cycle
    multiplicative fluctuation (std, fraction) of the total current, imitating load wander.
    """
    rng = np.random.default_rng(seed)
    n = int(round(seconds * fs))
    t = np.arange(n) / fs
    w, p0 = 2 * np.pi * freq, np.deg2rad(phase0_deg)
    v = np.sqrt(2) * vrms * np.sin(w * t + p0)
    i = np.zeros(n)
    for irms, phi, t_on, t_off in loads:
        mask = (t >= t_on) & (t < (np.inf if t_off is None else t_off))
        i += mask * np.sqrt(2) * irms * np.sin(w * t + p0 - np.deg2rad(phi))
    for a0, a1, phi, t0, t1 in ramps:
        amp = a0 + (a1 - a0) * np.clip((t - t0) / (t1 - t0), 0.0, 1.0)
        i += amp * np.sqrt(2) * np.sin(w * t + p0 - np.deg2rad(phi))
    unit = np.sqrt(2) * np.sin(w * t + p0)
    for irms, t0, rise in soft:
        i += irms * np.clip((t - t0) / rise, 0.0, 1.0) * unit
    for irms, t0, mult, tau in inrush:
        i += (t >= t0) * irms * (1 + (mult - 1) * np.exp(-np.maximum(t - t0, 0.0) / tau)) * unit
    if drift is not None:
        rate, irms0 = drift
        i += (irms0 + rate * t) * unit
    if jitter:
        per_cycle = int(round(fs / freq))
        factors = 1 + rng.normal(0, jitter, n // per_cycle + 1)
        i *= np.repeat(factors, per_cycle)[:n]
    if i_noise:
        i += rng.normal(0, i_noise, n)
    if v_noise:
        v += rng.normal(0, v_noise, n)
    return v, i, fs


def watts_to_amps(p_w, vrms=120.0, phi_deg=0.0):
    """Current RMS that gives active power p_w at the given voltage and phase angle."""
    return p_w / (vrms * np.cos(np.deg2rad(phi_deg)))
