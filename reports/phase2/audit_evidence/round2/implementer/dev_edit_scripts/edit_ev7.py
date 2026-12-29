from pathlib import Path
p = Path("src/phase2/events.py"); s = p.read_text(encoding="utf-8")
def rep(old, new):
    global s
    assert old in s, old
    s = s.replace(old, new)
rep('''                for x2 in sorted(jumps(last + sep + 1, scan_hi)):
                    if x2 < post_start:
                        if inrush:
                            splits.append(x2)''', '''                for x2 in sorted(jumps(last + sep + 1, scan_hi)):
                    if x2 < post_start:
                        # inside an inrush settling P moves only against the event (decay); a split needs
                        # a same-direction switch that visibly moves P by >= min dP against the decay
                        x0 = x2 - int(gap[x2])
                        if inrush and np.sign(k_p[x2]) == sign and sign * (p[min(x2 + 1, n - 1)] - p[max(x0, 0)]) >= min_dp:
                            splits.append(x2)''')
rep('''A jump inside the settling of the event''', '''Inside an inrush settling P only moves against the event (the decay), so only a same-direction jump
that visibly moves P by >= min ΔP against the decay across its transition is split off; an
opposite-direction switch during the settling cannot be told apart from the decay itself (e.g. the
current drop at the end of a motor run-up) and is not split (documented limitation).
A jump inside the settling of the event''')
p.write_text(s, encoding="utf-8")
