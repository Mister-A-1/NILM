from pathlib import Path
p = Path("src/phase2/events.py"); s = p.read_text(encoding="utf-8")
def rep(old, new):
    global s
    assert old in s, old
    s = s.replace(old, new)
rep('''        if (len(group) == 1 and region and abs(region[0] - first) > s and not jumps(first - s, first + s)
                and not _staircase(region[0], lo)):
            first = last = region[0]  # re-anchor on the actual switch
        wd = _windows(p, first, last, limit, sigma, cfg)''', '''        wd = _windows(p, first, last, limit, sigma, cfg)
        if (len(group) == 1 and region and abs(region[0] - first) > s and not jumps(first - s, first + s)
                and not _staircase(region[0], lo)):
            x = region[0]
            wx = _windows(p, x, x, limit, sigma, cfg)
            if wx["have"] and abs(k_p[x]) >= cfg.reanchor_min_fraction * abs(_delta(p, wx)):
                first = last = x  # re-anchor on the actual switch
                wd = wx''')
rep('''    min_abrupt_fraction: float = 0.5  # at least half of dP must occur in the sudden jump to be a single switch
''', '''    min_abrupt_fraction: float = 0.5  # at least half of dP must occur in the sudden jump to be a single switch
    reanchor_min_fraction: float = 0.8  # a re-anchored jump must explain >= 80 % of its dP (clean switch, not
    #                                     part of a longer soft rise, which a 3-cycle kernel only partly covers)
''')
rep('''+- jump_search_cycles), the jump lies further away than that, and no other''', '''+- jump_search_cycles), the jump lies further away than that, it explains at least
reanchor_min_fraction of the dP measured around it (so it is a clean switch and not the middle of a
longer soft rise), and no other''')
p.write_text(s, encoding="utf-8")
