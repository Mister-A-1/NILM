"""Stages 5-6 and 8: steady-state verification, differential signatures, ON/OFF events.

Event evidence
--------------
CUSUM candidates only mark WHERE to look. The evidence for a switch is a significant sudden jump of the
per-cycle active power P: the trend-corrected jump statistic K of jumps.py (straight-line fits to
fit_cycles cycles on each side of a 1..max_jump_gap-cycle transition; linear drift or ramps give K = 0,
a step gives K = its size; curvature of inrush decays is gated; a local break test rejects smooth
shapes). A jump is significant when its significance S >= min ΔP = max(min_delta_p_w,
min_delta_sigma * sigma). Rules:
- Every significant jump found in a candidate's transition region produces an event row. Rejecting a
  candidate can never delete a jump; "Rejected" is used only when the region holds no significant jump.
- Direction (ON/OFF) of a jump row is always sign(K). ΔP is K unless the windowed steady-state change
  is measurable (see "ΔP of the first jump"), so a ramp that works against a step can never flip or
  shrink it.
- Jumps closer than fit_cycles + 1 cycles share a fit window and cannot both be measured: non-maximum
  suppression keeps the larger one (documented merge, see limitations). Further apart, each jump is
  its own row with its own K.

Windows
-------
- Pre-window: the window_cycles cycles ending guard_cycles before the event's anchor cycle.
- Post-window: the first steady window_cycles-cycle window starting guard_cycles or more after the
  last jump of the event, searched up to max_settle_cycles later (skips inrush/settling transients) and
  never reaching closer than guard_cycles to the next event. If no steady window exists, the
  least-spread window in that range is used and the event is marked unsteady. Near the recording
  edges partial windows are used.
- Steady: max-min of P within the window <= tol = max(floor_w, tol_sigma * sigma, tol_rel * |median P|)
  and the medians of the window halves differ by <= tol / 4 (no residual trend); see cusum.steady_windows.

Transition region of a candidate group
--------------------------------------
From change_cycle - jump_search_cycles to the later of (alarm_cycle + jump_search_cycles) and the cycle
where CUSUM resumed monitoring after this alarm (resume_cycle), never reaching the next candidate. That
covers the alarm and every cycle CUSUM skipped while waiting for a steady reference. The search for
jumps is then continued through the settling of the event: a jump that starts before the post-window
of the jumps found so far belongs to the same event (switch during settling). A jump inside the
CUSUM pause that comes after a steady post-window is verified as a candidate of its own
(cusum_change_cycle = -1).

Anchor and timestamp
--------------------
The first jump of the group is the onset. Its timestamp is the CUSUM change point if that lies within
+- jump_search_cycles of the jump (CUSUM marks the first deviating cycle), else the jump cycle (on
drifting backgrounds CUSUM's change point can lie well before the real step). If a CUSUM change point
has a significant jump of its own that non-maximum suppression merged into a larger jump less than
fit_cycles + 1 cycles later (two inseparable switches), the onset starts at that earlier jump.
Timestamp = start_sample of the anchor cycle / sampling rate.

ΔP of the first jump (sign convention: post - pre, so ON events have dP > 0)
----------------------------------------------------------------------------
D_s = median(post) - median(pre) - (sum of K of the later jumps of the same event) is the settled
steady-state change attributable to the onset. It is used as ΔP only when it can be trusted: the
pre-window is steady, the pre-window's slope times the distance between the window centres (the bias
a background ramp puts into a windowed difference) is within max(steady_tol_floor_w, steady_tol_sigma *
sigma, max_ramp_bias_fraction * |D_s|) (noise level or 1 % of the change), D_s has the sign of K, |D_s| >= min ΔP, and either the post-window is steady or |K| > |D_s| (a transient
decaying towards the settled level, e.g. inrush). Otherwise ΔP = K ("ΔP from jump"). Where another
change lies inside K's fit windows (K and the local jump R of jumps.local_jump_at disagree), R is
used instead of K. After an inrush K is the jump to the inrush peak, not the
appliance's steady change, which is why the settled change is preferred when it is measurable.
dQ and dIrms follow the same choice (windowed values minus the later jumps' K of Q / Irms, or K of
Q / Irms at the jump). dIrms is the change of total RMS current; it equals the appliance's own Irms
only when its current is in phase with the existing load. dQ is reported only when the recording's
cycle windowing check passed and every cycle used is regular.

Verified means exactly one clean switch
---------------------------------------
"Verified" requires all of: a single significant jump in the group (no other jump during settling, a
single CUSUM candidate) with at most one transition cycle at an intermediate level (two or more mean
"possible multiple switches within the transition"); steady pre- and post-windows that fit inside the
recording; the post-window
found immediately after the jump (no delayed settling, so no inrush); and agreement between K and the
windowed change: |K - D_s| <= max(steady_tol_floor_w, steady_tol_sigma * sigma,
max_jump_mismatch_fraction * |D_s|) (the 10 % allows for the few-percent load fluctuation of real
loads in the first cycles, which a 4-cycle line fit sees and a 10-cycle median does not).
Anything else is "Uncertain" with the reasons listed below.

Soft transitions (no significant jump anywhere in the region)
-------------------------------------------------------------
A change without a sudden jump is listed only as "Uncertain: soft transition over N cycles", and only
if all hold (see _soft_transition): a rise of at most max_rise_cycles (0.5 s; soft starters, electronic
ballasts and power supplies settle within about 0.2-0.5 s, while thermal drift lasts seconds) between
two levels; both levels stable for stable_cycles (1 s at 60 Hz) on each side; the rise ramp-like (it
crosses half of the change between 25 % and 75 % of its duration, with 10-50 % and 50-90 % times
within a factor max_soft_asymmetry); flank slopes explaining at most
max_soft_slope_fraction of the change. The steadiness tolerance here is derived from the measured
noise only (max(steady_tol_floor_w, steady_tol_sigma * sigma)), not from the base load, so a soft start
is judged the same way on any base load. Otherwise: "Rejected: gradual change" (or "below minimum ΔP").
- Stability on both sides rejects smooth oscillations (the level does not stay), gradual background
  ramps and drifts (the level keeps moving), and ends of oscillations returning to baseline (the old
  level was not stable).
- An exponential approach D * (1 - exp(-t / tau)) has its fastest change at its start. From P alone it
  cannot be separated from a switch into a load with a lag (lamp warm-up, filter or controller
  response), nor from a soft start with an exponential profile. Conservative behaviour:
  - fast approaches (tau up to about 0.17 s at >= 50 W) start with a slope break that carries 10-25 %
    of the change in the first cycle; that passes the jump tests, so by the jump rule they are listed,
    never Verified, as "Uncertain: gradual or multi-step change" (the sudden part explains only part of
    the settled change);
  - approaches without a significant jump are not listed: they fail the ramp-like and symmetry tests
    (half of the change is reached early; the 50-90 % time is about 2.7 times the 10-50 % time).
- A soft transition within 1 s of another candidate or of the recording edge is not listed.

Merging and absorption
----------------------
Candidates closer than window_cycles + 2 * guard_cycles share their windows. Candidates in such a group
that have no significant jump of their own (decaying inrush tails, drift) are listed as "Rejected:
gradual change (within transition of adjacent candidate)". If the group still has two or more CUSUM
candidates and two or more jumps, every jump is reported with its own K as "Uncertain: closely spaced
switches (ΔP from jump)" (the windows overlap, so a windowed ΔP would mix them). Two candidates sharing
a single jump: "Uncertain: N overlapping candidates merged".

Status (reasons combined with "; ")
-----------------------------------
- "Rejected: below minimum ΔP", "Rejected: gradual change", "Rejected: gradual change (within
  transition of adjacent candidate)": only when no significant jump exists; counted in the summary,
  kept in the returned table, not listed in the Excel events sheet.
- "Uncertain: near boundary", "Uncertain: next candidate too close", "Uncertain: soft transition over
  N cycles", "Uncertain: unsteady pre-window", "Uncertain: unsteady post-window",
  "Uncertain: transient after switch (inrush or another switch; ΔP = settled change)" (K overshoots
  the settled change), "Uncertain: gradual or multi-step change" (the jump explains too little of the
  settled change), "Uncertain: unsettled transition (possible multiple steps)" (post-window delayed
  without overshoot), "Uncertain: ΔP from jump" (the windowed change could not be used),
  "Uncertain: contains another switch during settling (split)" (first jump of a multi-jump event),
  "Uncertain: switch inside transition of previous candidate" (later jumps, ΔP = their K),
  "Uncertain: closely spaced switches (ΔP from jump)", "Uncertain: N overlapping candidates merged",
  "Uncertain: possible multiple switches within the transition", "Uncertain: level change below
  minimum ΔP (spike, cancelling switches, or a jump at the noise limit)".
- "Verified": none of the above.

Accepted limitations (never Verified; listed as Uncertain whenever a significant jump exists)
------------------------------------------------------------------------------------------------
- Switches fewer than fit_cycles + 1 (5) cycles apart are one row: the larger jump suppresses the
  other. The row is Uncertain (K disagrees with the windowed change, or the settling is delayed), its
  ΔP is the settled net change or K, and the merged switch has no row of its own.
- A switch during a steep inrush decay (e.g. within about 15-25 cycles of a 5x, tau = 0.1 s inrush) or
  a small one (about 10 W) on a steep ramp (>= 0.5 W/cycle) may not pass the break test, because the
  local first differences scatter more than the switch. It then has no row; the first switch's settled
  ΔP includes it and that row is Uncertain (transient after switch). When such a switch is found, its
  K is biased by the decay curvature (up to about 10 % of its size, more in heavy noise) and the first
  row's ΔP by the opposite amount; their sum stays the settled net change. Both rows are Uncertain.
- Large decaying transients (motor run-ups) can contain fast changes of P that pass the jump tests
  (e.g. the end of a run-up). They are listed as "switch inside transition of previous candidate":
  from P alone they cannot be told apart from a switch during the transient.
- Soft starts without a significant jump are not listed when they have an exponential profile, last
  longer than 0.5 s, or lie within 1 s of another candidate or of the recording edge. A 0.5 s linear
  ramp between two stable levels is indistinguishable from a soft start and is listed as one.
- A 10 W soft start over 0.4-0.5 s can be lost in noise (it rises less than 0.5 W per cycle).
"""

