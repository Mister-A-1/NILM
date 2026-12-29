import numpy as np
import pytest
from openpyxl import load_workbook
from p2_steps import step_waveform, watts_to_amps

from phase2.cusum import detect_changes
from phase2.disaggregation import UNASSIGNED, disaggregate
from phase2.events import CANCEL_REASON, MULTI_IN_TRANSITION_REASON, RETURN_REASON, SPLIT_STATUS, TRANSIENT_REASON, VERIFIED, verify_events
from phase2.features import cycle_features
from phase2.report import EVENT_COLUMNS, EVENTS_SHEET, SUMMARY_SHEET

A = watts_to_amps
CYCLE = 1 / 60


def _events(loads, q_reliable=None, **kw):
    v, i, fs = step_waveform(loads, **kw)
    f, win = cycle_features(v, i, fs)
    cands, info = detect_changes(f["p_w"].to_numpy())
    ok = win["consistent"] if q_reliable is None else q_reliable
    events, ver = verify_events(f, cands, info["sigma_w"], fs, ok)
    return events, ver


def _verified(events):
    return events[events["status"] == VERIFIED].reset_index(drop=True)


def test_on_and_off_signatures_accurate():
    # 800 W @ 30 deg lag: P = 800 W, Q = 800 * tan(30) = 461.9 var, on a 100 W resistive base.
    irms = A(800, phi_deg=30)
    events, ver = _events([(A(100), 0, 0, None), (irms, 30, 1.0013, 2.5)])
    ev = _verified(events)
    assert list(ev["event"]) == ["ON", "OFF"] and ver["n_rejected"] == 0
    assert ev.loc[0, "dp_w"] == pytest.approx(800, rel=0.005)
    assert ev.loc[1, "dp_w"] == pytest.approx(-800, rel=0.005)
    assert ev.loc[0, "dq_var"] == pytest.approx(800 * np.tan(np.pi / 6), rel=0.01)
    assert ev.loc[1, "dq_var"] == pytest.approx(-800 * np.tan(np.pi / 6), rel=0.01)
    # total Irms phasor sum: |I_base + I_app| - I_base
    base = A(100)
    total = abs(base + irms * np.exp(-1j * np.pi / 6))
    assert ev.loc[0, "dirms_a"] == pytest.approx(total - base, rel=0.005)
    assert ev.loc[0, "time_s"] == pytest.approx(1.0013, abs=2 * CYCLE)
    assert ev.loc[1, "time_s"] == pytest.approx(2.5, abs=2 * CYCLE)


@pytest.mark.parametrize("dp", [10.0, 15.0, 20.0])
def test_small_event_on_background_verified(dp):
    events, _ = _events([(A(300), 20, 0, None), (A(dp), 0, 2.0, 3.0)])
    ev = _verified(events)
    assert list(ev["event"]) == ["ON", "OFF"]
    assert ev.loc[0, "dp_w"] == pytest.approx(dp, abs=0.5)
    assert ev.loc[1, "dp_w"] == pytest.approx(-dp, abs=0.5)


def test_no_change_signal_has_no_events():
    events, ver = _events([(A(500), 25, 0, None)])
    assert len(events) == 0 and ver["n_candidates"] == 0


@pytest.mark.parametrize("seed", range(5))
def test_noisy_signal_events_verified_without_extras(seed):
    loads = [(A(400), 10, 0, None), (A(150), 0, 1.0, 3.0), (A(60, phi_deg=45), 45, 2.0, None)]
    events, ver = _events(loads, seconds=4.0, i_noise=0.05, v_noise=0.5, jitter=0.002, seed=seed)
    shown = events[~events["status"].str.startswith("Rejected")]
    assert list(shown["event"]) == ["ON", "ON", "OFF"]
    assert (shown["status"] == VERIFIED).all()
    assert np.allclose(shown["dp_w"], [150, 60, -150], atol=3)
    assert np.allclose(shown["time_s"], [1.0, 2.0, 3.0], atol=2 * CYCLE)


def test_multiple_separated_events():
    loads = [(A(50), 0, 0, None), (A(200), 0, 0.5, 1.5), (A(1000, phi_deg=20), 20, 1.0, 3.0), (A(75, phi_deg=60), 60, 2.0, 3.5)]
    events, ver = _events(loads)
    ev = _verified(events)
    assert len(ev) == ver["n_candidates"] == 6
    assert list(ev["event"]) == ["ON", "ON", "OFF", "ON", "OFF", "OFF"]
    assert np.allclose(ev["dp_w"], [200, 1000, -200, 75, -1000, -75], rtol=0.01)
    assert np.allclose(ev["time_s"], [0.5, 1.0, 1.5, 2.0, 3.0, 3.5], atol=2 * CYCLE)


