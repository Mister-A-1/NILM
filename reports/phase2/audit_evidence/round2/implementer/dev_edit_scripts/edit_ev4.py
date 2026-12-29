from pathlib import Path
p = Path("src/phase2/events.py"); s = p.read_text(encoding="utf-8")
def rep(old, new):
    global s
    assert old in s, old
    s = s.replace(old, new)
rep('''def _soft_transition(p, first, alarm, lo_bound, hi_bound, sigma, min_dp, cfg) -> tuple[int, int] | None:
    """(a, b): steady pre-window [a-W, a), rise a..b-1 of <= max_rise_cycles, steady post [b, b+W)."""
    w, r, s = cfg.window_cycles, cfg.max_rise_cycles, cfg.jump_search_cycles
    a = None
    for a_ in range(min(first + s, alarm), max(first - r, lo_bound + w, w) - 1, -1):
        if _steady(p[a_ - w : a_], sigma, cfg):
            a = a_
            break
    if a is None:
        return None
    for b in range(max(a + 1, first), min(a + r, hi_bound - w) + 1):
        if _steady(p[b : b + w], sigma, cfg):
            pre, post = p[a - w : a], p[b : b + w]
            dp = float(np.median(post) - np.median(pre))
            drift = max(abs(_slope(pre)), abs(_slope(post))) * (b - a + w)
            if abs(dp) >= min_dp and drift <= cfg.max_soft_slope_fraction * abs(dp):
                return a, b
            return None
    return None''', '''def _soft_transition(p, first, alarm, hi_bound, sigma, min_dp, cfg) -> tuple[int, int] | None:
    """(a, b) for a soft transition: rise in cycles a .. b-1 (<= max_rise_cycles), with steady flank
    windows [a-W, a) and [b, b+W) whose slopes explain <= max_soft_slope_fraction of the change.

    1. Levels: the latest steady window ending at or before the CUSUM change point (CUSUM's change
       point lies at most a few cycles into a rise, where the deviation first exceeded k) and the
       first steady window starting at or after the alarm, within max_rise_cycles.
    2. Rise bounds: the first cycle more than 10 % of dP away from the pre level and the last cycle
       more than 10 % of dP away from the post level (between the two windows).
    3. Flank windows are re-taken just outside the rise and must be steady with small slope.
    """
    w, r, n = cfg.window_cycles, cfg.max_rise_cycles, p.size
    a0 = next((a for a in range(first, max(first - r, w) - 1, -1) if _steady(p[a - w : a], sigma, cfg)), None)
    if a0 is None:
        return None
    b0 = next((b for b in range(max(alarm, a0 + 1), min(a0 + r + w, hi_bound - w) + 1)
               if _steady(p[b : b + w], sigma, cfg)), None)
    if b0 is None:
        return None
    lvl0, lvl1 = float(np.median(p[a0 - w : a0])), float(np.median(p[b0 : b0 + w]))
    dp = lvl1 - lvl0
    if abs(dp) < min_dp:
        return None
    seg = np.arange(a0 - w, b0 + w)
    away0 = seg[np.abs(p[seg] - lvl0) > 0.1 * abs(dp)]
    away1 = seg[np.abs(p[seg] - lvl1) > 0.1 * abs(dp)]
    if away0.size == 0 or away1.size == 0:
        return None
    a, b = int(away0[0]), int(away1[-1]) + 1
    if not (w <= a < b <= min(hi_bound, n) - w) or b - a > r:
        return None
    pre, post = p[a - w : a], p[b : b + w]
    if not (_steady(pre, sigma, cfg) and _steady(post, sigma, cfg)):
        return None
    dp = float(np.median(post) - np.median(pre))
    drift = max(abs(_slope(pre)), abs(_slope(post))) * (b - a + w)
    if abs(dp) < min_dp or drift > cfg.max_soft_slope_fraction * abs(dp):
        return None
    return a, b''')
rep('''            soft = _soft_transition(p, first, alarm_hi, -1, limit, sigma, min_dp, cfg)''',
    '''            soft = _soft_transition(p, first, alarm_hi, limit, sigma, min_dp, cfg)''')
rep('''                # switches during the settling wait / delayed post-window
                scan_hi = min(max(post_start, resume) - 1, next_first - s - 1, n - 1)
                for x2 in sorted(jumps(last + sep + 1, scan_hi)):
                    if x2 < post_start:
                        splits.append(x2)''', '''                # switches during the settling wait / delayed post-window. Inside the transition only an
                # inrush-like (overshooting) settling is scanned: a monotonic soft rise has corners that
                # the straight-line fits cannot follow, and a non-overshooting delayed transition is
                # already flagged "unsettled transition (possible multiple steps)".
                scan_hi = min(max(post_start, resume) - 1, next_first - s - 1, n - 1)
                inrush = post_start > last + g and _overshoots(p[last + g : post_start], p[post], dp, sigma, cfg)
                for x2 in sorted(jumps(last + sep + 1, scan_hi)):
                    if x2 < post_start:
                        if inrush:
                            splits.append(x2)''')
rep('''Between the anchor (plus the jump kernel's extent) and the post-window start (and the CUSUM resume
cycle), the region is scanned for further significant jumps. A jump inside the settling of the event''',
'''Between the anchor (plus the jump kernel's extent) and the post-window start (and the CUSUM resume
cycle), the region is scanned for further significant jumps. Inside the transition this is done only
when the settling overshoots like an inrush (a monotonic soft rise has corners that the straight-line
fits cannot follow; a delayed transition without overshoot is already flagged "unsettled transition").
A jump inside the settling of the event''')
rep('''  then accepted only as a soft transition: a steady pre-window, a rise lasting at most''',
    '''  then accepted only as a soft transition (see _soft_transition): a steady pre-window, a rise lasting at most''')
p.write_text(s, encoding="utf-8")
