"""Synthetic aggregate waveforms described in watts (no dataset values), for the Audit-3 regression grids.

All extra shapes are resistive (current in phase with the voltage), so their power adds linearly:
- loads   [(P_w, Q_var, t_on, t_off)]: a sinusoidal load present for t_on <= t < t_off (None = to the end)
- ramps   [(P0_w, P1_w, t0, t1)]: power P0 before t0, linear to P1 at t1, then constant
- soft    [(P_w, t0, rise_s)]: soft start, linear from 0 to P_w over rise_s
- inrush  [(P_w, t0, mult, tau_s[, t_off])]: switched on at t0 at mult * P_w, decaying to P_w (time constant tau_s)
- expo    [(D_w, t0, tau_s)]: first-order approach D_w * (1 - exp(-(t - t0) / tau_s)) (not a switch)
- wobble  [(A_w, period_s, t0, t1)]: A_w * sin(2 pi (t - t0) / period_s) for t0 <= t < t1 (smooth oscillation)
Steps happen at the exact sample, not at cycle boundaries. si / sv: white noise std of current (A) / voltage (V).
"""

import numpy as np

VRMS = 120.0


def shaped_waveform(seconds=5.0, freq=60.0, fs=30000.0, phase=1.234, si=0.0, sv=0.0, seed=0,
                    loads=(), ramps=(), soft=(), inrush=(), expo=(), wobble=()):
    rng = np.random.default_rng(seed)
    t = np.arange(int(round(seconds * fs))) / fs
    w = 2 * np.pi * freq
    unit = np.cos(w * t + phase)  # voltage shape
    v = np.sqrt(2) * VRMS * unit
    watts = np.zeros_like(t)  # resistive power envelope
    i = np.zeros_like(t)
    for p_w, q_var, t_on, t_off in loads:
        on = (t >= t_on) & (t < (np.inf if t_off is None else t_off))
        i += on * np.sqrt(2) * np.hypot(p_w, q_var) / VRMS * np.cos(w * t + phase - np.arctan2(q_var, p_w))
    for p0, p1, t0, t1 in ramps:
        watts += np.interp(t, [t0, t1], [p0, p1])
    for p_w, t0, rise in soft:
        watts += p_w * np.clip((t - t0) / rise, 0.0, 1.0)
    for p_w, t0, mult, tau, *off in inrush:
        t_off = off[0] if off and off[0] is not None else np.inf
        watts += ((t >= t0) & (t < t_off)) * p_w * (1 + (mult - 1) * np.exp(-np.maximum(t - t0, 0.0) / tau))
    for d_w, t0, tau in expo:
        watts += (t >= t0) * d_w * (1 - np.exp(-np.maximum(t - t0, 0.0) / tau))
    for a_w, period, t0, t1 in wobble:
        watts += ((t >= t0) & (t < t1)) * a_w * np.sin(2 * np.pi * (t - t0) / period)
    i += np.sqrt(2) * watts / VRMS * unit
    if si:
        i += rng.normal(0, si, t.size)
    if sv:
        v = v + rng.normal(0, sv, t.size)
    return v, i, fs
