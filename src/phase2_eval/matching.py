"""One-to-one, same-direction matching of detected events to ground-truth markers.

A detection and a marker can match only if they have the same direction (ON/OFF) and
|t_det - t_gt| <= tol_s. Among all such pairs, the closest pair is matched first, then the next
closest among the remaining ones, and so on (global greedy by |dt|; ties broken by marker index,
then detection index, so the result is deterministic). Each marker and each detection is used at
most once. For events on a time line that are sparse compared with the tolerance this equals the
optimal assignment; scipy (Hungarian) is not a project dependency.
"""

from __future__ import annotations

import numpy as np


def match_events(gt_t, gt_dir, det_t, det_dir, tol_s: float):
    """Return (pairs [(gt index, det index, dt = t_det - t_gt)], unmatched gt indices, unmatched det indices)."""
    gt_t, det_t = np.asarray(gt_t, dtype=float), np.asarray(det_t, dtype=float)
    cand = []
    for g in range(gt_t.size):
        for d in range(det_t.size):
            dt = det_t[d] - gt_t[g]
            if gt_dir[g] == det_dir[d] and abs(dt) <= tol_s:
                cand.append((abs(dt), g, d, dt))
    cand.sort()
    used_g, used_d, pairs = set(), set(), []
    for _, g, d, dt in cand:
        if g not in used_g and d not in used_d:
            used_g.add(g)
            used_d.add(d)
            pairs.append((g, d, float(dt)))
    pairs.sort()
    return pairs, [g for g in range(gt_t.size) if g not in used_g], [d for d in range(det_t.size) if d not in used_d]


def prf(tp: int, fp: int, fn: int) -> tuple[float, float, float]:
    """Precision, recall, F1 (NaN where undefined)."""
    p = tp / (tp + fp) if tp + fp else float("nan")
    r = tp / (tp + fn) if tp + fn else float("nan")
    f = 2 * p * r / (p + r) if tp and np.isfinite(p) and np.isfinite(r) and p + r else (0.0 if tp + fp and tp + fn else float("nan"))
    return p, r, f
