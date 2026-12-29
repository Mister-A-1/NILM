"""Regression tests for the second audit round: steps on drifting backgrounds (H1), soft starts (M2),
switches during inrush settling (M3), decaying inrush tails (M4) and early/first-cycle limits (L5).

All waveforms are synthetic (p2_steps), built from known loads; no dataset values are used.
"""

import numpy as np
import pytest
from p2_steps import step_waveform, watts_to_amps

from phase2.cusum import detect_changes
from phase2.events import VERIFIED, verify_events
from phase2.features import cycle_features
from phase2.jumps import jump_statistics, significant_jumps

A = watts_to_amps
CYCLE = 1 / 60


def _events(**kw):
    v, i, fs = step_waveform(**kw)
    f, win = cycle_features(v, i, fs)
    cands, info = detect_changes(f["p_w"].to_numpy())
    events, ver = verify_events(f, cands, info["sigma_w"], fs, win["consistent"])
    return events, ver, info


def _listed(events):
    return events[~events["status"].str.startswith("Rejected")].reset_index(drop=True)


# ---------- jump statistic ----------

def test_jump_statistic_is_zero_on_ramps_and_exact_on_steps():
    x = np.arange(300, dtype=float)
    ramp = 100 + 0.33 * x
    k, s, _ = jump_statistics(ramp, 4, 3, 0.0, 3.0)
    assert np.nanmax(np.abs(k)) < 1e-9 and significant_jumps(k, s, 0, 299, 5.0, 7) == []
    step = ramp + 30.0 * (x >= 150)
    step[150] -= 12.0  # partial switch cycle
    k, s, _ = jump_statistics(step, 4, 3, 0.0, 3.0)
    assert significant_jumps(k, s, 0, 299, 5.0, 7) == [150]
    assert k[150] == pytest.approx(30.0, abs=1e-6)


# ---------- H1: steps on drifting backgrounds ----------

@pytest.mark.parametrize("base_w", [100.0, 300.0])
@pytest.mark.parametrize("dp", [300.0, 30.0, -30.0, 10.0])
def test_step_during_ramp_found_at_the_step(base_w, dp):
    # 0 -> 60 W ramp over 3 s (0.33 W/cycle), switch at 2.5 s in the middle of it.
    load = (A(abs(dp)), 0, 2.5, None) if dp > 0 else (A(abs(dp)), 0, 0, 2.5)
    events, _, _ = _events(loads=[(A(base_w), 0, 0, None), load], seconds=5.0, ramps=[(0, A(60), 0, 1.0, 4.0)])
    listed = _listed(events)
    assert len(listed) == 1  # the switch, and nothing for the ramp
    e = listed.loc[0]
    assert e["time_s"] == pytest.approx(2.5, abs=2 * CYCLE)
    assert e["event"] == ("ON" if dp > 0 else "OFF")
    assert e["abrupt_dp_w"] == pytest.approx(dp, abs=1.0)  # trend-corrected jump = the switch itself
    assert e["status"].startswith("Uncertain")  # its windows carry the ramp's slope
    assert not events["status"].str.startswith("Rejected: gradual").loc[events["time_s"].sub(2.5).abs() < 0.05].any()


@pytest.mark.parametrize("rate_w_per_cycle", [0.05, 0.1])
@pytest.mark.parametrize("dp", [10.0, 20.0])
def test_small_step_on_slow_drift_verified(rate_w_per_cycle, dp):
    # 50 W base drifting upward; CUSUM's change point lands well before the step.
    events, _, _ = _events(loads=[(A(dp), 0, 3.0, None)], seconds=5.0, drift=(A(rate_w_per_cycle * 60), A(50)))
    listed = _listed(events)
    assert len(listed) == 1
    e = listed.loc[0]
    assert e["status"] == VERIFIED and e["event"] == "ON"
    assert e["time_s"] == pytest.approx(3.0, abs=2 * CYCLE)
    assert e["abrupt_dp_w"] == pytest.approx(dp, abs=0.5)
    assert e["dp_w"] == pytest.approx(dp, abs=2.0)


