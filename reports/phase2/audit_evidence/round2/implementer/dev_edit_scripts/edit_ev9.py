from pathlib import Path
p = Path("src/phase2/events.py"); s = p.read_text(encoding="utf-8")
def rep(old, new):
    global s
    assert old in s, old
    s = s.replace(old, new)
rep('''        dp = dq = dirms = abrupt = np.nan
        splits: list[int] = []''', '''        dp = dq = dirms = abrupt = np.nan
        splits: list[int] = []
        injected: list[int] = []''')
rep('''                    else:  # beyond this event's post-window: verify as a candidate of its own
                        new = [''', '''                    else:  # beyond this event's post-window: verify as a candidate of its own
                        injected.append(x2)
                        new = [''')
rep('''        elif have and k_known and not region and soft is None:
            status = f"{REJECTED_PREFIX}: gradual change"''', '''        # jumps reported as events of their own (split off / injected) are not evidence for this one
        own_region = [x for x in region if all(abs(x - c) > sep for c in splits + injected)]
        if have and abs(dp) >= min_dp and k_known and not own_region and soft is None:
            status = f"{REJECTED_PREFIX}: gradual change"
            splits = []''')
p.write_text(s, encoding="utf-8")
