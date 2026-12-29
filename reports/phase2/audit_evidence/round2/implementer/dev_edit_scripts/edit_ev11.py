from pathlib import Path
p = Path("src/phase2/events.py"); s = p.read_text(encoding="utf-8")
def rep(old, new):
    global s
    assert old in s, old
    s = s.replace(old, new)
rep('''        if splits and abs(dp) < min_dp:  # nothing reportable remains once the split-off switches are removed
            status = f"{REJECTED_PREFIX}: below minimum ΔP (after split)"''', '''        if splits and (abs(dp) < min_dp or not jumps(first - s, first + s)):
            # once the split-off switches are removed, nothing reportable is left at this anchor
            status = f"{REJECTED_PREFIX}: no switch left after split"''')
rep('''less than min ΔP remains for the main event (e.g. CUSUM alarmed on load wobble and the real switch
came later), it becomes "Rejected: below minimum ΔP (after split)".''', '''less than min ΔP remains for the main event, or its anchor has no significant jump of its own (e.g.
CUSUM alarmed on load wobble and the real switch came later), it becomes "Rejected: no switch left
after split".''')
rep('''- "Rejected: below minimum ΔP", "Rejected: gradual change", "Rejected: gradual change (within
  transition of adjacent candidate)": counted''', '''- "Rejected: below minimum ΔP", "Rejected: gradual change", "Rejected: gradual change (within
  transition of adjacent candidate)", "Rejected: no switch left after split": counted''')
p.write_text(s, encoding="utf-8")