@pytest.mark.parametrize("t_step", [0.2, 3.9])
def test_events_near_boundaries_flagged(t_step):
    events, _ = _events([(A(100), 0, 0, None), (A(300), 0, t_step, None)])
    assert len(events) == 1
    assert events.loc[0, "status"] == "Uncertain: near boundary"
    assert events.loc[0, "dp_w"] == pytest.approx(300, rel=0.01)
    assert events.loc[0, "event"] == "ON"


def test_short_spike_listed_uncertain_never_verified():
    # 3-cycle 900 W spike that returns to baseline: an ON and an OFF closer than the jump kernel. The
    # significant jump must not disappear (one row), but the level returns, so it is never Verified.
    events, ver = _events([(A(200), 0, 0, None), (A(900), 0, 2.0, 2.0 + 3 * CYCLE)])
    assert ver["n_verified"] == 0 and ver["n_rejected"] == 0
    assert len(events) == 1
    e = events.loc[0]
    # ON and OFF closer than the fit windows that cancel: one row, the net change, a dedicated status
    # (round 5, owner decision: the edges are not an appliance signature)
    assert e["status"].startswith(f"Uncertain: {CANCEL_REASON}")
    assert e["time_s"] == pytest.approx(2.0, abs=2 * CYCLE)
    assert abs(e["dp_w"]) <= 3.0 and abs(e["dirms_a"]) < 0.05  # net change, not the 900 W edge
    assert "excursion about 9" in e["status"]  # the edge size is in the status text only


def test_inrush_transient_reported_once_with_settled_dp_not_verified():
    # Inrush: 5x current decaying over ~0.3 s on top of a 400 W load, starting at 1.5 s. One ON with the
    # settled change as dP; anything involving inrush is Uncertain (K is the jump to the inrush peak).
    v, i, fs = step_waveform([(A(100), 0, 0, None), (A(400), 0, 1.5, None)])
    t = np.arange(v.size) / fs
    after = t >= 1.5
    i = i + after * 4 * np.exp(-(t - 1.5) / 0.08) * np.sqrt(2) * A(400) * np.sin(2 * np.pi * 60 * t - np.deg2rad(37))
    f, win = cycle_features(v, i, fs)
    cands, info = detect_changes(f["p_w"].to_numpy())
    events, ver = verify_events(f, cands, info["sigma_w"], fs, win["consistent"])
    shown = events[~events["status"].str.startswith("Rejected")]
    assert len(shown) == 1
    assert shown.iloc[0]["event"] == "ON" and shown.iloc[0]["status"] == f"Uncertain: {TRANSIENT_REASON}"
    assert shown.iloc[0]["dp_w"] == pytest.approx(400, rel=0.02)
    assert shown.iloc[0]["abrupt_dp_w"] > 1000


def test_closely_spaced_switches_separated_and_uncertain():
    # Two ON steps 12 cycles apart: CUSUM finds both, but they are closer than W + 2*guard (16 cycles),
    # so their windows overlap. Each has its own sudden jump, so both are reported with the jump as
    # signature (not one merged net step), and both stay Uncertain.
    events, ver = _events([(A(100), 0, 0, None), (A(300), 0, 2.0, None), (A(500), 0, 2.0 + 12 * CYCLE, None)])
    assert ver["n_candidates"] == 2
    assert list(events["status"]) == ["Uncertain: closely spaced switches (ΔP from jump)"] * 2
    assert list(events["event"]) == ["ON", "ON"]
    assert np.allclose(events["dp_w"], [300, 500], rtol=0.01)
    assert np.allclose(events["time_s"], [2.0, 2.0 + 12 * CYCLE], atol=2 * CYCLE)


def test_switches_six_cycles_apart_separated_and_uncertain():
    # Two switches 6 cycles apart (one CUSUM candidate): their fit windows do not overlap, so each is a
    # row with its own jump; neither is Verified (two switches within one settling window).
    events, ver = _events([(A(100), 0, 0, None), (A(300), 0, 2.0, None), (A(500), 0, 2.0 + 6 * CYCLE, None)])
    shown = events[~events["status"].str.startswith("Rejected")].reset_index(drop=True)
    assert list(shown["status"]) == ["Uncertain: contains another switch during settling (split)", SPLIT_STATUS]
    assert list(shown["event"]) == ["ON", "ON"]
    assert np.allclose(shown["dp_w"], [300, 500], rtol=0.01)
    assert np.allclose(shown["time_s"], [2.0, 2.0 + 6 * CYCLE], atol=2 * CYCLE)


