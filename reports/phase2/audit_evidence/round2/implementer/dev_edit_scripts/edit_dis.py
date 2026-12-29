from pathlib import Path
p = Path("src/phase2/disaggregation.py"); s = p.read_text(encoding="utf-8")
def rep(old, new):
    global s
    assert old in s, old
    s = s.replace(old, new)
rep('''        return "cycle 0 (0.000 s)"
    return f"cycle {c} ({features['time_s'].iloc[c]:.3f} s); earlier cycles checked by backward CUSUM only"''',
'''        return "cycle 0 (0.000 s); a switch before the end of the first complete cycle has no pre-level"
    return (f"cycle {c} ({features['time_s'].iloc[c]:.3f} s); cycles 0-{c - 1} checked by backward CUSUM only "
            "(at most one change; none before the end of the first complete cycle)")''')
rep('''        ("Cycles not monitored (settling after alarms)", cusum_info["settling_cycles_skipped"], "cycles"),''',
    '''        ("Cycles not monitored (settling after alarms)", cusum_info["settling_cycles_skipped"],
         "cycles (CUSUM paused; scanned for jumps)"),''')
p.write_text(s, encoding="utf-8")