from __future__ import annotations

import bisect
from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd

from .cusum import steady_tolerance, steady_windows
from .jumps import jump_at, jump_statistics, local_jump_at, significant_jumps

VERIFIED = "Verified"
REJECTED_PREFIX = "Rejected"
SPLIT_STATUS = "Uncertain: switch inside transition of previous candidate"
ABSORBED_STATUS = "Rejected: gradual change (within transition of adjacent candidate)"
CLOSE_STATUS = "Uncertain: closely spaced switches (ΔP from jump)"
TRANSIENT_REASON = "transient after switch (inrush or another switch; ΔP = settled change)"
MULTI_STEP_REASON = "gradual or multi-step change"
FROM_JUMP_REASON = "ΔP from jump"
RETURN_REASON = "level change below minimum ΔP (spike, cancelling switches, or a jump at the noise limit)"
MULTI_IN_TRANSITION_REASON = "possible multiple switches within the transition"
EVENT_TABLE_COLUMNS = [
    "change_cycle", "cusum_change_cycle", "last_change_cycle", "n_merged", "time_s", "event", "dp_w", "dq_var", "dirms_a",
    "abrupt_dp_w", "pre_start", "pre_end", "post_start", "post_end", "status",
]
FLOAT_COLUMNS = ["time_s", "dp_w", "dq_var", "dirms_a", "abrupt_dp_w"]
TEXT_COLUMNS = ["event", "status"]
INT_COLUMNS = [c for c in EVENT_TABLE_COLUMNS if c not in FLOAT_COLUMNS + TEXT_COLUMNS]


