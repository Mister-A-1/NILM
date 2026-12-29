from pathlib import Path
p = Path("src/phase2/cusum.py"); s = p.read_text(encoding="utf-8")
old = '''A change too small to reach h within those s0 cycles is not detected; that limit is stated in the
summary row rather than hidden.'''
assert old in s
s = s.replace(old, '''A change too small to reach h within those s0 cycles is not detected; that limit is stated in the
summary row rather than hidden.

First-cycle limit: features exist only for complete cycles (between two measured rising zero
crossings). A switch before the end of the first complete cycle (cycle 0) therefore has no pre-event
level at all and cannot be detected; the recording simply starts at the new level. A switch inside
cycle 1 has cycle 0 (a single cycle, which may itself be partial for the load) as its only pre-level,
so its dP is unreliable (e.g. 170.5 W measured for a 300 W step at 0.02 s); it is reported as
"Uncertain: near boundary". At most one backward change is reported, so a second switch inside the
initial blind interval (e.g. switches in cycles 2 and 7) is merged into the reported one.''')
p.write_text(s, encoding="utf-8")
