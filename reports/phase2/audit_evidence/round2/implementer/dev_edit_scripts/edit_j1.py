from pathlib import Path
p = Path("src/phase2/jumps.py"); s = p.read_text(encoding="utf-8")
def rep(old, new):
    global s
    assert old in s, old
    s = s.replace(old, new)
rep('''A jump is "significant" when S >= min ΔP. For each x the gap with the largest S is kept.''',
'''A jump is "significant" when S >= min ΔP.

Indexing: results are stored at the LAST cycle of the transition, c = x + g - 1. For an abrupt step
that is the partial cycle containing the switch whichever gap is used (g = 1 at c, g = 2 starting at
c - 1, g = 3 starting at c - 2 all give K = D), so the reported location does not depend on the gap.
For each c the gap with the largest S is kept (ties: the smallest gap).''')
rep('''    """Return (K, S, gap) arrays (NaN / 0 where not computable) for every cycle index x."""''',
    '''    """Return (K, S, gap) arrays (NaN / 0 where not computable) indexed by transition end cycle."""''')
rep('''        x = np.arange(win.shape[0]) + fit
        better = s > s_best[x]''', '''        x = np.arange(win.shape[0]) + fit + g - 1  # last cycle of the transition
        better = s > s_best[x]''')
rep('''def jump_at(y, x: int, g: int, fit: int) -> float:
    """K_g(x) of another series (e.g. Q or Irms) at a jump located on P; NaN if not computable."""
    y = np.asarray(y, dtype=float)''', '''def jump_at(y, c: int, g: int, fit: int) -> float:
    """K_g of another series (e.g. Q or Irms) for the transition ending at cycle c; NaN if not computable."""
    y = np.asarray(y, dtype=float)
    x = c - g + 1''')
p.write_text(s, encoding="utf-8")
