from pathlib import Path
p = Path("tests/phase2/test_p2_transitions.py"); s = p.read_text(encoding="utf-8")
old = '''def test_switch_before_first_complete_cycle_cannot_be_detected():
    # Documented limit: no complete cycle exists before the switch, so there is no pre-level.
    events, ver, info = _events(loads=[(A(100), 0, 0, None), (A(300), 0, 0.01, None)])
    assert ver["n_candidates"] == 0 and len(events) == 0
    assert info["initial_reference_cycle"] == 0
'''
assert old in s
s = s.replace(old, '''def test_switch_before_first_complete_cycle_cannot_be_detected():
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
''')
p.write_text(s, encoding="utf-8")
p = Path("src/phase2/cusum.py"); s = p.read_text(encoding="utf-8")
old = '''First-cycle limit: features exist only for complete cycles (between two measured rising zero
crossings). A switch before the end of the first complete cycle (cycle 0) therefore has no pre-event
level at all and cannot be detected; the recording simply starts at the new level. A switch inside
cycle 1 has cycle 0 (a single cycle, which may itself be partial for the load) as its only pre-level,
so its dP is unreliable (e.g. 170.5 W measured for a 300 W step at 0.02 s); it is reported as
"Uncertain: near boundary".'''
assert old in s
s = s.replace(old, '''First-cycle limit: features exist only for complete cycles (between two measured rising zero
crossings). A switch before the first rising zero crossing leaves no complete cycle at the old
level: there is no pre-event level and it cannot be detected (the recording simply starts at the new
level). A switch inside cycle 0 or 1 leaves a single cycle (cycle 0, possibly partial) as the only
pre-level, so its dP is unreliable (e.g. 170.5 W or 150 W measured for 300 W steps); it is reported as
"Uncertain: near boundary".''')
p.write_text(s, encoding="utf-8")
p = Path("src/phase2/disaggregation.py"); s = p.read_text(encoding="utf-8")
for old, new in (('''a switch before the end of the first complete cycle has no pre-level"''', '''a switch before the first complete cycle has no pre-level; one inside cycle 0-1 has an unreliable dP"'''),
                 ('''"(at most one change; none before the end of the first complete cycle)")''', '''"(at most one change; none before the first complete cycle)")''')):
    assert old in s
    s = s.replace(old, new)
p.write_text(s, encoding="utf-8")
p = Path("tests/phase2/test_p2_events.py"); s = p.read_text(encoding="utf-8")
old = '''    assert "first complete cycle" in summary["Initial reference start"]  # first-cycle limit stated'''
assert old in s
p.write_text(s, encoding="utf-8")
