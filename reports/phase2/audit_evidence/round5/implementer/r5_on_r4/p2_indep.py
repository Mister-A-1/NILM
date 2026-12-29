"""Independent synthetic scene generator for the round-4 tests (not derived from the auditors' generators).

A scene is a list of components, each mapping time t (s) to watts; their sum is a resistive envelope
(current in phase with the voltage). Discrete loads with reactive power are added as sinusoidal
currents with their own phase angle. Differences from p2_shapes / the Audit-3 generator: a 3rd
voltage harmonic, a mains frequency offset, and three noise characters
- "white":  white current and voltage noise (sample level);
- "lowfreq": white noise plus a slow AR(1) wander of the resistive power (time constant 0.25 s);
- "spread": white noise plus an independent per-cycle fluctuation of the base load's amplitude.
No dataset values are used.
"""

from __future__ import annotations

import numpy as np

VRMS = 230.0  # different nominal level from the other generators (120 V)


def step(p_w, t0):
    """A resistive load of p_w W from t0 on (p_w < 0: a load of |p_w| W switched off at t0)."""
    return lambda t: (p_w * (t >= t0)) if p_w > 0 else (-p_w * (t < t0))


def ramp(rate_w_per_s, t0, t1):
    """Background ramp: rate * (t - t0) between t0 and t1, constant outside (positive or negative rate)."""
    return lambda t: rate_w_per_s * (np.clip(t, t0, t1) - t0) - min(rate_w_per_s, 0) * (t1 - t0)


def soft(p_w, t0, rise_s, shape="linear"):
    """Soft start of p_w W from t0 over rise_s: linear or smoothstep (S-curve)."""
    def f(t):
        u = np.clip((t - t0) / rise_s, 0.0, 1.0)
        return p_w * (u if shape == "linear" else u * u * (3 - 2 * u))
    return f


def expo(d_w, t0, tau_s):
    """First-order approach d_w * (1 - exp(-(t - t0) / tau)) (thermal / lag behaviour, not a switch)."""
    return lambda t: (t >= t0) * d_w * (1 - np.exp(-np.maximum(t - t0, 0.0) / tau_s))


def oscillation(a_w, period_s, t0, n_periods, kind="sine"):
    """Whole periods of a smooth (sine) or triangular oscillation starting and ending at 0."""
    t1 = t0 + n_periods * period_s

    def f(t):
        ph = 2 * np.pi * (t - t0) / period_s
        y = np.sin(ph) if kind == "sine" else (2 / np.pi) * np.arcsin(np.sin(ph))
        return ((t >= t0) & (t < t1)) * a_w * y
    return f


def run_up(p_w, t0, peak_mult, plateau_s, tau_s):
    """Motor-like start: peak_mult * p_w for plateau_s, then a smooth decay to p_w (time constant tau_s)."""
    def f(t):
        dt = np.maximum(t - t0 - plateau_s, 0.0)
        return (t >= t0) * p_w * (1 + (peak_mult - 1) * np.exp(-dt / tau_s))
    return f


def scene(components=(), loads=(), seconds=6.0, freq=60.0, freq_offset=0.0, fs=30000.0, base_w=0.0,
          noise="white", noise_level=1.0, seed=0):
    """(voltage V, current A, fs). loads: [(P_w, Q_var, t_on, t_off or None)] sinusoidal loads."""
    rng = np.random.default_rng(seed)
    t = np.arange(int(round(seconds * fs))) / fs
    f = freq + freq_offset
    w = 2 * np.pi * f
    th = 0.7 + 0.1 * seed  # arbitrary phase, varies with the seed
    unit = np.cos(w * t + th)
    v = np.sqrt(2) * VRMS * (unit + 0.02 * np.cos(3 * (w * t + th)))  # 2 % third harmonic
    watts = np.full(t.size, float(base_w))
    for c in components:
        watts = watts + c(t)
    if noise == "lowfreq":  # slow wander of the resistive power, AR(1) per cycle, about noise_level W rms
        n_cyc = int(np.ceil(seconds * f)) + 1
        a = np.exp(-1.0 / (0.25 * f))
        e = rng.normal(0, noise_level * np.sqrt(1 - a * a), n_cyc)
        x = np.zeros(n_cyc)
        for k in range(1, n_cyc):
            x[k] = a * x[k - 1] + e[k]
        watts = watts + np.interp(t * f, np.arange(n_cyc), x)
    if noise == "spread":  # per-cycle amplitude fluctuation of the base load (0.05 % rms per noise_level)
        n_cyc = int(np.ceil(seconds * f)) + 1
        g = 1 + 0.0005 * noise_level * rng.normal(0, 1, n_cyc)
        watts = watts + base_w * (g[np.minimum((t * f).astype(int), n_cyc - 1)] - 1)
    i = np.sqrt(2) * watts / VRMS * unit
    for p_w, q_var, t_on, t_off in loads:
        on = (t >= t_on) & (t < (np.inf if t_off is None else t_off))
        i = i + on * np.sqrt(2) * np.hypot(p_w, q_var) / VRMS * np.cos(w * t + th - np.arctan2(q_var, p_w))
    i = i + rng.normal(0, 0.02 * noise_level, t.size)
    v = v + rng.normal(0, 0.4 * noise_level, t.size)
    return v, i, fs