@dataclass(frozen=True)
class VerifyConfig:
    window_cycles: int = 10  # ~0.17 s at 60 Hz: enough cycles for a robust median, short enough for close events
    guard_cycles: int = 3  # skip the change cycle (partial) and the first transient cycles
    max_settle_cycles: int = 60  # look up to ~1 s for a steady post-window (motor/inrush settling)
    min_delta_p_w: float = 5.0  # smallest |dP| reported as an event; below this drift/wander dominates
    min_delta_sigma: float = 8.0  # ... raised to 8 noise sigmas on noisy recordings
    steady_tol_floor_w: float = 3.0  # steady if max-min P <= 3 W ...
    steady_tol_sigma: float = 6.0  # ... or 6 noise sigmas ...
    steady_tol_rel: float = 0.02  # ... or 2 % of the window median power (largest applies; not for soft starts)
    fit_cycles: int = 4  # cycles per side for the straight-line fits of the jump statistic K
    max_jump_gap: int = 3  # a switch completes within 1-3 cycles (<= 50 ms): longer is a soft transition
    curvature_gate: float = 3.0  # curvature bias is removed only when it exceeds 3 noise sd (jumps.py)
    jump_search_cycles: int = 2  # change-point uncertainty (+- cycles) around the anchor
    max_jump_mismatch_fraction: float = 0.1  # Verified: K within 10 % of the windowed change
    max_rise_cycles: int = 30  # soft transitions must complete within 0.5 s (activation), drift takes seconds
    max_soft_slope_fraction: float = 0.25  # flank slopes may explain at most 25 % of a soft transition's dP
    stable_cycles: int = 60  # a soft transition's levels must be stable for 1 s (60 Hz) on both sides
    max_ramp_bias_fraction: float = 0.01  # pre-window slope bias on the windowed dP: <= max(noise, 1 % of dP)
    max_soft_asymmetry: float = 1.8  # soft rise: (t90 - t50) / (t50 - t10) within [1/1.8, 1.8]; exponential: 2.7


def _clusters(cands: list[dict], min_gap: int) -> list[list[dict]]:
    groups: list[list[dict]] = []
    for c in sorted(cands, key=lambda c: c["cp"]):
        if groups and c["cp"] - groups[-1][-1]["cp"] < min_gap:
            groups[-1].append(c)
        else:
            groups.append([c])
    return groups


def _steady(p_win: np.ndarray, sigma: float, cfg: VerifyConfig) -> bool:
    if p_win.size < 2:
        return False
    flag, _, _ = steady_windows(p_win, p_win.size, sigma, cfg.steady_tol_floor_w, cfg.steady_tol_sigma, cfg.steady_tol_rel)
    return bool(flag[0])


