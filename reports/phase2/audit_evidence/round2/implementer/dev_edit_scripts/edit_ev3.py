from pathlib import Path
p = Path("src/phase2/events.py"); s = p.read_text(encoding="utf-8")
def rep(old, new):
    global s
    assert old in s, old
    s = s.replace(old, new)
rep('''        region = jumps(lo, hi)
        reasons: list[str] = []
''', '''        region = jumps(lo, hi)
        reasons: list[str] = []

        if len(group) > 1:
            # Closely spaced candidates that each have their own, well separated sudden jump are separate
            # switches: report each with its trend-corrected jump as signature instead of one net step.
            xs = [jumps(c["cp"] - s, max(c["alarm"], c["cp"]) + s) for c in group]
            xs = [x[0] if x else None for x in xs]
            if all(x is not None for x in xs) and all(b - a > sep for a, b in zip(xs, xs[1:])):
                for c, x in zip(group, xs):
                    rows.append(_jump_row(x, c["cusum"], CLOSE_STATUS))
                i += 1
                continue
''')
rep('''    def _staircase(x, lo):''', '''    def _jump_row(x, cusum_cycle, status):
        """Event row whose signature is the trend-corrected jump at cycle x (P, Q and Irms)."""
        gx = int(gap[x])
        q_ok = q_reliable and regular[max(x - gx + 1 - cfg.fit_cycles, 0) : x + 1 + cfg.fit_cycles].all()
        kq = jump_at(q, x, gx, cfg.fit_cycles) if q_ok else np.nan
        return _row(change_cycle=x, cusum_change_cycle=cusum_cycle, last_change_cycle=x, time_s=t_of(x),
                    event="ON" if k_p[x] > 0 else "OFF", dp_w=float(k_p[x]), dq_var=kq,
                    dirms_a=jump_at(irms, x, gx, cfg.fit_cycles), abrupt_dp_w=float(k_p[x]),
                    pre_start=x - gx + 1 - cfg.fit_cycles, pre_end=x - gx + 1, post_start=x + 1,
                    post_end=x + 1 + cfg.fit_cycles, status=status)

    def _staircase(x, lo):''')
rep('''        for x2 in splits:  # split-off switches: signature from the jump itself
            gx = int(gap[x2])
            kq = jump_at(q, x2, gx, cfg.fit_cycles) if q_reliable else np.nan
            ki = jump_at(irms, x2, gx, cfg.fit_cycles)
            rows.append(_row(change_cycle=x2, cusum_change_cycle=-1, last_change_cycle=x2, time_s=t_of(x2),
                             event="ON" if k_p[x2] > 0 else "OFF", dp_w=float(k_p[x2]), dq_var=kq, dirms_a=ki,
                             abrupt_dp_w=float(k_p[x2]), pre_start=x2 - gx + 1 - cfg.fit_cycles,
                             pre_end=x2 - gx + 1, post_start=x2 + 1, post_end=x2 + 1 + cfg.fit_cycles,
                             status=SPLIT_STATUS))
            dp -= float(k_p[x2])
            dq = dq - kq if np.isfinite(dq) and np.isfinite(kq) else np.nan
            dirms = dirms - ki if np.isfinite(ki) else dirms
            n_split += 1''', '''        for x2 in splits:  # split-off switches: signature from the jump itself
            row = _jump_row(x2, -1, SPLIT_STATUS)
            rows.append(row)
            dp -= row["dp_w"]
            dq = dq - row["dq_var"] if np.isfinite(dq) and np.isfinite(row["dq_var"]) else np.nan
            dirms = dirms - row["dirms_a"] if np.isfinite(row["dirms_a"]) else dirms
            n_split += 1''')
rep('''ABSORBED_STATUS = "Rejected: gradual change (within transition of adjacent candidate)"''',
    '''ABSORBED_STATUS = "Rejected: gradual change (within transition of adjacent candidate)"
CLOSE_STATUS = "Uncertain: closely spaced switches (ΔP from jump)"''')
rep('''If two or more candidates with their own jumps remain, they are merged: "Uncertain: N overlapping
candidates merged".''', '''If two or more candidates with their own jumps remain and their jumps are more than fit_cycles +
max_jump_gap cycles apart, they are separate switches: each is reported with its trend-corrected jump
as signature, status "Uncertain: closely spaced switches (ΔP from jump)" (their windows overlap, so
the windowed dP would mix them). Otherwise they are merged: "Uncertain: N overlapping candidates
merged".''')
rep('''  settling (split)", "Uncertain: switch inside transition of previous candidate",''', '''  settling (split)", "Uncertain: switch inside transition of previous candidate",
  "Uncertain: closely spaced switches (ΔP from jump)",''')
p.write_text(s, encoding="utf-8")
