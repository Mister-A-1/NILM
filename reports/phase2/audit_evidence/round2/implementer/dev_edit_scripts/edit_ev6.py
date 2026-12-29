from pathlib import Path
p = Path("src/phase2/events.py"); s = p.read_text(encoding="utf-8")
def rep(old, new):
    global s
    assert old in s, old
    s = s.replace(old, new)
rep('''    a, b = int(away0[0]), int(away1[-1]) + 1
''', '''    a, b = int(away0[0]), int(away1[-1]) + 1
    sign, thr = np.sign(dp), max(3.0 * sigma, 0.01 * abs(dp))
    while a - 1 > w and sign * (p[a - 1] - lvl0) > thr:  # walk back to where the rise measurably began
        a -= 1
''')
rep('''       level, by more than half the steady tolerance (the same scale that defines a steady window).''',
    '''       level, by more than half the steady tolerance (the same scale that defines a steady window);
       the start is then walked back while cycles are still measurably (> max(3 sigma, 1 % of dP))
       off the pre level, so the timestamp marks where the rise began.''')
p.write_text(s, encoding="utf-8")