def test_drift_then_two_close_steps_both_found():
    events, _, _ = _events(loads=[(A(40), 0, 3.0, None), (A(25), 0, 3.3, None)], seconds=5.0, drift=(A(6), A(50)))
    listed = _listed(events)
    assert list(listed["status"]) == [VERIFIED, VERIFIED]
    assert np.allclose(listed["time_s"], [3.0, 3.3], atol=2 * CYCLE)
    assert np.allclose(listed["abrupt_dp_w"], [40, 25], atol=0.5)


def test_step_inside_cusum_settling_wait_is_examined():
    # +300 W on the ramp makes CUSUM wait for a steady reference; the waiting cycles are scanned.
    events, _, info = _events(loads=[(A(100), 0, 0, None), (A(300), 0, 2.5, None)], seconds=5.0,
                              ramps=[(0, A(60), 0, 1.0, 4.0)])
    assert info["settling_cycles_skipped"] > 0
    listed = _listed(events)
    assert len(listed) == 1 and listed.loc[0]["time_s"] == pytest.approx(2.5, abs=2 * CYCLE)


# ---------- M2: soft starts vs slow drift ----------

@pytest.mark.parametrize("p_w, rise_cycles", [(10, 8), (10, 10), (10, 20), (50, 10), (50, 20), (300, 10), (300, 20)])
def test_soft_start_reported_uncertain(p_w, rise_cycles):
    events, _, _ = _events(loads=[(A(100), 0, 0, None)], soft=[(A(p_w), 2.0, rise_cycles / 60)])
    listed = _listed(events)
    assert len(listed) == 1
    e = listed.loc[0]
    assert e["status"].startswith("Uncertain: soft transition over ")
    assert e["event"] == "ON"
    assert e["time_s"] == pytest.approx(2.0, abs=2 * CYCLE)  # start of the rise
    assert e["dp_w"] == pytest.approx(p_w, rel=0.02)


@pytest.mark.parametrize("ramp", [
    ((A(120), A(90), 1.5, 4.5), 5.0),  # 120 -> 90 W over 3 s
    ((0, A(40), 2.0, 4.0), 5.0),  # 0 -> 40 W over 2 s
    ((0, A(40), 2.0, 3.0), 5.0),  # +40 W over 1 s
    ((0, A(40), 2.0, 7.0), 8.0),  # +40 W over 5 s
    ((A(40), 0, 2.0, 3.0), 5.0),  # -40 W over 1 s
    ((A(40), 0, 2.0, 4.0), 5.0),  # -40 W over 2 s
    ((A(40), 0, 2.0, 7.0), 8.0),  # -40 W over 5 s
    ((A(10), 0, 0.5, 5.5), 6.0),  # -10 W over 5 s
])
def test_slow_drift_not_listed(ramp):
    (a0, a1, t0, t1), seconds = ramp
    events, ver, _ = _events(loads=[(A(100), 0, 0, None)], seconds=seconds, ramps=[(a0, a1, 0, t0, t1)])
    assert len(_listed(events)) == 0, events[["time_s", "dp_w", "status"]].to_string()


@pytest.mark.parametrize("seed", range(3))
def test_noisy_slow_drift_not_listed(seed):
    events, _, _ = _events(loads=[(A(100), 0, 0, None)], seconds=5.0, ramps=[(0, A(40), 0, 2.0, 4.0)],
                           i_noise=0.05, v_noise=0.3, seed=seed)
    assert len(_listed(events)) == 0


# ---------- M3: second switch during inrush settling ----------

def test_switch_during_inrush_settling_reported_separately():
    # 300 W ON with 5x inrush (tau 0.1 s) at 2.0 s, plus a 30 W ON 18 cycles later.
    events, _, _ = _events(loads=[(A(100), 0, 0, None), (A(30), 0, 2.0 + 18 * CYCLE, None)],
                           inrush=[(A(300), 2.0, 5, 0.1)])
    listed = _listed(events)
    assert list(listed["status"]) == ["Uncertain: contains another switch during settling (split)",
                                      "Uncertain: switch inside transition of previous candidate"]
    assert list(listed["event"]) == ["ON", "ON"]
    assert np.allclose(listed["time_s"], [2.0, 2.0 + 18 * CYCLE], atol=2 * CYCLE)
    assert np.allclose(listed["dp_w"], [300, 30], atol=3.0)


