"""Steady-state current signatures of submetered recordings and of aggregate ON/OFF events.

Each mains cycle becomes a set of Fourier phasors (harmonics 0-40, peak amplitude), rotated so that the
voltage fundamental has phase 0. Aligned cycles can be averaged and subtracted whatever their start or
length. A signature is the mean of up to 10 cycles: the load current itself for a submetered recording,
after - before for an ON event and before - after for an OFF event.

Phase is positive when current leads voltage. DC is ignored. Features are NaN if a signature is unusable.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from phase2.features import cycle_windowing
from phase2.validation import validate_inputs

N_HARMONICS = 40
RATIO_HARMONICS = (2, 3, 5, 7)
SCALE_FREE_FEATURES = ["cos_phi1", "sin_phi1", "power_factor", "thd", "crest_factor"] + [
    f"h{h}_{part}" for h in RATIO_HARMONICS for part in ("ratio", "re", "im")]
SCALE_FEATURES = ["i1_rms_a", "p_w", "q_var"]
FEATURES = SCALE_FREE_FEATURES + SCALE_FEATURES


@dataclass(frozen=True)
class SignatureConfig:
    window_cycles: int = 10
    min_cycles: int = 5
    guard_cycles: int = 2  # kept free before an event
    settle_cycles: int = 18  # preferred start of the steady window after a switch
    min_settle_cycles: int = 8  # earliest start when another event follows soon
    min_i1_rms_a: float = 0.03  # idle noise of a 10-cycle mean is below 0.0001 A
    max_drift: float = 0.10  # change within a window, relative to the signature's fundamental
    max_voltage_effect: float = 0.10  # background change expected from the voltage change, same units


@dataclass(frozen=True)
class Signature:
    features: dict[str, float]
    usable: bool
    reasons: tuple[str, ...]  # why it is unusable, or warnings if it is usable
    current: np.ndarray | None  # voltage-aligned current phasors, None if they could not be computed
    window: tuple[int, int] | None = None  # cycles [start, end) measured while the load was on


@dataclass(frozen=True)
class CyclePhasors:
    time_s: np.ndarray
    voltage: np.ndarray  # (cycles, harmonics); NaN for irregular cycles
    current: np.ndarray


def cycle_phasors(voltage, current, sampling_rate) -> CyclePhasors:
    """Voltage-aligned phasors of every complete mains cycle."""
    v, i, fs = validate_inputs(voltage, current, sampling_rate)
    win = cycle_windowing(v, fs)
    if win["median_period_samples"] <= 2 * N_HARMONICS + 2:
        raise ValueError(f"sampling rate {fs} Hz is too low for {N_HARMONICS} harmonics")
    starts, lengths = win["boundaries"][:-1], np.diff(win["boundaries"])
    vp = np.full((starts.size, N_HARMONICS + 1), np.nan, dtype=complex)
    ip = vp.copy()
    for n in np.unique(lengths[win["regular"]]):
        rows = np.flatnonzero((lengths == n) & win["regular"])
        samples = starts[rows, None] + np.arange(n)
        for x, out in ((v, vp), (i, ip)):
            out[rows] = np.fft.rfft(x[samples], axis=1)[:, : N_HARMONICS + 1] * 2 / n
    align = np.exp(-1j * np.angle(vp[:, 1]))[:, None] ** np.arange(N_HARMONICS + 1)
    return CyclePhasors(starts / fs, vp * align, ip * align)


def _rms(phasors: np.ndarray) -> np.ndarray:
    return np.sqrt((np.abs(phasors[..., 1:]) ** 2).sum(axis=-1) / 2)


def _features(v: np.ndarray, i: np.ndarray) -> dict[str, float]:
    i1 = abs(i[1])
    irms = _rms(i)
    p = 0.5 * np.real(v[1:] * np.conj(i[1:])).sum()
    padded = np.zeros(513, dtype=complex)
    padded[1 : N_HARMONICS + 1] = i[1:]
    waveform = np.fft.irfft(padded, 1024) * 512
    out = {
        "cos_phi1": i[1].real / i1,
        "sin_phi1": i[1].imag / i1,
        "power_factor": p / (_rms(v) * irms),
        "thd": np.sqrt((np.abs(i[2:]) ** 2).sum()) / i1,
        "crest_factor": np.abs(waveform).max() / irms,
        "i1_rms_a": i1 / np.sqrt(2),
        "p_w": p,
        "q_var": 0.5 * np.imag(v[1] * np.conj(i[1])),
    }
    for h in RATIO_HARMONICS:
        ratio = i[h] / i1
        out |= {f"h{h}_ratio": abs(ratio), f"h{h}_re": ratio.real, f"h{h}_im": ratio.imag}
    return {name: float(out[name]) for name in FEATURES}


def _unusable(*reasons: str, current=None, window=None) -> Signature:
    return Signature(dict.fromkeys(FEATURES, float("nan")), False, reasons, current, window)


def _drift(window: np.ndarray) -> float:
    """Largest change of a used harmonic between the first and second half of a window."""
    half = len(window) // 2
    change = window[-half:].mean(axis=0) - window[:half].mean(axis=0)
    return float(np.abs(change[[1, *RATIO_HARMONICS]]).max())


def _signature(cycles: CyclePhasors, on: slice, off: slice | None, cfg: SignatureConfig,
               warnings: list[str]) -> Signature:
    """Current in window `on` (load running) minus that in `off` (load not running; None if submetered)."""
    windows = [on] if off is None else [on, off]
    span = (int(on.start), int(on.stop))
    if any(np.isnan(cycles.voltage[w, 1]).any() for w in windows):
        return _unusable("irregular voltage cycles in the window", window=span)
    v_on, i_on = cycles.voltage[on].mean(axis=0), cycles.current[on].mean(axis=0)
    v, i, background = v_on, i_on, 0.0
    if off is not None:
        v_off, i_off = cycles.voltage[off].mean(axis=0), cycles.current[off].mean(axis=0)
        i = i_on - i_off  # the load's current flows at the ON-side voltage, so v stays v_on
        background = abs(i_off[1]) * abs(v_on[1] - v_off[1]) / abs(v[1])
    i1 = abs(i[1])
    if i1 / np.sqrt(2) < cfg.min_i1_rms_a:
        return _unusable(f"weak signal: fundamental current below {cfg.min_i1_rms_a} A", current=i, window=span)
    if max(_drift(cycles.current[w]) for w in windows) > cfg.max_drift * i1:
        warnings = warnings + ["current not steady in the window"]
    if background > cfg.max_voltage_effect * i1:
        warnings = warnings + ["voltage change affects the other loads"]
    return Signature(_features(v, i), True, tuple(warnings), i, span)


def submetered_signatures(voltage, current, sampling_rate, config: SignatureConfig | None = None
                          ) -> tuple[int | None, Signature, Signature]:
    """(switch-on cycle, early signature, late signature) of a single-appliance recording.

    Early: settle_cycles after switch-on, or after the start if the load was already on (cycle 0).
    Late: the last steady cycles of the recording. The windows never overlap; the late one is unusable if
    the recording is too short for it.
    """
    cfg = config or SignatureConfig()
    cycles = cycle_phasors(voltage, current, sampling_rate)
    irms = np.nan_to_num(_rms(cycles.current))
    running = np.flatnonzero(irms > max(cfg.min_i1_rms_a / 2, 0.3 * np.median(irms[-20:])))
    if running.size == 0:
        none = _unusable("weak signal: no load current found")
        return None, none, none
    onset = int(running[0])
    end = min(onset + cfg.settle_cycles + cfg.window_cycles, irms.size)
    start = max(onset + cfg.min_settle_cycles, end - cfg.window_cycles)
    if end - start < cfg.min_cycles:
        early = _unusable("too few steady cycles after switch-on")
    else:
        warnings = ["window starts early"] if start < onset + cfg.settle_cycles else []
        early = _signature(cycles, slice(start, end), None, cfg, warnings)
    late_end = irms.size - cfg.guard_cycles
    late_start = max(end, late_end - cfg.window_cycles)
    if late_end - late_start < cfg.min_cycles:
        late = _unusable("recording too short for a late window")
    else:
        late = _signature(cycles, slice(late_start, late_end), None, cfg, [])
    return onset, early, late


def submetered_signature(voltage, current, sampling_rate, config: SignatureConfig | None = None) -> Signature:
    """The early signature of a single-appliance recording."""
    return submetered_signatures(voltage, current, sampling_rate, config)[1]


def event_signatures(voltage, current, sampling_rate, events: pd.DataFrame,
                     config: SignatureConfig | None = None) -> list[Signature]:
    """One signature per row of `events` (columns time_s and event = ON/OFF, in time order).

    Pass every listed event, not only the grouped ones: neighbouring events limit the windows.
    """
    cfg = config or SignatureConfig()
    times, kinds = events["time_s"].to_numpy(dtype=float), events["event"].tolist()
    if (np.diff(times) < 0).any() or not set(kinds) <= {"ON", "OFF"}:
        raise ValueError("events must be in time order and be ON or OFF")
    cycles = cycle_phasors(voltage, current, sampling_rate)
    n = cycles.time_s.size
    at = [int(np.abs(cycles.time_s - t).argmin()) for t in times]
    result = []
    for k, (c, kind) in enumerate(zip(at, kinds)):
        before_end = c - cfg.guard_cycles
        before_start = max(before_end - cfg.window_cycles, at[k - 1] + cfg.min_settle_cycles if k else 0)
        after_end = min(c + cfg.settle_cycles + cfg.window_cycles, at[k + 1] - cfg.guard_cycles if k + 1 < len(at) else n)
        after_start = max(c + cfg.min_settle_cycles, after_end - cfg.window_cycles)
        short = [side for side, a, b in (("before", before_start, before_end), ("after", after_start, after_end))
                 if b - a < cfg.min_cycles]
        if short:
            result.append(_unusable(*(f"too few steady cycles {side} the event" for side in short)))
            continue
        before, after = slice(before_start, before_end), slice(after_start, after_end)
        on, off = (after, before) if kind == "ON" else (before, after)
        warnings = ["window starts early"] if after_start < c + cfg.settle_cycles else []
        result.append(_signature(cycles, on, off, cfg, warnings))
    return result


def similarity(a: np.ndarray, b: np.ndarray) -> float:
    """Correlation (-1 to 1) of two voltage-aligned current waveforms, independent of their size."""
    a, b = a[1:], b[1:]
    return float(np.real(np.vdot(a, b)) / (np.linalg.norm(a) * np.linalg.norm(b)))
