import numpy as np
import pytest
from p2_synth import sine_pair

from phase2.features import FEATURE_COLUMNS, cycle_features, cycle_windowing


@pytest.mark.parametrize("freq, expected", [(60.0, 500.0), (50.0, 600.0), (59.9, 30000 / 59.9)])
def test_windowing_measures_period_not_nominal(freq, expected):
    v, _, fs = sine_pair(freq=freq)
    win = cycle_windowing(v, fs)
    assert win["median_period_samples"] == pytest.approx(expected, rel=1e-4)
    assert win["estimated_frequency_hz"] == pytest.approx(freq, rel=1e-4)
    assert win["consistent"]
    assert win["n_irregular_cycles"] == 0


def test_cycle_count_and_exclusions():
    v, i, fs = sine_pair(seconds=1.0)
    features, win = cycle_features(v, i, fs)
    assert list(features.columns) == FEATURE_COLUMNS
    assert len(features) == win["n_cycles"] == 59  # 60 crossings in 1 s at phase0 != 0 -> 59 full cycles
    assert win["n_excluded_samples"] + features["n_samples"].sum() == v.size


def test_noisy_voltage_has_no_spurious_crossings():
    v, i, fs = sine_pair(seconds=1.0)
    rng = np.random.default_rng(0)
    win = cycle_windowing(v + rng.normal(0, 2.0, v.size), fs)
    assert win["n_cycles"] == 59
    assert win["consistent"]


def test_resistive_load():
    v, i, fs = sine_pair(vrms=120, irms=2, phi_deg=0)
    f, _ = cycle_features(v, i, fs)
    assert np.allclose(f["vrms_v"], 120, rtol=1e-3)
    assert np.allclose(f["irms_a"], 2, rtol=1e-3)
    assert np.allclose(f["p_w"], 240, rtol=1e-3)
    assert np.all(np.abs(f["q_var"]) < 0.5)


@pytest.mark.parametrize("phi", [30.0, 60.0, 90.0, -45.0])
def test_reactive_power_magnitude_and_sign(phi):
    v, i, fs = sine_pair(vrms=120, irms=2, phi_deg=phi)
    f, _ = cycle_features(v, i, fs)
    s = 240.0
    assert np.allclose(f["p_w"], s * np.cos(np.deg2rad(phi)), atol=0.5)
    assert np.allclose(f["q_var"], s * np.sin(np.deg2rad(phi)), atol=0.5)  # inductive > 0, capacitive < 0


def test_reactive_power_at_fractional_period():
    v, i, fs = sine_pair(freq=59.9, phi_deg=45.0)
    f, _ = cycle_features(v, i, fs)
    assert np.allclose(f["q_var"], 240 * np.sin(np.pi / 4), rtol=0.01)


def test_q_is_fundamental_only_with_harmonic_current():
    v, i, fs = sine_pair(vrms=120, irms=2, phi_deg=30)
    t = np.arange(v.size) / fs
    i = i + 1.0 * np.sin(2 * np.pi * 180 * t + 0.4)  # 3rd harmonic, voltage has none
    f, _ = cycle_features(v, i, fs)
    assert np.allclose(f["q_var"], 240 * np.sin(np.pi / 6), atol=0.5)
    assert np.allclose(f["p_w"], 240 * np.cos(np.pi / 6), atol=0.5)


def test_step_change_tracked_per_cycle():
    v, i, fs = sine_pair(irms=1.0, seconds=1.0)
    i[i.size // 2 :] *= 3.0
    f, _ = cycle_features(v, i, fs)
    assert f["irms_a"].iloc[:25].max() == pytest.approx(1.0, rel=1e-3)
    assert f["irms_a"].iloc[-25:].min() == pytest.approx(3.0, rel=1e-3)


def test_inputs_not_modified():
    v, i, fs = sine_pair()
    v0, i0 = v.copy(), i.copy()
    cycle_features(v, i, fs)
    assert np.array_equal(v, v0) and np.array_equal(i, i0)


def test_too_few_crossings():
    v, i, fs = sine_pair(freq=60.0, seconds=0.03)
    with pytest.raises(ValueError, match="zero crossings"):
        cycle_windowing(v, fs)
