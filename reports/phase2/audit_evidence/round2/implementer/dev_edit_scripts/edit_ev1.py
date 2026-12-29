from pathlib import Path
p = Path("src/phase2/events.py"); s = p.read_text(encoding="utf-8")
def rep(old, new):
    global s
    assert old in s, old
    s = s.replace(old, new)
rep('''        if len(group) == 1 and region and abs(region[0] - first) > s and not any(y < region[0] for y in region[1:]):
            first = last = region[0]  # re-anchor on the actual switch''', '''        if len(group) == 1 and region and abs(region[0] - first) > s and not _staircase(region[0], lo):
            first = last = region[0]  # re-anchor on the actual switch''')
rep('''    def jumps(lo, hi):
        return significant_jumps(k_p, s_p, lo, hi, min_dp, sep)
''', '''    def jumps(lo, hi):
        return significant_jumps(k_p, s_p, lo, hi, min_dp, sep)

    def _staircase(x, lo):
        """Another switch precedes x in the region: a same-direction significant jump at <= x-2 (K's
        only same-sign side lobe is at x+-1) or an opposite one beyond the kernel's reach."""
        for y in range(max(lo, 0), x - 1):
            if np.isfinite(s_p[y]) and s_p[y] >= min_dp:
                if np.sign(k_p[y]) == np.sign(k_p[x]) or y <= x - sep:
                    return True
        return False
''')
rep('''        sign = np.sign(dp) if have and np.isfinite(dp) and dp != 0 else group[0]["dir"]''', '''        if splits and abs(dp) < min_dp:  # nothing reportable remains once the split-off switches are removed
            status = f"{REJECTED_PREFIX}: below minimum ΔP (after split)"
        sign = np.sign(dp) if have and np.isfinite(dp) and dp != 0 else group[0]["dir"]''')
rep('''SPLIT_STATUS = "Uncertain: switch during settling of previous event"''', '''SPLIT_STATUS = "Uncertain: switch inside transition of previous candidate"''')
rep('''is reported as a separate row with dP/dQ/dIrms = K of P/Q/Irms at that cycle and status
"Uncertain: switch during settling of previous event"; the main event's signature is reduced by the
split-off jump and its status says so.''', '''is reported as a separate row with dP/dQ/dIrms = K of P/Q/Irms at that cycle and status
"Uncertain: switch inside transition of previous candidate"; the main event's signature is reduced by
the split-off jump and its status says so ("contains another switch during settling (split)"). If
less than min ΔP remains for the main event (e.g. CUSUM alarmed on load wobble and the real switch
came later), it becomes "Rejected: below minimum ΔP (after split)".''')
rep('''significant jump precedes it in the region (a staircase of switches), the event is re-anchored on it.''',
    '''significant jump precedes it in the region (a staircase of switches: a same-direction jump at least 2
cycles earlier, or an opposite one beyond the jump kernel), the event is re-anchored on it.''')
rep('''  settling (split)", "Uncertain: switch during settling of previous event",''', '''  settling (split)", "Uncertain: switch inside transition of previous candidate",''')
p.write_text(s, encoding="utf-8")
