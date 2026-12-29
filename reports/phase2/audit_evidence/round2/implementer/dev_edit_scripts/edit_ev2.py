from pathlib import Path
p = Path("src/phase2/events.py"); s = p.read_text(encoding="utf-8")
def rep(old, new):
    global s
    assert old in s, old
    s = s.replace(old, new)
rep('''        if len(group) == 1 and region and abs(region[0] - first) > s and not _staircase(region[0], lo):
            first = last = region[0]  # re-anchor on the actual switch''', '''        if (len(group) == 1 and region and abs(region[0] - first) > s and not jumps(first - s, first + s)
                and not _staircase(region[0], lo)):
            first = last = region[0]  # re-anchor on the actual switch''')
rep('''        k_known = bool(np.isfinite(s_p[max(first - s, 0) : first + s + 1]).any())''',
    '''        # K needs fit + gap clean cycles on both sides of the anchor; closer to an edge it is not judged
        k_known = first - sep >= 0 and first + sep < n''')
rep('''region is located; if it lies more than jump_search_cycles from the CUSUM change point and no other''',
    '''region is located; if the CUSUM change point has no significant jump of its own (within
+- jump_search_cycles), the jump lies further away than that, and no other''')
p.write_text(s, encoding="utf-8")
