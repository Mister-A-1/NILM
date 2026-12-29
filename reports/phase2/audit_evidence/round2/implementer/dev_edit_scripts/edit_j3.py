from pathlib import Path
p = Path("src/phase2/jumps.py"); s = p.read_text(encoding="utf-8")
def rep(old, new):
    global s
    assert old in s, old
    s = s.replace(old, new)
rep('''Indexing: results''', '''Local break test: inside a transient (an inrush plateau that wiggles by several W per cycle, a
decay that is not exactly exponential) the curvature gate cannot remove every residue. A jump must
therefore also stand out from the local scatter of first differences d(c) = P(c) - P(c-1):
    R = (P(x+g) - P(x-1)) - (g + 1) * m,   m = median of the 6 differences inside the two fits,
and R (in the direction of K) must reach both the jump's own size limit and break_k times the robust
scatter (1.4826 * MAD) of those 6 differences times sqrt(g + 1). On a clean, ramped or white-noise
background this scatter is the noise of a difference (about 1.4 sigma), far below min ΔP, so
sensitivity there is unchanged; a smooth exponential decay has R ~ 0.
The reported significance is min(S, R * sign(K)) when the break test passes, else -inf.

Indexing: results''')
rep('''def jump_statistics(y, fit: int, max_gap: int, sigma: float, gate: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:''',
    '''def jump_statistics(y, fit: int, max_gap: int, sigma: float, gate: float,
                    break_k: float = 3.0) -> tuple[np.ndarray, np.ndarray, np.ndarray]:''')
rep('''        s = s - GAP_PENALTY * (g - 1) * np.abs(k)  # prefer the shortest transition that explains the jump''',
'''        # local break test on first differences (needs one cycle before the left fit)
        d = np.diff(y)  # d[j] = y[j+1] - y[j]
        r = np.full(k.size, np.nan)
        rows_ok = np.arange(win.shape[0])
        xs = rows_ok + fit  # transition start
        valid = xs - fit - 1 >= -1  # neighbour diffs inside the fits always exist for these rows
        neigh = np.stack([d[xs - fit + j] for j in range(fit - 1)] + [d[xs + g + j] for j in range(fit - 1)], axis=1)
        m = np.median(neigh, axis=1)
        scatter = 1.4826 * np.median(np.abs(neigh - m[:, None]), axis=1)
        r = (y[xs + g] - y[xs - 1] if True else 0) - (g + 1) * m if False else None
        across = right[:, 0] - left[:, -1]  # P(x+g) - P(x-1)
        r = across - (g + 1) * m
        r_dir = r * np.sign(k)
        passes = valid & (r_dir >= break_k * scatter * np.sqrt(g + 1))
        s = np.where(passes, np.minimum(s, r_dir), -np.inf)
        s = s - GAP_PENALTY * (g - 1) * np.abs(k)  # prefer the shortest transition that explains the jump''')
p.write_text(s, encoding="utf-8")
