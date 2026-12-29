from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from phase3.signatures import (FEATURES, SCALE_FREE_FEATURES, cycle_phasors, event_signatures, similarity,
                               submetered_signature)

FS = 30000.0
# {harmonic: (peak A, phase in degrees relative to the voltage)}
LOADS = {
    "resistive": {1: (6.0, 0)},
    "motor": {1: (0.6, -40), 3: (0.05, 20)},
    "electronic": {1: (0.3, 20), 3: (0.25, -150), 5: (0.18, 40), 7: (0.1, -100)},
    "half_wave": {1: (0.8, 0), 2: (0.34, -90), 4: (0.07, 90)},
}
BACKGROUND = {1: (3.0, -20), 3: (0.4, 100), 5: (0.2, 10)}


def wave(load, t, f0=60.0, start_deg=0.0):
    angle = 2 * np.pi * f0 * t + np.radians(start_deg)
    return sum(a * np.cos(h * angle + np.radians(p)) for h, (a, p) in load.items())


def mains(t, f0=60.0, start_deg=0.0, amplitude=170.0):
    return amplitude * wave({1: (1, 0), 5: (0.02, 70)}, t, f0, start_deg)


def seconds(duration):
    return np.arange(int(duration * FS)) / FS


def table(*events):
    return pd.DataFrame(events, columns=["time_s", "event"])


def expected(load):
    i1 = load[1][0]
    phasor = {h: a / i1 * np.exp(1j * np.radians(p)) for h, (a, p) in load.items()}
    grid = np.arange(4096) / 4096
    shape = wave(load, grid, 1.0)
    volts = mains(grid, 1.0)
    out = {"cos_phi1": phasor[1].real, "sin_phi1": phasor[1].imag,
           "thd": np.sqrt(sum(abs(x) ** 2 for h, x in phasor.items() if h > 1)),
           "power_factor": np.mean(volts * shape) / np.sqrt(np.mean(volts**2) * np.mean(shape**2)),
           "crest_factor": np.abs(shape).max() / np.sqrt(np.mean(shape**2))}
    for h in (2, 3, 5, 7):
        x = phasor.get(h, 0j)
        out |= {f"h{h}_ratio": abs(x), f"h{h}_re": x.real, f"h{h}_im": x.imag}
    return out


def assert_scale_free(sig, reference, tol=0.02):
    assert sig.usable, sig.reasons
    for name in SCALE_FREE_FEATURES:
        # crest factor is a peak value, about 1.4 to 4, hence its wider tolerance
        assert sig.features[name] == pytest.approx(reference[name], abs=3 * tol if name == "crest_factor" else tol), name


@pytest.mark.parametrize("name", LOADS)
@pytest.mark.parametrize("f0,start_deg", [(60.0, 0), (59.93, 77), (60.07, 200), (50.02, 310)])
def test_submetered_features_match_definition(name, f0, start_deg):
    t = seconds(1.0)
    sig = submetered_signature(mains(t, f0, start_deg), wave(LOADS[name], t, f0, start_deg) * (t > 0.2), FS)
    assert sig.reasons == ()
    assert_scale_free(sig, expected(LOADS[name]))
    a, p = LOADS[name][1]
    assert sig.features["i1_rms_a"] == pytest.approx(a / np.sqrt(2), rel=0.01)
    assert sig.features["q_var"] == pytest.approx(-0.5 * 170 * a * np.sin(np.radians(p)), abs=0.01 * 85 * a)


@pytest.mark.parametrize("name", LOADS)
@pytest.mark.parametrize("f0", [60.0, 59.93])
def test_on_and_off_recover_the_load_from_a_background(name, f0):
    t = seconds(3.0)
    rng = np.random.default_rng(1)
    i = wave(BACKGROUND, t, f0, 50) + wave(LOADS[name], t, f0, 50) * ((t > 1) & (t < 2)) + rng.normal(0, 0.01, t.size)
    sigs = event_signatures(mains(t, f0, 50), i, FS, table((1.0, "ON"), (2.0, "OFF")))
    alone = submetered_signature(mains(t, f0, 50), wave(LOADS[name], t, f0, 50), FS)
    for sig in sigs:
        assert_scale_free(sig, expected(LOADS[name]), tol=0.03)
        assert similarity(sig.current, alone.current) > 0.999


def test_alignment_removes_the_cycle_start_phase():
    t = seconds(1.0)
    c = cycle_phasors(mains(t, 59.93, 123), wave(LOADS["electronic"], t, 59.93, 123), FS)
    assert np.abs(np.angle(c.voltage[:, 1])).max() < 1e-9
    for h, (_, phase) in LOADS["electronic"].items():
        assert np.degrees(np.abs(np.angle(c.current[:, h] * np.exp(-1j * np.radians(phase))))).max() < 1.0


@pytest.mark.parametrize("factor", [0.36, 2.7, 10])
@pytest.mark.parametrize("name", LOADS)
def test_scale_invariance(name, factor):
    t = seconds(1.0)
    v, i = mains(t), wave(LOADS[name], t)
    one, scaled = submetered_signature(v, i, FS), submetered_signature(v, factor * i, FS)
    for f in SCALE_FREE_FEATURES:
        assert scaled.features[f] == pytest.approx(one.features[f], abs=1e-9)
    for f in ("i1_rms_a", "p_w", "q_var"):
        assert scaled.features[f] == pytest.approx(factor * one.features[f], rel=1e-9, abs=1e-9)


def test_dc_offset_is_ignored():
    t = seconds(1.0)
    v, i = mains(t), wave(LOADS["motor"], t)
    a, b = submetered_signature(v, i, FS), submetered_signature(v, i + 0.05, FS)
    assert_scale_free(b, a.features, tol=1e-6)


