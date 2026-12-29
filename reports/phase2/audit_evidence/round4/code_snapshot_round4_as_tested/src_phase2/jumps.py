"""Trend-corrected jump statistic K for the per-cycle power series (used by events.py).

Why
---
A switching action changes P within one to a few mains cycles; background drift, ramps and inrush
decays change it smoothly. A plain "median after minus median before" jump is biased by any slope of
the background, so a step on a ramp is mixed with the ramp and slow drifts look like small steps.

Definition
----------
For a transition occupying cycles x .. x+g-1 (g = 1..max gap; g = 1 is the single partial cycle that
contains a switch), fit a straight line to the `fit` cycles before it (x-fit .. x-1) and a straight
line to the `fit` cycles after it (x+g .. x+g+fit-1), evaluate both at the middle of the transition,
and take the difference:
    K_g(x) = right_line(mid) - left_line(mid).
- On any linear background (constant, drift, ramp) K = 0 exactly: the slope is removed.
- On a step of size D (with any linear background) K = D.
- On a smooth curved background (inrush decay) the two extrapolations err by about e * c_side, where
  c_side is the local curvature (second difference) on each side and e is a fixed coefficient of the
  fit geometry. Their difference b = e_r * c_r - e_l * c_l is a curvature bias. It is subtracted from
  |K| only when it exceeds curvature_gate noise standard deviations of b (so noise in the curvature
  estimate does not reduce sensitivity on clean or white-noise signals):
    significance S = |K| - max(0, |b| - gate * sd(b)).
A jump is "significant" when S >= min ΔP.

Local break test: inside a transient (an inrush plateau that wiggles by several W per cycle, a
decay that is not exactly exponential) the curvature gate cannot remove every residue. A jump must
therefore also stand out from the local scatter of first differences d(c) = P(c) - P(c-1):
    R = (P(x+g) - P(x-1)) - (g + 1) * m,   m = median of the 6 differences inside the two fits,
and R (in the direction of K) must reach both the jump's own size limit and break_k times the robust
scatter (1.4826 * MAD) of those 6 differences times sqrt(g + 1). On a clean, ramped or white-noise
background this scatter is the noise of a difference (about 1.4 sigma), far below min ΔP, so
sensitivity there is unchanged; a smooth exponential decay has R ~ 0.
Completeness test: a switch is complete within its transition, so widening the transition by one
cycle on each side (start x-1, gap g+2, neighbours shifted outwards) leaves R unchanged (on a step
the extra differences are background), whereas on a smooth bump of P (the steepest part of an
oscillation, the end of a motor run-up) the excess keeps growing with the width. The widened R may
exceed R by at most max(COMPLETE_FRACTION * |R|, break_k * scatter * sqrt(2)) (noise allowance).
Only growth is tested: the decay that follows an inrush onset makes the widened R smaller, which is
normal for a switch. Near the series edges, where the widened transition does not fit, the test is
skipped.
The reported significance is min(S, R * sign(K)) when both tests pass, else -inf.

Indexing: results are stored at the LAST cycle of the transition, c = x + g - 1. For an abrupt step
that is the partial cycle containing the switch whichever gap is used (g = 1 at c, g = 2 starting at
c - 1, g = 3 starting at c - 2 all give K = D), so the reported location does not depend on the gap.
For each c the gap with the largest S is kept; S is reduced by GAP_PENALTY * (g - 1) * |K| so that,
when several gaps explain the same step equally, the shortest transition (the switch cycle) wins.
"""

from __future__ import annotations

import numpy as np

GAP_PENALTY = 0.02  # 2 % of |K| per extra transition cycle: tie-break only, far below min ΔP effects
COMPLETE_FRACTION = 0.25  # widening the transition may add at most 25 % to the local jump


def _line_weights(offsets: np.ndarray) -> np.ndarray:
    """Least-squares straight-line weights that evaluate the fitted line at offset 0."""
    d = offsets - offsets.mean()
    return 1.0 / offsets.size + (0.0 - offsets.mean()) * d / np.sum(d**2)