def _noise_steady(p_win: np.ndarray, tol: float) -> bool:
    """Steady with an absolute tolerance: spread <= tol and no trend between the window halves."""
    if p_win.size < 2:
        return False
    h = p_win.size // 2
    return bool(np.ptp(p_win) <= tol and abs(np.median(p_win[p_win.size - h :]) - np.median(p_win[:h])) <= tol / 4)


def _stable_level(p: np.ndarray, start: int, stop: int, tol: float, w: int) -> bool:
    """[start, stop) is one stable level: every w-cycle block spreads <= tol and the block medians agree to
    tol / 2 (a drift or a return towards another level moves the medians; noise hardly does)."""
    if start < 0 or stop > p.size or stop - start < w:
        return False
    blocks = [p[j : j + w] for j in range(start, stop - w + 1, w)]
    return all(np.ptp(b) <= tol for b in blocks) and float(np.ptp([np.median(b) for b in blocks])) <= tol / 2


def _slope(p_win: np.ndarray) -> float:
    """Robust slope (W per cycle) from the medians of the two window halves."""
    h = p_win.size // 2
    return float((np.median(p_win[p_win.size - h :]) - np.median(p_win[:h])) / max(p_win.size - h, 1))


def _post_window(p, first, limit, sigma, cfg) -> tuple[int, int, bool, bool]:
    """(start, end, fits, steady) of the post-window searched in [first, first + max_settle]."""
    w = cfg.window_cycles
    if first + w > limit:
        return first, max(first, limit), False, False
    span = range(first, min(first + cfg.max_settle_cycles, limit - w) + 1)
    for s in span:
        if _steady(p[s : s + w], sigma, cfg):
            return s, s + w, True, True
    best = min(span, key=lambda s: np.ptp(p[s : s + w]))  # least-spread window: closest to settled
    return best, best + w, True, False


def _overshoots(transition: np.ndarray, post: np.ndarray, dp: float, sigma: float, cfg: VerifyConfig) -> bool:
    """True if a delayed transition goes beyond the final level in the step direction (inrush-like)."""
    if transition.size == 0:
        return False
    level = float(np.median(post))
    tol = steady_tolerance(level, sigma, cfg.steady_tol_floor_w, cfg.steady_tol_sigma, cfg.steady_tol_rel)
    return bool(transition.max() > level + tol) if dp > 0 else bool(transition.min() < level - tol)


def _windows(p, first, last, limit, sigma, cfg) -> dict:
    """Pre/post window bounds for an event whose change cycles span first..last."""
    n, w, g = p.size, cfg.window_cycles, cfg.guard_cycles
    pre_end = first - g if first - g > 0 else (first - 1 if first - 1 > 0 else first)
    pre_start = max(pre_end - w, 0)
    post_first = last + g if last + g < limit else (last + 1 if last + 1 < limit else last)
    post_start, post_end, post_fits, post_steady = _post_window(p, post_first, min(limit, n), sigma, cfg)
    return {"pre_start": pre_start, "pre_end": pre_end, "pre_fits": first - g - w >= 0,
            "post_start": post_start, "post_end": post_end, "post_fits": post_fits, "post_steady": post_steady,
            "post_blocked": not post_fits and limit < n, "post_first": post_first,
            "have": pre_end > pre_start and post_end > post_start}


def _delta(x: np.ndarray, wd: dict) -> float:
    return float(np.median(x[wd["post_start"] : wd["post_end"]]) - np.median(x[wd["pre_start"] : wd["pre_end"]]))