def test_staircase_four_cycles_apart_split_uncertain():
    # Two ON steps 4 cycles apart (one CUSUM candidate). Here the partial cycles are 5 cycles apart, so
    # both jumps are found; their fits touch the other step's partial cycle, so both are Uncertain and
    # their dP is within 5 % only.
    events, ver = _events([(A(100), 0, 0, None), (A(300), 0, 2.0, None), (A(500), 0, 2.0 + 4 * CYCLE, None)])
    assert ver["n_candidates"] == 1 and ver["n_verified"] == 0
    assert list(events["status"]) == ["Uncertain: contains another switch during settling (split)", SPLIT_STATUS]
    assert np.allclose(events["dp_w"], [300, 500], rtol=0.05)
    assert np.allclose(events["time_s"], [2.0, 2.0 + 4 * CYCLE], atol=2 * CYCLE)


def test_step_after_load_wobble_reported_at_the_step():
    # Background load fluctuating strongly (3 Hz, +-8 %) from 1.0 s, then a 1500 W switch at 2.0 s.
    v, i, fs = step_waveform([(A(300), 0, 0, None), (A(1500), 0, 2.0, None)])
    t = np.arange(v.size) / fs
    wobble = (t < 2.0) * (t > 1.0) * 0.08 * np.sin(2 * np.pi * 3 * t)  # 3 Hz +-8 % load modulation
    i = i * (1 + wobble)
    f, win = cycle_features(v, i, fs)
    cands, info = detect_changes(f["p_w"].to_numpy())
    events, _ = verify_events(f, cands, info["sigma_w"], fs, win["consistent"])
    # CUSUM alarms when the wobble starts (1.0 s; its abrupt onset is a significant jump of its own) and
    # waits for a steady reference until after the switch; the paused cycles are scanned and the switch
    # is reported at its own cycle with its own jump. Nothing is Verified (unsteady background).
    assert len(events) == 2
    assert events.loc[0, "time_s"] == pytest.approx(1.0, abs=2 * CYCLE)
    assert events.loc[0, "status"] == ("Uncertain: possible multiple switches within the transition; ΔP from jump; "
                                      "contains another switch during settling (split)")
    assert events.loc[1, "time_s"] == pytest.approx(2.0, abs=2 * CYCLE)
    assert events.loc[1, "event"] == "ON"
    assert events.loc[1, "dp_w"] == pytest.approx(1500, rel=0.01)
    assert events.loc[1, "status"] == SPLIT_STATUS


def test_dq_withheld_when_windowing_unreliable():
    events, _ = _events([(A(100), 0, 0, None), (A(500, phi_deg=45), 45, 2.0, None)], q_reliable=False)
    assert len(events) == 1 and np.isnan(events.loc[0, "dq_var"])
    assert events.loc[0, "dp_w"] == pytest.approx(500, rel=0.01)


def test_inputs_not_modified():
    v, i, fs = step_waveform([(A(100), 0, 0, None), (A(500), 0, 2.0, None)])
    f, _ = cycle_features(v, i, fs)
    cands, info = detect_changes(f["p_w"].to_numpy())
    f0, c0 = f.copy(), cands.copy()
    verify_events(f, cands, info["sigma_w"], fs, True)
    assert f.equals(f0) and cands.equals(c0)


def test_pipeline_report_lists_events_unassigned(tmp_path):
    loads = [(A(100), 0, 0, None), (A(600, phi_deg=30), 30, 1.0, 3.0), (A(900), 0, 2.0 + 3 * CYCLE, 2.0 + 6 * CYCLE)]
    v, i, fs = step_waveform(loads)
    v0, i0 = v.copy(), i.copy()
    out = tmp_path / "r.xlsx"
    result = disaggregate(v, i, fs, out, recording_id="synthetic")
    assert np.array_equal(v, v0) and np.array_equal(i, i0)
    wb = load_workbook(out)
    assert wb.sheetnames == [SUMMARY_SHEET, EVENTS_SHEET]
    summary = {r[0]: r[1] for r in wb[SUMMARY_SHEET].iter_rows(min_row=2, values_only=True)}
    rows = list(wb[EVENTS_SHEET].iter_rows(values_only=True))
    assert list(rows[0]) == EVENT_COLUMNS
    body = rows[1:]
    assert [r[2] for r in body][0::2] == ["ON", "OFF"]  # the 3-cycle spike is listed (net row), never Verified
    assert all(r[0] == UNASSIGNED for r in body)
    assert body[0][6] == VERIFIED and body[2][6] == VERIFIED
    assert body[1][6].startswith(f"Uncertain: {CANCEL_REASON}") and abs(body[1][3]) <= 3.0
    assert body[0][3] == pytest.approx(600, rel=0.01) and body[2][3] == pytest.approx(-600, rel=0.01)
    assert body[0][4] == pytest.approx(600 * np.tan(np.pi / 6), rel=0.02)
    assert summary["Detected events"] == 3
    assert summary["Verified / Uncertain events"] == "2 / 1"
    assert summary["Rejected candidates (not listed)"] == result["verification"]["n_rejected"] == 0
    assert summary["CUSUM candidates"] == result["cusum"]["n_candidates"]
    assert "grouping not implemented" in summary["Anonymous appliance groups"]


