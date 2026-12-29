from pathlib import Path
p = Path("src/phase2/events.py"); s = p.read_text(encoding="utf-8")
def rep(old, new):
    global s
    assert old in s, old
    s = s.replace(old, new)
rep('''                # switches during the settling wait / delayed post-window. Inside the transition only an
                # inrush-like (overshooting) settling is scanned: a monotonic soft rise has corners that
                # the straight-line fits cannot follow, and a non-overshooting delayed transition is
                # already flagged "unsettled transition (possible multiple steps)".
                scan_hi = min(max(post_start, resume) - 1, next_first - s - 1, n - 1)
                inrush = post_start > last + g and _overshoots(p[last + g : post_start], p[post], dp, sigma, cfg)
                for x2 in sorted(jumps(last + sep + 1, scan_hi)):
                    if x2 < post_start:
                        # inside an inrush settling P moves only against the event (decay); a split needs
                        # a same-direction switch that visibly moves P by >= min dP against the decay
                        x0 = x2 - int(gap[x2])''', '''                # switches during the settling wait / delayed post-window (see module docstring)
                scan_hi = min(max(post_start, resume) - 1, next_first - s - 1, n - 1)
                for x2 in sorted(jumps(last + sep + 1, scan_hi)):
                    if x2 < post_start:
                        # inside the transition: only a same-direction switch that visibly moves P by
                        # >= min dP across its own transition (against any inrush decay) is split off
                        x0 = x2 - int(gap[x2])''')
rep('''cycle), the region is scanned for further significant jumps. Inside the transition this is done only
when the settling overshoots like an inrush (a monotonic soft rise has corners that the straight-line
fits cannot follow; a delayed transition without overshoot is already flagged "unsettled transition").
Inside an inrush settling P only moves against the event (the decay), so only a same-direction jump
that visibly moves P by >= min ΔP against the decay across its transition is split off; an
opposite-direction switch during the settling cannot be told apart from the decay itself (e.g. the
current drop at the end of a motor run-up) and is not split (documented limitation).
A jump inside the settling of the event''', '''cycle), the region is scanned for further significant jumps (which already passed the local break test
of jumps.py, so the corners of a soft rise and wiggles of an inrush plateau do not qualify). During an
inrush settling P only moves against the event (the decay), so only a same-direction jump that
visibly moves P by >= min ΔP across its own transition is split off; the same rule is used for a
delayed transition without overshoot (a staircase of switches). An opposite-direction switch during
an inrush settling cannot be told apart from the decay itself (e.g. the current drop at the end of a
motor run-up) and is not split (documented limitation). A jump inside the settling of the event''')
rep('''came later), it becomes "Rejected: below minimum ΔP (after split)". A jump found after the main post-window becomes a new
candidate verified normally.''', '''came later), it becomes "Rejected: below minimum ΔP (after split)". A jump found after the main
post-window becomes a new candidate verified normally (cusum_change_cycle = -1).''')
p.write_text(s, encoding="utf-8")
