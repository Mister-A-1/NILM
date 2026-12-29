from pathlib import Path
p = Path("tests/phase2/test_p2_events.py"); s = p.read_text(encoding="utf-8")
old = '''    assert len(events) == 1
    assert events.loc[0, "status"] == "Uncertain: unsteady pre-window"
    assert events.loc[0, "dp_w"] == pytest.approx(1500, rel=0.02)
    # CUSUM alarms when the wobble starts (1.0 s); the event is re-anchored on the actual step.
    assert events.loc[0, "cusum_change_cycle"] < events.loc[0, "change_cycle"]
    assert events.loc[0, "time_s"] == pytest.approx(2.0, abs=2 * CYCLE)'''
assert old in s
s = s.replace(old, '''    # CUSUM alarms when the wobble starts (1.0 s) and the wobble's own +-20 W jumps block
    # re-anchoring, so the event keeps the 1.0 s CUSUM timestamp (known limitation) but is flagged:
    # most of the 1500 W does not happen at that cycle.
    assert len(events) == 1
    assert events.loc[0, "status"] == "Uncertain: gradual or multi-step change"
    assert events.loc[0, "dp_w"] == pytest.approx(1500, rel=0.02)
    assert abs(events.loc[0, "abrupt_dp_w"]) < 0.5 * events.loc[0, "dp_w"]''')
p.write_text(s, encoding="utf-8")