# ---------- abrupt switch vs gradual change (audit finding 1) ----------

def _shown(events):
    return events[~events["status"].str.startswith("Rejected")].reset_index(drop=True)


def test_slow_positive_ramp_not_reported():
    # +40 W over 2 s (0.33 W/cycle) on a 100 W load: no step anywhere.
    events, ver = _events([(A(100), 0, 0, None)], ramps=[(0, A(40), 0, 1.0, 3.0)])
    assert ver["n_candidates"] >= 1  # CUSUM does react to the drift ...
    assert len(_shown(events)) == 0  # ... but nothing is presented as a switching event
    assert "Rejected: gradual change" in set(events["status"])
    assert (events["abrupt_dp_w"].abs() < 2).all()


def test_slow_negative_ramp_not_reported():
    # 120 W -> 90 W over 3 s, the auditor's case.
    events, ver = _events([], seconds=5.0, ramps=[(A(120), A(90), 0, 1.0, 4.0)])
    assert ver["n_candidates"] >= 1
    assert len(_shown(events)) == 0
    assert "Rejected: gradual change" in set(events["status"])


@pytest.mark.parametrize("dp", [200.0, -200.0])
def test_abrupt_step_verified_with_abrupt_part_equal_to_dp(dp):
    loads = [(A(300), 0, 0, None), (A(abs(dp)), 0, 2.0, None) if dp > 0 else (A(abs(dp)), 0, 0, 2.0)]
    events, _ = _events(loads)
    assert len(events) == 1
    assert events.loc[0, "status"] == VERIFIED
    assert events.loc[0, "event"] == ("ON" if dp > 0 else "OFF")
    assert events.loc[0, "abrupt_dp_w"] == pytest.approx(dp, rel=0.01)
    assert events.loc[0, "dp_w"] == pytest.approx(dp, rel=0.01)


@pytest.mark.parametrize("seed", range(5))
@pytest.mark.parametrize("dp", [10.0, 15.0])
def test_small_noisy_step_on_background_verified(dp, seed):
    events, _ = _events([(A(300), 0, 0, None), (A(dp), 0, 2.0, 3.0)], i_noise=0.05, v_noise=0.5,
                        jitter=0.002, seed=seed)
    shown = _shown(events)
    assert list(shown["event"]) == ["ON", "OFF"]
    assert (shown["status"] == VERIFIED).all()
    assert np.allclose(shown["dp_w"], [dp, -dp], atol=1.5)
    assert np.allclose(shown["time_s"], [2.0, 3.0], atol=2 * CYCLE)


def test_ramp_followed_by_step():
    # +40 W ramp 0.5-2.5 s, then a genuine 20 W switch at 3.4 s.
    events, _ = _events([(A(300), 0, 0, None), (A(20), 0, 3.4, None)], ramps=[(0, A(40), 0, 0.5, 2.5)])
    shown = _shown(events)
    assert len(shown) == 1
    assert shown.loc[0, "status"] == VERIFIED and shown.loc[0, "event"] == "ON"
    assert shown.loc[0, "dp_w"] == pytest.approx(20, abs=0.5)
    assert shown.loc[0, "time_s"] == pytest.approx(3.4, abs=2 * CYCLE)
    ramp = events[events["time_s"] < 2.6]
    assert len(ramp) >= 1 and (ramp["status"] == "Rejected: gradual change").all()


