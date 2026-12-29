"""Regression grids for the Audit-3 findings (round 3), built with this project's own generator (p2_shapes).

Covered: steps on ramps of several slopes, signs, bases and noise levels (no silent loss, direction and
dP from the jump); a second switch during inrush settling (sizes, directions, gaps); OFF during a long
inrush tail; switches 3-12 cycles apart; smooth oscillations, exponential approaches, ramps inside a
drift and long ramps (never presented as soft starts or Verified); genuine soft starts of different
sizes, durations and base loads. Synthetic waveforms only; no dataset values.
"""

import itertools

import numpy as np
import pytest
from p2_shapes import shaped_waveform

from phase2.cusum import detect_changes
from phase2.events import MULTI_STEP_REASON, SPLIT_STATUS, TRANSIENT_REASON, VERIFIED, verify_events
from phase2.features import cycle_features

F = 60.0
NOISY = dict(si=0.05, sv=0.3)
HEAVY = dict(si=0.15, sv=0.5)


def _events(**kw):
    v, i, fs = shaped_waveform(**kw)
    f, win = cycle_features(v, i, fs)
    cands, info = detect_changes(f["p_w"].to_numpy())
    events, _ = verify_events(f, cands, info["sigma_w"], fs, win["consistent"])
    return events


def _listed(events):
    return events[~events["status"].str.startswith("Rejected")].reset_index(drop=True)


def _near(listed, t, cycles=2.0):
    return listed[(listed["time_s"] - t).abs() * F <= cycles].reset_index(drop=True)


def _step(dp, t):
    """A load of |dp| W switched ON (dp > 0) or OFF (dp < 0) at t."""
    return (abs(dp), 0, t, None) if dp > 0 else (abs(dp), 0, 0, t)


# ---------- H1: steps on ramps (no silent loss; direction and dP from the jump) ----------

def _ramp(slope_w_per_cycle):
    rise = abs(slope_w_per_cycle) * 180  # over 3 s = 180 cycles
    return (0, rise, 1.0, 4.0) if slope_w_per_cycle > 0 else (rise, 0, 1.0, 4.0)


H1_CLEAN = list(itertools.product((10, -10, 20, -20, 30, -30, 100, -100, 300, -300), (0.2, -0.2, 0.5, -0.5), (50, 300)))


@pytest.mark.parametrize("dp, slope, base", H1_CLEAN)
def test_step_on_ramp_listed_once_with_jump_direction_and_dp(dp, slope, base):
    t = 2.5071
    listed = _listed(_events(loads=[(base, 0, 0, None), _step(dp, t)], ramps=[_ramp(slope)]))
    assert len(listed) == 1  # the switch, nothing for the ramp
    e = listed.loc[0]
    assert abs(e["time_s"] - t) * F <= 2
    assert e["event"] == ("ON" if dp > 0 else "OFF")
    assert e["dp_w"] == pytest.approx(dp, abs=4.0)  # K is slope-free; a windowed dP only within 3 W bias


H1_NOISY = list(itertools.product((20, -20, 30, -30, 100, -100), (0.2, -0.2, 0.5, -0.5), (0, 1)))


@pytest.mark.parametrize("dp, slope, seed", H1_NOISY)
def test_noisy_step_on_ramp_listed_with_jump_direction(dp, slope, seed):
    t = 1.3071 if seed == 0 else 3.7071  # early and late in the ramp
    listed = _listed(_events(loads=[(100, 0, 0, None), _step(dp, t)], ramps=[_ramp(slope)], seed=seed, **NOISY))
    near = _near(listed, t)
    assert len(near) == 1
    assert near.loc[0, "event"] == ("ON" if dp > 0 else "OFF")
    assert near.loc[0, "dp_w"] == pytest.approx(dp, abs=4.5)


# ---------- M3: a second switch during inrush settling ----------

M3_CASES = list(itertools.product((10, -10, 30, -30, 100, -100), (10, 14, 18, 25, 40)))
# documented limit (events.py): these switches fall into the steepest part of the decay and may fail the
# break test; they are then merged into the first switch, which carries the settled change and says "transient"
M3_UNRESOLVED = {(10, 10), (10, 14), (10, 18), (-10, 10), (-10, 14), (-10, 18), (30, 10), (30, 14),
                 (-30, 10), (-30, 14), (-100, 10)}