def test_staircase_within_settling_split():
    # Two clean ON steps 8 cycles apart (one CUSUM candidate): the second is split off exactly.
    events, ver, _ = _events(loads=[(A(100), 0, 0, None), (A(300), 0, 2.0, None), (A(200), 0, 2.0 + 8 * CYCLE, None)])
    listed = _listed(events)
    assert ver["n_candidates"] == 1
    assert list(listed["status"]) == ["Uncertain: contains another switch during settling (split)",
                                      "Uncertain: switch inside transition of previous candidate"]
    assert np.allclose(listed["dp_w"], [300, 200], atol=0.5)


# ---------- M4: decaying inrush tails ----------

@pytest.mark.parametrize("tau", [0.2, 0.3, 0.4])
def test_inrush_tail_gives_no_false_off(tau):
    events, _, _ = _events(loads=[(A(100), 0, 0, None)], seconds=6.0, inrush=[(A(400), 1.0, 3, tau)])
    listed = _listed(events)
    assert len(listed) == 1
    assert listed.loc[0]["event"] == "ON" and listed.loc[0]["time_s"] == pytest.approx(1.0, abs=2 * CYCLE)
    assert (events["event"][events["time_s"] > 1.2].isin(["OFF"]) & ~events["status"].str.startswith("Rejected")).sum() == 0


def test_large_fast_inrush_tail_gives_no_false_off():
    events, _, _ = _events(loads=[(A(100), 0, 0, None)], seconds=6.0, inrush=[(A(1000), 1.0, 6, 0.2)])
    assert list(_listed(events)["event"]) == ["ON"]


def test_genuine_off_after_inrush_tail_detected():
    events, _, _ = _events(loads=[(A(100), 0, 0, None), (A(-400), 0, 4.0, None)], seconds=6.0,
                           inrush=[(A(400), 1.0, 3, 0.3)])
    listed = _listed(events)
    assert list(listed["event"]) == ["ON", "OFF"]
    off = listed.loc[1]
    assert off["status"] == VERIFIED
    assert off["time_s"] == pytest.approx(4.0, abs=2 * CYCLE)
    assert off["dp_w"] == pytest.approx(-400, rel=0.01)


# ---------- L5: first-cycle limit ----------

def test_switch_before_first_complete_cycle_cannot_be_detected():
    # Documented limit: the first rising zero crossing of this waveform is at 1.7 ms; a switch before
    # it leaves no complete cycle at the old level, so there is no pre-level and nothing to detect.
    events, ver, info = _events(loads=[(A(100), 0, 0, None), (A(300), 0, 0.001, None)])
    assert ver["n_candidates"] == 0 and len(events) == 0
    assert info["initial_reference_cycle"] == 0


def test_switch_inside_first_cycle_flagged_with_unreliable_dp():
    # A switch inside cycle 0 leaves only that partial cycle as pre-level: reported near-boundary,
    # with a dP that is known to be wrong (150 W measured for 300 W) - hence not Verified.
    events, _, _ = _events(loads=[(A(100), 0, 0, None), (A(300), 0, 0.01, None)])
    listed = _listed(events)
    assert len(listed) == 1
    assert listed.loc[0]["status"] == "Uncertain: near boundary"
    assert listed.loc[0]["dp_w"] == pytest.approx(150, abs=1)


def test_switch_in_second_cycle_flagged_with_unreliable_dp():
    # Only cycle 0 is available as pre-level: reported, but as near-boundary (dP not trusted).
    events, _, _ = _events(loads=[(A(100), 0, 0, None), (A(300), 0, 0.02, None)])
    listed = _listed(events)
    assert len(listed) == 1
    assert listed.loc[0]["status"] == "Uncertain: near boundary"
    assert listed.loc[0]["event"] == "ON"