def test_step_during_ramp_kept_and_reanchored():
    # 50 W switch at 1.5 s in the middle of a 0.33 W/cycle ramp: CUSUM alarms early on the drift;
    # the event is re-anchored on the step and kept (uncertain, because its windows carry the slope).
    events, _ = _events([(A(300), 0, 0, None), (A(50), 0, 1.5, None)], ramps=[(0, A(40), 0, 0.5, 2.5)])
    shown = _shown(events)
    assert len(shown) == 1
    assert shown.loc[0, "status"] == "Uncertain: next candidate too close; background ramp; unsteady pre-window; ΔP from jump"
    assert shown.loc[0, "abrupt_dp_w"] == pytest.approx(50, rel=0.05)
    assert shown.loc[0, "dp_w"] == pytest.approx(50, rel=0.05) and shown.loc[0, "event"] == "ON"
    assert shown.loc[0, "time_s"] == pytest.approx(1.5, abs=2 * CYCLE)
    assert shown.loc[0, "cusum_change_cycle"] < shown.loc[0, "change_cycle"]


# ---------- early events (audit finding 2) ----------

@pytest.mark.parametrize("t_step, p_w", [(0.05, 300.0), (0.1, 300.0), (0.15, 300.0), (0.1, 12.0)])
def test_step_in_first_ten_cycles_reported(t_step, p_w):
    events, _ = _events([(A(100), 0, 0, None), (A(p_w), 0, t_step, None)])
    assert len(events) == 1
    assert events.loc[0, "status"] == "Uncertain: near boundary"
    assert events.loc[0, "event"] == "ON"
    assert events.loc[0, "dp_w"] == pytest.approx(p_w, rel=0.02)
    assert events.loc[0, "time_s"] == pytest.approx(t_step, abs=2 * CYCLE)


def test_step_at_very_beginning_reported():
    # Switch in cycle 1 (0.02 s): only cycle 0 is available as the pre-event level.
    events, _ = _events([(A(100), 0, 0, None), (A(300), 0, 0.02, None)])
    assert len(events) == 1
    assert events.loc[0, "status"] == "Uncertain: near boundary"
    assert events.loc[0, "event"] == "ON"
    assert events.loc[0, "time_s"] == pytest.approx(0.02, abs=2 * CYCLE)


def test_step_after_initial_baseline_verified():
    events, _ = _events([(A(100), 0, 0, None), (A(300), 0, 0.5, None)])
    assert len(events) == 1 and events.loc[0, "status"] == VERIFIED
    assert events.loc[0, "time_s"] == pytest.approx(0.5, abs=2 * CYCLE)


def test_initial_reference_reported_in_summary(tmp_path):
    v, i, fs = step_waveform([(A(100), 0, 0, None), (A(300), 0, 0.1, None)])
    disaggregate(v, i, fs, tmp_path / "r.xlsx")
    summary = {r[0]: r[1] for r in load_workbook(tmp_path / "r.xlsx")[SUMMARY_SHEET].iter_rows(min_row=2, values_only=True)}
    assert summary["Initial reference start"].startswith("cycle 6 (")
    assert "backward CUSUM" in summary["Initial reference start"]
    assert "first complete cycle" in summary["Initial reference start"]  # first-cycle limit stated
    assert summary["Cycles not monitored (settling after alarms)"] == 0


# ---------- off-nominal mains frequency (audit finding 3) ----------

@pytest.mark.parametrize("freq", [50.0, 59.95])
def test_verification_at_off_nominal_frequency(freq):
    irms = A(400, phi_deg=30)
    v, i, fs = step_waveform([(A(100), 0, 0, None), (irms, 30, 1.0, 3.0)], freq=freq)
    f, win = cycle_features(v, i, fs)
    assert win["consistent"] and win["estimated_frequency_hz"] == pytest.approx(freq, rel=1e-3)
    cands, info = detect_changes(f["p_w"].to_numpy())
    events, _ = verify_events(f, cands, info["sigma_w"], fs, win["consistent"])
    assert list(events["status"]) == [VERIFIED, VERIFIED]
    assert list(events["event"]) == ["ON", "OFF"]
    assert np.allclose(events["dp_w"], [400, -400], rtol=0.005)
    assert np.allclose(events["dq_var"], [400 * np.tan(np.pi / 6), -400 * np.tan(np.pi / 6)], rtol=0.01)
    assert np.allclose(events["time_s"], [1.0, 3.0], atol=2 / freq)


@pytest.mark.parametrize("freq", [50.0, 59.95])
@pytest.mark.parametrize("seed", range(3))
def test_small_noisy_step_at_off_nominal_frequency(freq, seed):
    events, _ = _events([(A(300), 0, 0, None), (A(12), 0, 2.0, 3.0)], freq=freq, i_noise=0.05,
                        v_noise=0.5, jitter=0.002, seed=seed)
    shown = _shown(events)
    assert list(shown["status"]) == [VERIFIED, VERIFIED]
    assert np.allclose(shown["dp_w"], [12, -12], atol=1.5)
    assert np.allclose(shown["time_s"], [2.0, 3.0], atol=2 / freq)