@pytest.mark.parametrize("d2, gap", M3_CASES)
@pytest.mark.parametrize("noise", ["clean", "noisy"])
def test_switch_during_inrush_settling(d2, gap, noise):
    t1, t2 = 2.0071, 2.0071 + gap / F
    kw = dict(seed=1, **NOISY) if noise == "noisy" else {}
    listed = _listed(_events(loads=[(100, 0, 0, None), _step(d2, t2)], inrush=[(300, t1, 5, 0.1)], **kw))
    assert (listed["status"] != VERIFIED).all()
    main = _near(listed, t1)
    assert len(main) == 1 and main.loc[0, "event"] == "ON"
    assert main.loc[0, "status"].startswith(f"Uncertain: {TRANSIENT_REASON}")
    second = _near(listed, t2)
    # round 5: in noise, a 10 W switch in the decay must also beat the local scatter of K (wander rule)
    if (d2, gap) in M3_UNRESOLVED or (noise == "noisy" and abs(d2) <= 10):
        # documented limit (events.py): a small switch early in a steep inrush decay may not be separable.
        # Not required to be lost: either it is split off (Uncertain, own direction) or it is merged into
        # the flagged main row, which then carries the settled net change; never Verified (checked above).
        assert len(listed) == 1 + len(second) and len(second) <= 1
        if len(second):
            assert second.loc[0, "status"].startswith("Uncertain")
            assert second.loc[0, "event"] == ("ON" if d2 > 0 else "OFF")
            assert main.loc[0, "dp_w"] + second.loc[0, "dp_w"] == pytest.approx(300 + d2, abs=13)
        else:
            assert main.loc[0, "dp_w"] == pytest.approx(300 + d2, abs=13)  # settled net change, flagged
    else:
        assert len(second) == 1 and len(listed) == 2
        assert second.loc[0, "status"] == SPLIT_STATUS
        assert second.loc[0, "event"] == ("ON" if d2 > 0 else "OFF")
        # inside the decay the split between the two jumps is biased (documented, events.py), but the
        # pair still sums to the settled net change
        assert second.loc[0, "dp_w"] == pytest.approx(d2, abs=5 + 0.1 * abs(d2))
        assert main.loc[0, "dp_w"] == pytest.approx(300, abs=8 + 0.1 * abs(d2))
        assert main.loc[0, "dp_w"] + second.loc[0, "dp_w"] == pytest.approx(300 + d2, abs=6)


# ---------- M4: OFF during a long inrush tail ----------

M4_CASES = list(itertools.product((0.2, 0.3, 0.4), (100, 400, 1000), ("clean", "noisy", "heavy")))


def _noise(name, seed=2):
    return {"clean": {}, "noisy": dict(seed=seed, **NOISY), "heavy": dict(seed=seed, **HEAVY)}[name]


@pytest.mark.parametrize("tau, p_w, noise", M4_CASES)
def test_off_during_inrush_tail_reported(tau, p_w, noise):
    t_on, t_off = 1.5071, 1.8071  # the 100 W base load switches off 0.3 s into the tail
    listed = _listed(_events(seconds=6.0, loads=[(100, 0, 0, t_off)], inrush=[(p_w, t_on, 4, tau)], **_noise(noise)))
    assert len(listed) == 2
    on, off = _near(listed, t_on), _near(listed, t_off)
    assert len(on) == 1 and on.loc[0, "event"] == "ON" and on.loc[0, "status"] != VERIFIED
    assert len(off) == 1 and off.loc[0, "event"] == "OFF" and off.loc[0, "status"] == SPLIT_STATUS
    # heavy noise on a 4x 1 kW decay: the jump fit is biased up to ~16 % (documented, events.py)
    assert off.loc[0, "dp_w"] == pytest.approx(-100, abs=20 if noise == "heavy" else 6)


@pytest.mark.parametrize("tau, p_w, noise", M4_CASES)
def test_inrush_tail_alone_gives_one_on_and_no_off(tau, p_w, noise):
    listed = _listed(_events(seconds=6.0, loads=[(100, 0, 0, None)], inrush=[(p_w, 1.5071, 4, tau)], **_noise(noise)))
    assert list(listed["event"]) == ["ON"]
    assert abs(listed.loc[0, "time_s"] - 1.5071) * F <= 2


# ---------- switches a few cycles apart ----------

@pytest.mark.parametrize("first, second", [(300, -100), (30, 20), (300, 200), (300, -300), (100, 300)])
def test_switches_three_cycles_apart_never_verified(first, second):
    t1, t2 = 2.0071, 2.0071 + 3 / F
    loads = [(100, 0, 0, None), _step(first, t1), _step(second, t2)]
    listed = _listed(_events(loads=loads))
    assert len(listed) == 1  # inseparable: one row (documented merge) ...
    assert listed.loc[0, "status"].startswith("Uncertain")  # ... never Verified
    # at one of the two switches (the larger jump wins when they are this close)
    assert min(abs(listed.loc[0, "time_s"] - t1), abs(listed.loc[0, "time_s"] - t2)) * F <= 2
    assert listed.loc[0, "event"] == "ON"


@pytest.mark.parametrize("gap", [5, 6, 7, 8, 9])
@pytest.mark.parametrize("second", [100, -100])
def test_switches_five_or_more_cycles_apart_separated(gap, second):
    t1, t2 = 2.0071, 2.0071 + gap / F
    loads = [(100, 0, 0, None), (300, 0, t1, None), _step(second, t2)]
    listed = _listed(_events(loads=loads))
    assert list(listed["status"]) == ["Uncertain: contains another switch during settling (split)", SPLIT_STATUS]
    assert np.allclose(listed["dp_w"], [300, second], atol=1.0)
    assert np.allclose(listed["time_s"], [t1, t2], atol=2 / F)


