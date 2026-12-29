from pathlib import Path
p = Path("src/phase2/events.py"); s = p.read_text(encoding="utf-8")
def rep(old, new):
    global s
    assert old in s, old
    s = s.replace(old, new)
rep('''        wd = _windows(p, first, last, limit, sigma, cfg)
        if wd["have"] and len(group) == 1:
            # Re-anchor on the actual switch: on drifting signals CUSUM can alarm a few cycles before
            # a real step, so the largest abrupt jump anywhere in the transition is located and, if it
            # is a reportable step away from the CUSUM change point, the event is re-centred on it.
            sign0 = 1.0 if _delta(p, wd) >= 0 else -1.0
            x, j = _best_jump(p, wd["pre_end"], wd["post_start"] - 1, sign0, cfg)
            if x >= 0 and abs(x - first) > cfg.jump_search_cycles and j * sign0 >= min_dp:
                first = last = x
                wd = _windows(p, first, last, limit, sigma, cfg)''', '''        wd = _windows(p, first, last, limit, sigma, cfg)
        transition_jump = np.nan  # largest abrupt jump anywhere between pre- and post-window
        if wd["have"]:
            sign0 = 1.0 if _delta(p, wd) >= 0 else -1.0
            x, transition_jump = _best_jump(p, wd["pre_end"], wd["post_start"] - 1, sign0, cfg)
            # Re-anchor on the actual switch: on drifting signals CUSUM can alarm a few cycles before a
            # real step. Only if the cycles skipped by moving the anchor contain no other abrupt jump
            # (either direction) >= min dP; otherwise it is a staircase and the anchor is kept.
            if (len(group) == 1 and x >= 0 and abs(x - first) > cfg.jump_search_cycles
                    and transition_jump * sign0 >= min_dp):
                skip_hi = x - cfg.jump_cycles - 1
                others = [abs(_best_jump(p, wd["pre_end"], skip_hi, sgn, cfg)[1]) for sgn in (1.0, -1.0)]
                if skip_hi < wd["pre_end"] or not np.nanmax(others + [0.0]) >= min_dp:
                    first = last = x
                    wd = _windows(p, first, last, limit, sigma, cfg)''')
rep('''        elif have and not np.isnan(abrupt) and abrupt * np.sign(dp) < min_dp:''',
    '''        elif have and not np.isnan(transition_jump) and transition_jump * np.sign(dp) < min_dp:''')
rep('''- the abrupt part is below the minimum reportable step (J * sign(dP) < min ΔP) while |dP| is not:''',
    '''- no single-cycle jump anywhere in the transition (end of pre-window to start of post-window)
  reaches the minimum reportable step (max J * sign(dP) < min ΔP) while |dP| does:''')
rep('''the event is re-centred on that cycle and its windows recomputed.''', '''the event is re-centred on that cycle and its windows recomputed - but only if the cycles skipped by
the move contain no other jump >= min ΔP in either direction (otherwise the change is a staircase of
switches; the anchor is kept and the event is flagged as multi-step).''')
p.write_text(s, encoding="utf-8")
