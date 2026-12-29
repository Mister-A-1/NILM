from pathlib import Path
p = Path("tests/phase2/test_p2_events.py"); s = p.read_text(encoding="utf-8")
def rep(old, new):
    global s
    assert old in s, old
    s = s.replace(old, new)
rep('''def test_overlapping_events_merged_and_uncertain():
    # Two ON steps 12 cycles apart: CUSUM finds both, but they are closer than W + 2*guard (16 cycles),
    # so they are merged into one event whose net dP is reported as uncertain.
    events, ver = _events([(A(100), 0, 0, None), (A(300), 0, 2.0, None), (A(500), 0, 2.0 + 12 * CYCLE, None)])
    assert ver["n_candidates"] == 2
    assert len(events) == 1
    assert events.loc[0, "status"] == "Uncertain: 2 overlapping candidates merged"
    assert events.loc[0, "n_merged"] == 2
    assert events.loc[0, "dp_w"] == pytest.approx(800, rel=0.01)''', '''def test_closely_spaced_switches_separated_and_uncertain():
    # Two ON steps 12 cycles apart: CUSUM finds both, but they are closer than W + 2*guard (16 cycles),
    # so their windows overlap. Each has its own sudden jump, so both are reported with the jump as
    # signature (not one merged net step), and both stay Uncertain.
    events, ver = _events([(A(100), 0, 0, None), (A(300), 0, 2.0, None), (A(500), 0, 2.0 + 12 * CYCLE, None)])
    assert ver["n_candidates"] == 2
    assert list(events["status"]) == ["Uncertain: closely spaced switches (ΔP from jump)"] * 2
    assert list(events["event"]) == ["ON", "ON"]
    assert np.allclose(events["dp_w"], [300, 500], rtol=0.01)
    assert np.allclose(events["time_s"], [2.0, 2.0 + 12 * CYCLE], atol=2 * CYCLE)


def test_overlapping_jumps_merged_and_uncertain():
    # Two switches whose jump kernels overlap cannot be separated: one merged, uncertain event.
    events, ver = _events([(A(100), 0, 0, None), (A(300), 0, 2.0, None), (A(500), 0, 2.0 + 6 * CYCLE, None)])
    shown = events[~events["status"].str.startswith("Rejected")].reset_index(drop=True)
    assert len(shown) == 1
    assert shown.loc[0, "status"] == "Uncertain: gradual or multi-step change"
    assert shown.loc[0, "dp_w"] == pytest.approx(800, rel=0.01)''')
rep('''def test_unsteady_window_flagged():
    # Background load fluctuating strongly before the step: the step must not be reported as Verified.''',
    '''def test_step_after_load_wobble_reported_at_the_step():
    # Background load fluctuating strongly (3 Hz, +-8 %) from 1.0 s, then a 1500 W switch at 2.0 s.''')
rep('''    # CUSUM alarms when the wobble starts (1.0 s) and the wobble's own +-20 W jumps block
    # re-anchoring, so the event keeps the 1.0 s CUSUM timestamp (known limitation) but is flagged:
    # most of the 1500 W does not happen at that cycle.
    assert len(events) == 1
    assert events.loc[0, "status"] == "Uncertain: gradual or multi-step change"
    assert events.loc[0, "dp_w"] == pytest.approx(1500, rel=0.02)
    assert abs(events.loc[0, "abrupt_dp_w"]) < 0.5 * events.loc[0, "dp_w"]''', '''    # CUSUM alarms when the wobble starts (1.0 s) and waits for a steady reference until after the
    # switch; the paused cycles are scanned, the switch is found at its own cycle, and nothing is left
    # to report at the wobble onset.
    shown = events[~events["status"].str.startswith("Rejected")].reset_index(drop=True)
    assert len(shown) == 1
    assert shown.loc[0, "time_s"] == pytest.approx(2.0, abs=2 * CYCLE)
    assert shown.loc[0, "event"] == "ON"
    assert shown.loc[0, "dp_w"] == pytest.approx(1500, rel=0.01)
    assert shown.loc[0, "status"] == "Uncertain: switch inside transition of previous candidate"
    onset = events[events["time_s"] < 1.5]
    assert list(onset["status"]) == ["Rejected: no switch left after split"]''')
rep('''    assert "backward CUSUM" in summary["Initial reference start"]
    assert summary["Cycles not monitored (settling after alarms)"] == 0''', '''    assert "backward CUSUM" in summary["Initial reference start"]
    assert "first complete cycle" in summary["Initial reference start"]  # first-cycle limit stated
    assert summary["Cycles not monitored (settling after alarms)"] == 0''')
p.write_text(s, encoding="utf-8")