def test_neighbouring_event_shortens_the_window_without_contaminating_it():
    t = seconds(3.0)
    i = wave(LOADS["motor"], t) * (t > 1) + wave(LOADS["resistive"], t) * (t > 1.3)
    first, second = event_signatures(mains(t), i, FS, table((1.0, "ON"), (1.3, "ON")))
    assert first.reasons == ("window starts early",)
    assert_scale_free(first, expected(LOADS["motor"]))
    assert_scale_free(second, expected(LOADS["resistive"]))


def test_overlapping_events_are_unusable():
    t = seconds(3.0)
    i = wave(LOADS["motor"], t) * (t > 1) + wave(LOADS["resistive"], t) * (t > 1.1)
    first, second = event_signatures(mains(t), i, FS, table((1.0, "ON"), (1.1, "ON")))
    assert first.reasons == ("too few steady cycles after the event",)
    assert second.reasons == ("too few steady cycles before the event",)
    for sig in (first, second):
        assert not sig.usable and np.isnan(list(sig.features.values())).all() and set(sig.features) == set(FEATURES)


def test_events_at_the_recording_edges_are_unusable():
    t = seconds(1.0)
    i = wave(LOADS["resistive"], t) * ((t > 0.05) & (t < 0.95))
    sigs = event_signatures(mains(t), i, FS, table((0.05, "ON"), (0.95, "OFF")))
    assert [s.reasons for s in sigs] == [("too few steady cycles before the event",), ("too few steady cycles after the event",)]


def test_undetected_switch_inside_a_window_is_flagged():
    t = seconds(3.0)
    i = wave(LOADS["motor"], t) * (t > 1) + wave(LOADS["resistive"], t) * (t > 1.38)
    sig, = event_signatures(mains(t), i, FS, table((1.0, "ON")))
    assert "current not steady in the window" in sig.reasons


def test_weak_signals_are_unusable():
    t = seconds(2.0)
    weak = wave({1: (0.03, 0)}, t) * (t > 1)
    sig, = event_signatures(mains(t), weak, FS, table((1.0, "ON")))
    assert not sig.usable and "weak signal" in sig.reasons[0] and np.isnan(sig.features["thd"])
    assert not submetered_signature(mains(t), np.zeros(t.size), FS).usable


@pytest.mark.parametrize("sag,flagged", [(0.0, False), (0.005, False), (0.05, True)])
def test_voltage_variation(sag, flagged):
    """A resistive 6 A (peak) background follows the voltage, so a sag leaks into a 0.6 A load."""
    t = seconds(3.0)
    v = mains(t) * np.where(t > 1, 1 - sag, 1.0)
    i = wave(LOADS["resistive"], t) * np.where(t > 1, 1 - sag, 1.0) + wave(LOADS["motor"], t) * (t > 1)
    sig, = event_signatures(v, i, FS, table((1.0, "ON")))
    assert ("voltage change affects the other loads" in sig.reasons) == flagged
    if not flagged:
        assert_scale_free(sig, expected(LOADS["motor"]), tol=0.06)


@pytest.mark.parametrize("kind", ["ON", "OFF"])
def test_power_uses_the_voltage_while_the_load_is_on(kind):
    t = seconds(3.0)
    on = t > 1.5 if kind == "ON" else t < 1.5
    sig, = event_signatures(mains(t) * np.where(on, 0.95, 1.0), wave(LOADS["resistive"], t) * on, FS, table((1.5, kind)))
    assert sig.features["p_w"] == pytest.approx(0.5 * 170 * 0.95 * 6.0, rel=0.005)


def test_irregular_voltage_cycles_are_unusable():
    t = seconds(2.0)
    v = mains(t)
    v[(t > 1.33) & (t < 1.35)] = -1.0  # delays a zero crossing in the after window
    sig, = event_signatures(v, wave(LOADS["resistive"], t) * (t > 1), FS, table((1.0, "ON")))
    assert sig.reasons == ("irregular voltage cycles in the window",) and not sig.usable


def test_short_submetered_recording_is_unusable():
    t = seconds(0.2)
    assert submetered_signature(mains(t), wave(LOADS["motor"], t), FS).reasons == ("too few steady cycles after switch-on",)


def test_invalid_input_is_rejected():
    t = seconds(1.0)
    i = wave(LOADS["motor"], t)
    with pytest.raises(ValueError):
        submetered_signature(mains(t), np.where(t > 0.5, np.nan, i), FS)
    with pytest.raises(ValueError):
        event_signatures(mains(t), i, FS, table((0.6, "ON"), (0.4, "OFF")))
    with pytest.raises(ValueError, match="too low"):
        submetered_signature(mains(t)[::10], i[::10], FS / 10)


def test_inputs_are_not_modified():
    t = seconds(2.0)
    v, i, ev = mains(t), wave(LOADS["motor"], t) * (t > 1), table((1.0, "ON"))
    copies = v.copy(), i.copy(), ev.copy()
    event_signatures(v, i, FS, ev)
    assert np.array_equal(v, copies[0]) and np.array_equal(i, copies[1]) and ev.equals(copies[2])


def test_phase3_does_not_touch_aggregate_ground_truth():
    for path in (Path(__file__).parents[2] / "src" / "phase3").glob("*.py"):
        source = path.read_text(encoding="utf-8")
        for name in ("phase2_eval", "phase2_1_eval", "phase3_eval", "load_markers", "on_indices", "off_indices", ".appliances("):
            assert name not in source, (path.name, name)