def _soft_transition(p, first, alarm, hi_bound, sigma, min_dp, cfg) -> tuple[int, int] | None:
    """(a, b) for a soft transition: rise in cycles a .. b-1 (<= max_rise_cycles) between two stable levels.

    The tolerance is noise-based only: tol = max(steady_tol_floor_w, steady_tol_sigma * sigma).
    1. Levels: the latest steady window ending at or before the CUSUM change point (CUSUM's change
       point lies at most a few cycles into a rise) and the first steady window starting at or after
       the alarm, within max_rise_cycles.
    2. Rise bounds: the first cycle that leaves the pre level, and the last cycle not yet at the post
       level, by more than tol / 2; the start is walked back (and the end forward) while cycles are still
       measurably (> max(3 sigma, 1 % of dP)) off the pre (post) level, so the timestamp marks where the
       rise began and the post-window starts where it ended.
    3. Flank windows just outside the rise must be steady, with slopes explaining <=
       max_soft_slope_fraction of the change.
    4. Both levels must be stable for stable_cycles: [a - stable, a) and [b, b + stable) (within the
       recording and before the next candidate). Oscillations, drifts and the ends of oscillations fail.
    5. The rise must be ramp-like: it crosses the middle of the change between 25 % and 75 % of its
       duration, and roughly symmetric: (t90 - t50) / (t50 - t10) within [1 / max_soft_asymmetry,
       max_soft_asymmetry] (interpolated 10/50/90 % crossings; 1 for a linear or S-shaped rise, 2.7 for a
       first-order exponential approach, which therefore fails).
    """
    w, r, n, st = cfg.window_cycles, cfg.max_rise_cycles, p.size, cfg.stable_cycles
    tol = max(cfg.steady_tol_floor_w, cfg.steady_tol_sigma * sigma)
    a0 = next((a for a in range(first, max(first - r, w) - 1, -1) if _noise_steady(p[a - w : a], tol)), None)
    if a0 is None:
        return None
    b0 = next((b for b in range(max(alarm, a0 + 1), min(a0 + r + w, hi_bound - w) + 1)
               if _noise_steady(p[b : b + w], tol)), None)
    if b0 is None:
        return None
    lvl0, lvl1 = float(np.median(p[a0 - w : a0])), float(np.median(p[b0 : b0 + w]))
    dp = lvl1 - lvl0
    if abs(dp) < min_dp:
        return None
    seg = np.arange(a0 - w, b0 + w)
    away0 = seg[np.abs(p[seg] - lvl0) > tol / 2]
    away1 = seg[np.abs(p[seg] - lvl1) > tol / 2]
    if away0.size == 0 or away1.size == 0:
        return None
    a, b = int(away0[0]), int(away1[-1]) + 1
    sign, thr = np.sign(dp), max(3.0 * sigma, 0.01 * abs(dp))
    while a - 1 > w and sign * (p[a - 1] - lvl0) > thr:  # walk back to where the rise measurably began
        a -= 1
    while b < n - w and sign * (lvl1 - p[b]) > thr:  # ... and forward to where it measurably ended
        b += 1
    frac = sign * (p[a:b] - lvl0) / abs(dp) if b > a else np.zeros(0)
    i25, i75 = (np.argmax(frac >= 0.25), np.argmax(frac >= 0.75)) if frac.size else (0, 0)
    if frac.size and frac.max() >= 0.75 and i75 > i25:  # noise hides the first cycles of a slow rise:
        a = max(min(a, int(round(a + i25 - (i75 - i25) / 2))), w)  # extrapolate the 25-75 % line to the old level
    if not (w <= a < b <= min(hi_bound, n) - w) or b - a > r:
        return None
    pre, post = p[a - w : a], p[b : b + w]
    if not (_noise_steady(pre, tol) and _noise_steady(post, tol)):
        return None
    lvl0, lvl1 = float(np.median(pre)), float(np.median(post))
    dp = lvl1 - lvl0
    drift = max(abs(_slope(pre)), abs(_slope(post))) * (b - a + w)
    if abs(dp) < min_dp or drift > cfg.max_soft_slope_fraction * abs(dp):
        return None
    if b + st > min(hi_bound, n) or not (_stable_level(p, a - st, a, tol, w) and _stable_level(p, b, b + st, tol, w)):
        return None
    crossed = np.flatnonzero(np.sign(dp) * (p[a:b] - (lvl0 + lvl1) / 2) >= 0)
    if crossed.size == 0 or not 0.25 <= (crossed[0] + 0.5) / (b - a) <= 0.75:
        return None
    seg = np.sign(dp) * (p[a - 1 : b + 1] - lvl0) / abs(dp)  # 0 at the old level, 1 at the new one
    t10, t50, t90 = (_first_crossing(seg, lv) for lv in (0.1, 0.5, 0.9))
    if None in (t10, t50, t90) or not (t50 - t10 > 0 and t90 - t50 > 0):
        return None
    if not 1 / cfg.max_soft_asymmetry <= (t90 - t50) / (t50 - t10) <= cfg.max_soft_asymmetry:
        return None  # first-order (exponential) shape: fast start, long tail (or its mirror image)
    return a, b


def _first_crossing(y, level) -> float | None:
    """Interpolated index where y first reaches level, or None."""
    k = np.flatnonzero(y >= level)
    if k.size == 0:
        return None
    k = int(k[0])
    if k == 0:
        return 0.0
    return k - 1 + (level - y[k - 1]) / (y[k] - y[k - 1])


def _row(**kw) -> dict:
    row = {"n_merged": 1, "dq_var": np.nan, "abrupt_dp_w": np.nan, "pre_start": -1, "pre_end": -1,
           "post_start": -1, "post_end": -1}
    row.update(kw)
    return row