def _curv_weights(n: int) -> np.ndarray:
    """Weights giving the mean second difference of n consecutive points."""
    w = np.zeros(n)
    for j in range(n - 2):
        w[j : j + 3] += np.array([1.0, -2.0, 1.0])
    return w / (n - 2)


def jump_statistics(y, fit: int, max_gap: int, sigma: float, gate: float,
                    break_k: float = 3.0) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return (K, S, gap) arrays (NaN / 0 where not computable) indexed by transition end cycle."""
    y = np.asarray(y, dtype=float)
    n = y.size
    k_best = np.full(n, np.nan)
    s_best = np.full(n, -np.inf)
    g_best = np.zeros(n, dtype=int)
    wc = _curv_weights(fit)
    for g in range(1, max_gap + 1):
        mid = (g - 1) / 2.0
        off_l = np.arange(-fit, 0) - mid
        off_r = np.arange(g, g + fit) - mid
        wl, wr = _line_weights(off_l), _line_weights(off_r)
        e_l, e_r = float(np.sum(wl * off_l**2) / 2), float(np.sum(wr * off_r**2) / 2)
        span = fit + g + fit
        if n < span:
            continue
        win = np.lib.stride_tricks.sliding_window_view(y, span)  # row r starts at cycle r = x - fit
        left, right = win[:, :fit], win[:, fit + g :]
        k = right @ wr - left @ wl
        bias = e_r * (right @ wc) - e_l * (left @ wc)
        sd_b = sigma * np.sqrt(e_r**2 + e_l**2) * np.sqrt(np.sum(wc**2))
        s = np.abs(k) - np.maximum(0.0, np.abs(bias) - gate * sd_b)
        # local break test on first differences d[j] = y[j+1] - y[j]
        d = np.diff(y)
        xs = np.arange(win.shape[0]) + fit  # transition start x
        neigh = np.stack([d[xs - fit + j] for j in range(fit - 1)]  # differences inside the left fit
                         + [d[xs + g + j] for j in range(fit - 1)], axis=1)  # ... and inside the right fit
        m = np.median(neigh, axis=1)
        scatter = 1.4826 * np.median(np.abs(neigh - m[:, None]), axis=1)
        r_dir = (right[:, 0] - left[:, -1] - (g + 1) * m) * np.sign(k)  # P(x+g) - P(x-1) minus local slope
        passes = r_dir >= break_k * scatter * np.sqrt(g + 1)
        # completeness: the same local jump over a transition widened by one cycle on each side (x-1, g+2)
        ok = (xs - 1 - fit >= 0) & (xs + g + fit <= n - 1)
        xo = xs[ok]
        neigh2 = np.stack([d[xo - 1 - fit + j] for j in range(fit - 1)] + [d[xo + g + 1 + j] for j in range(fit - 1)], axis=1)
        r2 = np.full(r_dir.shape, -np.inf)
        r2[ok] = (y[xo + g + 1] - y[xo - 2] - (g + 3) * np.median(neigh2, axis=1)) * np.sign(k[ok])
        passes &= r2 - r_dir <= np.maximum(COMPLETE_FRACTION * np.abs(r_dir), break_k * scatter * np.sqrt(2))
        s = np.minimum(s, r_dir)
        s = np.where(passes, s, np.minimum(s, 0.0))  # failing the break test: never significant
        s = s - GAP_PENALTY * (g - 1) * np.abs(k)  # prefer the shortest transition that explains the jump
        x = np.arange(win.shape[0]) + fit + g - 1  # last cycle of the transition
        better = s > s_best[x]
        k_best[x[better]], s_best[x[better]], g_best[x[better]] = k[better], s[better], g
    s_best[~np.isfinite(s_best)] = np.nan
    return k_best, s_best, g_best


def jump_at(y, c: int, g: int, fit: int) -> float:
    """K_g of another series (e.g. Q or Irms) for the transition ending at cycle c; NaN if not computable."""
    y = np.asarray(y, dtype=float)
    x = c - g + 1
    if x - fit < 0 or x + g + fit > y.size:
        return np.nan
    mid = (g - 1) / 2.0
    off_l, off_r = np.arange(-fit, 0) - mid, np.arange(g, g + fit) - mid
    return float(y[x + g : x + g + fit] @ _line_weights(off_r) - y[x - fit : x] @ _line_weights(off_l))


def local_jump_at(y, c: int, g: int, fit: int) -> float:
    """Local jump R of the break test for the transition ending at cycle c (gap g); NaN if not computable.

    R = (y[x+g] - y[x-1]) - (g + 1) * m, x = c - g + 1, m = median of the fit - 1 first differences
    inside each fit window. It uses only the cycles next to the transition plus a robust local slope,
    so another change inside a fit window (which biases the straight-line fits of K) does not affect it.
    """
    y = np.asarray(y, dtype=float)
    x = c - g + 1
    if x - fit < 0 or x + g + fit > y.size:
        return np.nan
    d = np.diff(y)
    neigh = np.r_[d[x - fit : x - 1], d[x + g : x + g + fit - 1]]
    return float(y[x + g] - y[x - 1] - (g + 1) * np.median(neigh))


def phantom_jumps(y, k: np.ndarray, s: np.ndarray, g: np.ndarray, min_dp: float, fit: int) -> np.ndarray:
    """Boolean mask of fit-window artefacts ("phantoms") among the significant jumps.

    Between two switches a few cycles apart, a transition placed on the flat level between them has
    both straight-line fits running through a switch: the fits are steep, so K (and the local slope of
    R) can be large although P does not change across that transition at all; with two equal switches
    in the same direction this gives a large jump of the opposite sign. A significant jump at c (gap gc,
    transition x .. c, x = c - gc + 1) is a phantom when
    - another significant jump's transition lies inside one of its fit windows (not overlapping its own
      transition, and not a same-sign side lobe within fit cycles), and
    - P itself hardly changes across its transition: (P(c + 1) - P(x - 1)) * sign(K) < |K| / 2.
    A genuine switch changes P across its own (partial) cycle by most of its size; the test is applied
    only to contaminated fits, so steps on ramps and inside decays (clean fits) are not affected.
    """
    y = np.asarray(y, dtype=float)
    n = y.size
    sig = np.flatnonzero(np.isfinite(s) & (s >= min_dp))
    bad = np.zeros(n, dtype=bool)
    for c in sig:
        gc = int(g[c])
        x = c - gc + 1
        if x - 1 < 0 or c + 1 >= n or (y[c + 1] - y[x - 1]) * np.sign(k[c]) >= abs(k[c]) / 2:
            continue
        fits = set(range(x - fit, x)) | set(range(c + 1, c + 1 + fit))
        near = sig[np.searchsorted(sig, x - fit) : np.searchsorted(sig, c + 1 + fit + int(g.max()))]
        for o in near:
            xo = o - int(g[o]) + 1
            if o == c or (xo <= c and o >= x):  # same transition
                continue
            if abs(o - c) <= fit and np.sign(k[o]) == np.sign(k[c]):  # side lobe of the same change
                continue
            if any(j in fits for j in range(xo, o + 1)):
                bad[c] = True
                break
    return bad


def significant_jumps(k: np.ndarray, s: np.ndarray, lo: int, hi: int, min_dp: float, separation: int,
                      exclude: np.ndarray | None = None) -> list[int]:
    """Cycles in [lo, hi] whose significance is >= min_dp and is a local maximum.

    Non-maximum suppression within +-separation cycles removes the side lobes that every step
    produces in neighbouring K values. Cycles flagged in `exclude` (phantom_jumps) take no part.
    Returned in decreasing order of significance.
    """
    lo, hi = max(lo, 0), min(hi, k.size - 1)
    if hi < lo:
        return []
    idx = [x for x in range(lo, hi + 1) if np.isfinite(s[x]) and s[x] >= min_dp and (exclude is None or not exclude[x])]
    idx.sort(key=lambda x: -s[x])
    kept: list[int] = []
    for x in idx:
        if all(abs(x - y) > separation for y in kept):
            kept.append(x)
    return kept
