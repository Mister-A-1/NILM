from pathlib import Path
p = Path("src/phase2/events.py"); s = p.read_text(encoding="utf-8")
def rep(old, new):
    global s
    assert old in s, old
    s = s.replace(old, new)
rep('''        if splits and (abs(dp) < min_dp or not jumps(first - s, first + s)):''',
    '''        if splits and (abs(dp) < min_dp or not [x for x in jumps(first - s, first + s) if np.sign(k_p[x]) == np.sign(dp)]):''')
rep('''less than min ΔP remains for the main event, or its anchor has no significant jump of its own (e.g.''',
    '''less than min ΔP remains for the main event, or its anchor has no significant jump of its own in the
direction of the remaining dP (e.g.''')
p.write_text(s, encoding="utf-8")