def verify_events(features: pd.DataFrame, candidates: pd.DataFrame, sigma: float, sampling_rate: float,
                  q_reliable: bool, config: VerifyConfig | None = None) -> tuple[pd.DataFrame, dict]:
    """Verify CUSUM candidates and compute differential signatures. Inputs are not modified.

    Returns (events, info); events has EVENT_TABLE_COLUMNS, one row per significant jump (event or
    split-off switch), soft transition, absorbed candidate or rejected candidate.
    """
    cfg = config or VerifyConfig()
    p = features["p_w"].to_numpy(dtype=float)
    q = features["q_var"].to_numpy(dtype=float)
    irms = features["irms_a"].to_numpy(dtype=float)
    regular = features["regular"].to_numpy(dtype=bool)
    starts = features["start_sample"].to_numpy()
    n, w, g, s = p.size, cfg.window_cycles, cfg.guard_cycles, cfg.jump_search_cycles
    min_dp = max(cfg.min_delta_p_w, cfg.min_delta_sigma * sigma)
    sep = cfg.fit_cycles + cfg.max_jump_gap  # cycles K needs on each side of an anchor
    nms = cfg.fit_cycles  # jumps closer than fit + 1 share a fit window: only the larger is kept
    k_p, s_p, gap = jump_statistics(p, cfg.fit_cycles, cfg.max_jump_gap, sigma, cfg.curvature_gate)
    claimed: list[int] = []  # jumps already reported (their side lobes must not be reported again)

    def t_of(c):
        return float(starts[min(max(c, 0), n - 1)] / sampling_rate)

    def jumps(lo, hi):
        return [x for x in significant_jumps(k_p, s_p, lo, hi, min_dp, nms) if all(abs(x - y) > nms for y in claimed)]

    def q_ok_at(x):
        gx = int(gap[x])
        return q_reliable and regular[max(x - gx + 1 - cfg.fit_cycles, 0) : x + 1 + cfg.fit_cycles].all()

    def fit_clean(x):
        """K at x is reliable when it agrees with the local jump R (no other change inside its fit windows)."""
        r = local_jump_at(p, x, int(gap[x]), cfg.fit_cycles)
        tol = max(cfg.steady_tol_floor_w, cfg.steady_tol_sigma * sigma, cfg.max_jump_mismatch_fraction * abs(r))
        return not np.isfinite(r) or abs(k_p[x] - r) <= tol

    def jump_signature(x):
        """(dP, dQ, dIrms) of the jump at x: K of P, Q and Irms; the local jump R where K is contaminated."""
        gx, f = int(gap[x]), cfg.fit_cycles
        measure = jump_at if fit_clean(x) else local_jump_at
        dq = measure(q, x, gx, f) if q_ok_at(x) else np.nan
        dp = float(k_p[x]) if measure is jump_at else measure(p, x, gx, f)
        return dp, dq, measure(irms, x, gx, f)

    def jump_q(x):
        return jump_signature(x)[1]

    def jump_irms(x):
        return jump_signature(x)[2]

    def several_in_transition(x):
        """A single switch leaves at most one cycle between the old and new level (its partial cycle);
        two or more transition cycles clearly between the levels (by more than 15 % of the change and the
        noise tolerance) mean more than one switch."""
        gx = int(gap[x])
        if gx < 2 or x - gx < 0 or x + 1 >= n:
            return False
        lo_lvl, hi_lvl = p[x - gx], p[x + 1]  # the cycles just before and after the transition
        margin = max(0.15 * abs(hi_lvl - lo_lvl), cfg.steady_tol_floor_w, cfg.steady_tol_sigma * sigma)
        tr = p[x - gx + 1 : x + 1]
        between = (np.minimum(lo_lvl, hi_lvl) + margin < tr) & (tr < np.maximum(lo_lvl, hi_lvl) - margin)
        return int(np.sum(between)) >= 2

    def _jump_row(x, cusum_cycle, status):
        """Event row whose signature is the jump at cycle x (P, Q and Irms)."""
        gx = int(gap[x])
        dp_x, dq_x, di_x = jump_signature(x)
        return _row(change_cycle=x, cusum_change_cycle=cusum_cycle, last_change_cycle=x, time_s=t_of(x),
                    event="ON" if k_p[x] > 0 else "OFF", dp_w=dp_x, dq_var=dq_x,
                    dirms_a=di_x, abrupt_dp_w=float(k_p[x]),
                    pre_start=x - gx + 1 - cfg.fit_cycles, pre_end=x - gx + 1, post_start=x + 1,
                    post_end=x + 1 + cfg.fit_cycles, status=status)

    cands = [
        {"cp": int(r.change_cycle), "alarm": int(r.alarm_cycle), "dir": int(r.direction),
         "resume": int(getattr(r, "resume_cycle", r.alarm_cycle + 1)), "cusum": int(r.change_cycle)}
        for r in candidates.itertuples(index=False)
    ]
    for c in cands:
        c["jump"] = bool(jumps(c["cp"] - s, max(c["alarm"], c["cp"]) + s))

    rows: list[dict] = []
    queue: list[list[dict]] = []
    for grp in _clusters(cands, w + 2 * g):
        keep = [c for c in grp if c["jump"]] if len(grp) > 1 else grp
        keep = keep or grp[:1]
        for c in grp:
            if c not in keep:
                rows.append(_row(change_cycle=c["cp"], cusum_change_cycle=c["cusum"], last_change_cycle=c["cp"],
                                 time_s=t_of(c["cp"]), event="ON" if c["dir"] > 0 else "OFF", dp_w=np.nan,
                                 dirms_a=np.nan, status=ABSORBED_STATUS))
        queue.append(keep)

    n_split = 0
    i = 0
    while i < len(queue):
        group = queue[i]
        next_first = queue[i + 1][0]["cp"] if i + 1 < len(queue) else n
        first, last = group[0]["cp"], group[-1]["cp"]
        cusum_first = group[0]["cusum"]
        alarm_hi = max(c["alarm"] for c in group)
        resume = max(c["resume"] for c in group)
        limit = next_first - g if i + 1 < len(queue) else n
        lo = first - s
        hi = min(max(alarm_hi + s, resume - 1 + s), next_first - s - 1, n - 1)
        found = sorted(jumps(lo, min(next_first - s - 1, n - 1)))
        found_in_region = [x for x in found if x <= hi]
        reasons: list[str] = []

        if not found_in_region:
            # ---------- no significant jump: soft transition, or not a switch ----------
            wd = _windows(p, first, last, limit, sigma, cfg)
            k_known = first - sep >= 0 and first + sep < n  # K needs fit + gap cycles on both sides
            soft = None
            if wd["have"] and k_known:
                soft = _soft_transition(p, first, alarm_hi, limit, sigma, min_dp, cfg)
                if soft is not None:
                    a, b = soft
                    first = last = a
                    wd = {"pre_start": a - w, "pre_end": a, "pre_fits": True, "post_start": b, "post_end": b + w,
                          "post_fits": True, "post_steady": True, "post_blocked": False, "have": True}
            if not wd["pre_fits"] or (not wd["post_fits"] and not wd["post_blocked"]):
                reasons.append("near boundary")
            if wd["post_blocked"]:
                reasons.append("next candidate too close")
            dp = dq = dirms = np.nan
            if wd["have"]:
                pre, post = slice(wd["pre_start"], wd["pre_end"]), slice(wd["post_start"], wd["post_end"])
                dp, dirms = _delta(p, wd), _delta(irms, wd)
                dq = _delta(q, wd) if q_reliable and regular[pre].all() and regular[post].all() else np.nan
                if soft is not None:
                    reasons.append(f"soft transition over {soft[1] - soft[0]} cycles")
                elif wd["pre_fits"] and not _steady(p[pre], sigma, cfg):
                    reasons.append("unsteady pre-window")
            if len(group) > 1:
                reasons.append(f"{len(group)} overlapping candidates merged")
            if wd["have"] and abs(dp) < min_dp:
                status = f"{REJECTED_PREFIX}: below minimum ΔP"
            elif wd["have"] and k_known and soft is None:
                status = f"{REJECTED_PREFIX}: gradual change"
            else:
                status = "Uncertain: " + "; ".join(reasons) if reasons else VERIFIED
            sign = np.sign(dp) if np.isfinite(dp) and dp != 0 else group[0]["dir"]
            near_k = [x for x in range(max(first - s, 0), min(first + s, n - 1) + 1) if np.isfinite(s_p[x])]
            abrupt = float(k_p[max(near_k, key=lambda x: s_p[x])]) if near_k else np.nan  # largest (insignificant) K
            rows.append(_row(change_cycle=first, cusum_change_cycle=cusum_first, last_change_cycle=last,
                             n_merged=len(group), time_s=t_of(first), event="ON" if sign > 0 else "OFF",
                             dp_w=dp, dq_var=dq, dirms_a=dirms, abrupt_dp_w=abrupt,
                             pre_start=wd["pre_start"], pre_end=wd["pre_end"],
                             post_start=wd["post_start"], post_end=wd["post_end"], status=status))
            i += 1
            continue

        # ---------- jump evidence ----------
        onset = found_in_region[0]
        for c in group:  # a CUSUM change point whose own jump was merged into a larger jump (inseparable pair)
            own = jumps(c["cp"] - s, max(c["alarm"], c["cp"]) + s)
            if own and own[0] < onset - 1:  # (a jump's only earlier side lobe is at onset - 1)
                onset = own[0]
        near = [c["cp"] for c in group if abs(c["cp"] - onset) <= s]
        anchor = near[0] if near else onset
        # the event's jumps: the onset plus every jump that starts before the post-window of those so far
        event_jumps = [onset]
        rest = [x for x in found if x > onset + nms]
        wd = _windows(p, anchor, anchor, limit, sigma, cfg)
        while rest and rest[0] - int(gap[rest[0]]) + 1 < wd["post_end"]:  # starts before the post-window ends
            event_jumps.append(rest.pop(0))
            wd = _windows(p, anchor, event_jumps[-1], limit, sigma, cfg)
        for x2 in [x for x in rest if x <= hi]:  # inside the CUSUM pause, after a post-window: own candidate
            new = [{"cp": x2, "alarm": x2, "dir": int(np.sign(k_p[x2])), "resume": x2 + 1, "cusum": -1, "jump": True}]
            queue.insert(bisect.bisect_left([grp[0]["cp"] for grp in queue], x2, lo=i + 1), new)
        claimed.extend(event_jumps)
        later = event_jumps[1:]

        if len(group) > 1 and later:
            # closely spaced CUSUM candidates with their own jumps: each reported with its jump
            for x in event_jumps:
                rows.append(_jump_row(x, cusum_first if x == onset else -1, CLOSE_STATUS))
            n_split += len(later)
            i += 1
            continue

        if not wd["pre_fits"] or (not wd["post_fits"] and not wd["post_blocked"]):
            reasons.append("near boundary")
        if wd["post_blocked"]:
            reasons.append("next candidate too close")
        k0 = float(k_p[onset])
        j0 = jump_signature(onset)  # the onset's own jump (K, or R where K is contaminated)
        sign = 1.0 if k0 > 0 else -1.0
        dp = dq = dirms = np.nan
        use_settled = consistent = False
        if wd["have"]:
            pre, post = slice(wd["pre_start"], wd["pre_end"]), slice(wd["post_start"], wd["post_end"])
            pre_ok = _steady(p[pre], sigma, cfg)
            post_ok = _steady(p[post], sigma, cfg)
            d_s = _delta(p, wd) - sum(jump_signature(x)[0] for x in later)
            tol = max(cfg.steady_tol_floor_w, cfg.steady_tol_sigma * sigma, cfg.max_jump_mismatch_fraction * abs(d_s))
            consistent = abs(j0[0] - d_s) <= tol
            # a background slope before the switch biases the windowed change by slope * window distance;
            # tolerated up to the noise level or 1 % of the change, otherwise the (slope-free) jump is used
            ramp_bias = abs(_slope(p[pre])) * ((wd["post_start"] + wd["post_end"]) - (wd["pre_start"] + wd["pre_end"])) / 2
            bias_tol = max(cfg.steady_tol_floor_w, cfg.steady_tol_sigma * sigma, cfg.max_ramp_bias_fraction * abs(d_s))
            use_settled = (pre_ok and ramp_bias <= bias_tol and np.sign(d_s) == sign and abs(d_s) >= min_dp
                           and (post_ok or abs(j0[0]) > abs(d_s)))
            if use_settled:
                dp = d_s
                dirms = _delta(irms, wd) - sum(jump_irms(x) for x in later)
                q_ok = q_reliable and regular[pre].all() and regular[post].all()
                dq = _delta(q, wd) - sum(jump_q(x) for x in later) if q_ok else np.nan
            if wd["pre_fits"] and not pre_ok:
                reasons.append("unsteady pre-window")
            if use_settled and not consistent:
                reasons.append(TRANSIENT_REASON if abs(j0[0]) > abs(d_s) else MULTI_STEP_REASON)
            delayed = wd["post_start"] > wd["post_first"]
            if use_settled and consistent and delayed:
                tr = p[wd["post_first"] : wd["post_start"]]
                reasons.append(TRANSIENT_REASON if _overshoots(tr, p[post], dp, sigma, cfg)
                               else "unsettled transition (possible multiple steps)")
            if wd["post_fits"] and not wd["post_steady"]:
                reasons.append("unsteady post-window")
            if pre_ok and post_ok and abs(d_s) < min_dp:
                reasons.append(RETURN_REASON)
        if several_in_transition(onset):
            reasons.append(MULTI_IN_TRANSITION_REASON)
        if not use_settled:
            dp, dq, dirms = j0
            reasons.append(FROM_JUMP_REASON)
        if later:
            reasons.append("contains another switch during settling (split)")
        if len(group) > 1:
            reasons.append(f"{len(group)} overlapping candidates merged")
        status = "Uncertain: " + "; ".join(reasons) if reasons else VERIFIED
        rows.append(_row(change_cycle=anchor, cusum_change_cycle=cusum_first, last_change_cycle=event_jumps[-1],
                         n_merged=len(group), time_s=t_of(anchor), event="ON" if sign > 0 else "OFF",
                         dp_w=dp, dq_var=dq, dirms_a=dirms, abrupt_dp_w=k0, pre_start=wd["pre_start"],
                         pre_end=wd["pre_end"], post_start=wd["post_start"], post_end=wd["post_end"], status=status))
        for x in later:  # switches during the settling: signature from their own jump
            rows.append(_jump_row(x, -1, SPLIT_STATUS))
            n_split += 1
        i += 1

    events = pd.DataFrame(rows, columns=EVENT_TABLE_COLUMNS)
    events = events.sort_values(["change_cycle", "cusum_change_cycle"], kind="stable").reset_index(drop=True)
    events = events.astype({c: int for c in INT_COLUMNS} | {c: float for c in FLOAT_COLUMNS} | {c: str for c in TEXT_COLUMNS})
    status = events["status"]
    info = {
        "n_candidates": int(len(candidates)),
        "n_merged_events": int(len(events)),
        "n_verified": int((status == VERIFIED).sum()),
        "n_uncertain": int(status.str.startswith("Uncertain").sum()),
        "n_rejected": int(status.str.startswith(REJECTED_PREFIX).sum()),
        "n_split": int(n_split),
        "min_delta_p_w": min_dp,
        "config": asdict(cfg),
    }
    return events, info
