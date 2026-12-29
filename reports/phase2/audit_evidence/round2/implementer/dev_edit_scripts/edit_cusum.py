from pathlib import Path
p = Path("src/phase2/cusum.py"); s = p.read_text(encoding="utf-8")
def rep(old, new):
    global s
    assert old in s, old
    s = s.replace(old, new)
rep('''CANDIDATE_COLUMNS = ["change_cycle", "alarm_cycle", "direction", "backward"]''',
    '''CANDIDATE_COLUMNS = ["change_cycle", "alarm_cycle", "direction", "backward", "resume_cycle"]''')
rep('''    rows, unsteady_restarts, start, skipped, initial_ref = [], 0, 0, 0, None
    while True:
        s, found = _reference_start(steady, spread, spread_ok, start, cfg)
        if s is None:
            break''', '''    rows, unsteady_restarts, start, skipped, initial_ref, pending = [], 0, 0, 0, None, None
    while True:
        s, found = _reference_start(steady, spread, spread_ok, start, cfg)
        if pending is not None:  # where monitoring resumed after the previous alarm
            rows[pending][4] = p.size if s is None else s
        if s is None:
            break''')
rep('''            if back is not None:
                rows.append((*back, 1))''', '''            if back is not None:
                rows.append([*back, 1, back[0] + 1])''')
rep('''        rows.append((change, alarm, direction, 0))''', '''        rows.append([change, alarm, direction, 0, p.size])
        pending = len(rows) - 1''')
rep('''    forward time) and backward (1 if found by the backward pass over the initial blind interval).''',
    '''    forward time), backward (1 if found by the backward pass over the initial blind interval) and
    resume_cycle (first cycle of the reference used after this alarm; cycles alarm+1 .. resume-1 were
    a settling wait in which CUSUM did not run - events.py scans them with the jump statistic).''')
rep('''that wait is therefore absorbed into the first event; verification flags it only when the transition
is not abrupt or does not settle like an inrush (events.py). The total number of unmonitored cycles
is returned as info["settling_cycles_skipped"] and reported in the summary.''', '''that wait is not seen by CUSUM. Each candidate therefore records resume_cycle, and verification
(events.py) scans every cycle from the change point up to resume_cycle with the trend-corrected jump
statistic, so no cycle is left unexamined: a switch found there either becomes the event's anchor
or is reported as a separate (split) event. The number of waiting cycles is returned as
info["settling_cycles_skipped"] and reported in the summary.''')
p.write_text(s, encoding="utf-8")
