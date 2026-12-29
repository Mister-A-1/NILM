from pathlib import Path
p = Path("src/phase2/events.py"); s = p.read_text(encoding="utf-8")
def rep(old, new):
    global s
    assert old in s, old
    s = s.replace(old, new)
rep('''    seg = np.arange(a0 - w, b0 + w)
    away0 = seg[np.abs(p[seg] - lvl0) > 0.1 * abs(dp)]
    away1 = seg[np.abs(p[seg] - lvl1) > 0.1 * abs(dp)]''', '''    seg = np.arange(a0 - w, b0 + w)
    tol0 = 0.5 * steady_tolerance(lvl0, sigma, cfg.steady_tol_floor_w, cfg.steady_tol_sigma, cfg.steady_tol_rel)
    tol1 = 0.5 * steady_tolerance(lvl1, sigma, cfg.steady_tol_floor_w, cfg.steady_tol_sigma, cfg.steady_tol_rel)
    away0 = seg[np.abs(p[seg] - lvl0) > tol0]
    away1 = seg[np.abs(p[seg] - lvl1) > tol1]''')
rep('''    2. Rise bounds: the first cycle more than 10 % of dP away from the pre level and the last cycle
       more than 10 % of dP away from the post level (between the two windows).''', '''    2. Rise bounds: the first cycle that leaves the pre level, and the last cycle not yet at the post
       level, by more than half the steady tolerance (the same scale that defines a steady window).''')
p.write_text(s, encoding="utf-8")