# ---------- shapes that are not switches ----------

WOBBLE = list(itertools.product((10, 25, 50, 150), (0.8, 1.6, 2.0), ("clean", "s0", "s1")))


@pytest.mark.parametrize("amp, period, noise", WOBBLE)
def test_smooth_oscillation_returning_to_baseline_not_listed(amp, period, noise):
    # two full periods starting and ending at the baseline (no step anywhere)
    kw = {} if noise == "clean" else dict(seed=int(noise[1]), **NOISY)
    events = _events(seconds=6.0, loads=[(200, 0, 0, None)], wobble=[(amp, period, 1.0, 1.0 + 2 * period)], **kw)
    assert len(_listed(events)) == 0, events[["time_s", "dp_w", "status"]].to_string()


EXPO = list(itertools.product((10, 50, 300), (0.067, 0.1, 0.133, 0.167), ("clean", "s0")))


@pytest.mark.parametrize("d_w, tau, noise", EXPO)
def test_exponential_approach_never_verified_or_soft(d_w, tau, noise):
    # Conservative behaviour (events.py docstring): an exponential approach is not presented as a
    # soft start and never Verified; if its abrupt start passes the jump tests it is listed only as
    # a gradual / multi-step change.
    kw = {} if noise == "clean" else dict(seed=0, **NOISY)
    listed = _listed(_events(loads=[(200, 0, 0, None)], expo=[(d_w, 2.0071, tau)], **kw))
    assert len(listed) <= 1
    assert all(s.startswith(f"Uncertain: {MULTI_STEP_REASON}") for s in listed["status"])


@pytest.mark.parametrize("p_w, dur", list(itertools.product((10, 50, 300), (0.2, 0.3, 0.4, 0.5))))
@pytest.mark.parametrize("seed", [0, 1, 2])
def test_ramp_inside_slow_drift_not_listed(p_w, dur, seed):
    # Soft rise while the background keeps drifting (0.05 W/cycle). Round 5 (F2) made the level
    # stability test drift-aware, so a soft start during slow drift is now reported instead of
    # being dropped (Round 3 expected no row). It must be at most one ON row, never Verified, with
    # ΔP = rise + the drift accumulated during it, at the true onset (within 2 cycles).
    events = _events(loads=[(200, 0, 0, None)], ramps=[(0, p_w, 2.0071, 2.0071 + dur), (0, 12, 0.5, 4.5)], seed=seed, **NOISY)
    listed = _listed(events)
    assert len(listed) <= 1, events[["time_s", "dp_w", "status"]].to_string()
    for r in listed.itertuples():
        assert r.status.startswith("Uncertain: soft transition"), r.status
        assert r.event == "ON"
        drift = 0.05 * dur * 60
        assert abs(r.dp_w - (p_w + drift)) <= max(3.0, 0.05 * p_w), r.dp_w
        assert abs(r.time_s - 2.0071) <= 2 / 60


@pytest.mark.parametrize("p_w, dur", list(itertools.product((10, 50, 300), (0.6, 0.8, 1.0))))
@pytest.mark.parametrize("noise", ["clean", "s0"])
def test_ramp_longer_than_soft_start_not_listed(p_w, dur, noise):
    kw = {} if noise == "clean" else dict(seed=0, **NOISY)
    events = _events(loads=[(200, 0, 0, None)], ramps=[(0, p_w, 2.0071, 2.0071 + dur)], **kw)
    assert len(_listed(events)) == 0, events[["time_s", "dp_w", "status"]].to_string()


# ---------- genuine soft starts ----------

@pytest.mark.parametrize("p_w, dur, base", list(itertools.product((10, 50, 300), (0.2, 0.3, 0.5), (50, 500))))
def test_soft_start_listed_on_any_base_load(p_w, dur, base):
    t = 2.0071
    listed = _listed(_events(loads=[(base, 0, 0, None)], soft=[(p_w, t, dur)]))
    assert len(listed) == 1
    e = listed.loc[0]
    assert e["status"].startswith("Uncertain: soft transition over ")
    assert e["event"] == "ON"
    assert abs(e["time_s"] - t) * F <= 2
    assert e["dp_w"] == pytest.approx(p_w, rel=0.02)


@pytest.mark.parametrize("p_w, dur", list(itertools.product((50, 300), (0.2, 0.3, 0.5))))
@pytest.mark.parametrize("seed", [0, 1])
def test_noisy_soft_start_listed(p_w, dur, seed):
    t = 2.0071
    listed = _listed(_events(loads=[(200, 0, 0, None)], soft=[(p_w, t, dur)], seed=seed, **NOISY))
    assert len(listed) == 1
    assert listed.loc[0, "status"].startswith("Uncertain: soft transition over ")
    assert abs(listed.loc[0, "time_s"] - t) * F <= 3
    assert listed.loc[0, "dp_w"] == pytest.approx(p_w, rel=0.03)
