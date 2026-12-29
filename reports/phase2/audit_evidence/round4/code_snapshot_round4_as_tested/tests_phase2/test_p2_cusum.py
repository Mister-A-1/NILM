import numpy as np
import pytest
from p2_steps import step_waveform, watts_to_amps

from phase2.cusum import CusumConfig, detect_changes, robust_sigma
from phase2.features import cycle_features

A = watts_to_amps


def _p(loads, **kw):
    v, i, fs = step_waveform(loads, **kw)
    f, _ = cycle_features(v, i, fs)
    return f


def _cycle_at(f, t_s):
    return int(np.searchsorted(f["time_s"].to_numpy(), t_s, side="right") - 1)


def test_robust_sigma_matches_white_noise():
    rng = np.random.default_rng(1)
    x = 100 + rng.normal(0, 2.0, 5000)
    x[2500:] += 300  # one large step must not inflate the estimate
    assert robust_sigma(x) == pytest.approx(2.0, rel=0.05)


def test_constant_signal_no_candidates():
    f = _p([(A(200), 0, 0, None)])
    cands, info = detect_changes(f["p_w"])
    assert len(cands) == 0
    assert info["k_w"] == CusumConfig().k_floor_w and info["h_w"] == CusumConfig().h_floor_w  # floors used


@pytest.mark.parametrize("t_step", [1.0, 1.0037, 2.5121])
def test_positive_step_detected_with_accurate_change_point(t_step):
    f = _p([(A(100), 0, 0, None), (A(500), 0, t_step, None)])
    cands, _ = detect_changes(f["p_w"])
    assert len(cands) == 1
    assert cands.loc[0, "direction"] == 1
    assert abs(cands.loc[0, "change_cycle"] - _cycle_at(f, t_step)) <= 1


def test_negative_step_detected():
    f = _p([(A(100), 0, 0, None), (A(500), 30, 0, 2.2)])
    cands, _ = detect_changes(f["p_w"])
    assert list(cands["direction"]) == [-1]
    assert abs(cands.loc[0, "change_cycle"] - _cycle_at(f, 2.2)) <= 1


@pytest.mark.parametrize("dp", [10.0, 15.0, 20.0])
def test_small_step_on_background_detected(dp):
    f = _p([(A(300), 20, 0, None), (A(dp), 0, 2.0, None)])
    cands, _ = detect_changes(f["p_w"])
    assert list(cands["direction"]) == [1]
    assert abs(cands.loc[0, "change_cycle"] - _cycle_at(f, 2.0)) <= 2


def test_multiple_events_in_order():
    loads = [(A(60), 0, 0, None), (A(400), 0, 0.8, 2.4), (A(1200), 40, 1.6, 3.2)]
    f = _p(loads)
    cands, _ = detect_changes(f["p_w"])
    assert list(cands["direction"]) == [1, 1, -1, -1]
    expected = [_cycle_at(f, t) for t in (0.8, 1.6, 2.4, 3.2)]
    assert np.all(np.abs(cands["change_cycle"].to_numpy() - expected) <= 1)


@pytest.mark.parametrize("seed", range(5))
def test_noisy_signal_no_false_alarms_and_step_found(seed):
    noise = dict(i_noise=0.05, v_noise=0.5, jitter=0.002, seed=seed)
    f_flat = _p([(A(400), 10, 0, None)], seconds=10, **noise)
    cands, info = detect_changes(f_flat["p_w"])
    assert len(cands) == 0, f"false alarms {cands.to_dict('records')} sigma={info['sigma_w']:.2f}"
    f = _p([(A(400), 10, 0, None), (A(150), 0, 3.0, None)], **noise)
    cands, _ = detect_changes(f["p_w"])
    assert list(cands["direction"]) == [1]
    assert abs(cands.loc[0, "change_cycle"] - _cycle_at(f, 3.0)) <= 2


def test_sigma_adapts_to_noise_level():
    _, quiet = detect_changes(_p([(A(400), 0, 0, None)], i_noise=0.01)["p_w"])
    _, loud = detect_changes(_p([(A(400), 0, 0, None)], jitter=0.01)["p_w"])
    assert loud["sigma_w"] > 10 * quiet["sigma_w"]
    assert loud["h_w"] > CusumConfig().h_floor_w  # threshold scaled by sigma, not floor


def test_input_not_modified():
    p = _p([(A(100), 0, 0, None), (A(300), 0, 1.0, None)])["p_w"].to_numpy()
    p0 = p.copy()
    detect_changes(p)
    assert np.array_equal(p, p0)


# ---------- early events and off-nominal frequency (audit findings 2-3) ----------

@pytest.mark.parametrize("t_step, direction", [(0.02, 1), (0.05, 1), (0.1, -1), (0.15, 1)])
def test_backward_pass_finds_early_step(t_step, direction):
    big, small = A(400), A(100)
    loads = [(small, 0, 0, None), (big, 0, t_step, None) if direction > 0 else (big, 0, 0, t_step)]
    f = _p(loads)
    cands, info = detect_changes(f["p_w"])
    assert len(cands) == 1
    assert cands.loc[0, "backward"] == 1 and cands.loc[0, "direction"] == direction
    assert abs(cands.loc[0, "change_cycle"] - _cycle_at(f, t_step)) <= 1
    assert 0 < info["initial_reference_cycle"] <= cands.loc[0, "change_cycle"]


def test_no_backward_pass_when_recording_starts_steady():
    f = _p([(A(100), 0, 0, None), (A(300), 0, 0.5, None)])
    cands, info = detect_changes(f["p_w"])
    assert info["initial_reference_cycle"] == 0
    assert list(cands["backward"]) == [0]
    assert abs(cands.loc[0, "change_cycle"] - _cycle_at(f, 0.5)) <= 1


def test_settling_cycles_counted_after_inrush():
    v, i, fs = step_waveform([(A(100), 0, 0, None), (A(400), 0, 1.5, None)])
    t = np.arange(v.size) / fs
    i = i + (t >= 1.5) * 4 * np.exp(-(t - 1.5) / 0.08) * np.sqrt(2) * A(400) * np.sin(2 * np.pi * 60 * t - np.deg2rad(37))
    f, _ = cycle_features(v, i, fs)
    _, info = detect_changes(f["p_w"])
    assert info["settling_cycles_skipped"] > 0  # the wait is reported, not hidden


def test_ramp_does_not_stop_monitoring():
    f = _p([(A(300), 0, 0, None)], ramps=[(0, A(40), 0, 0.5, 2.5)])
    _, info = detect_changes(f["p_w"])
    assert info["settling_cycles_skipped"] == 0


@pytest.mark.parametrize("freq", [50.0, 59.95])
def test_cusum_at_off_nominal_frequency(freq):
    f = _p([(A(100), 0, 0, None), (A(500), 0, 1.0, 3.0)], freq=freq)
    cands, _ = detect_changes(f["p_w"])
    assert list(cands["direction"]) == [1, -1]
    expected = [_cycle_at(f, 1.0), _cycle_at(f, 3.0)]
    assert np.all(np.abs(cands["change_cycle"].to_numpy() - expected) <= 1)
