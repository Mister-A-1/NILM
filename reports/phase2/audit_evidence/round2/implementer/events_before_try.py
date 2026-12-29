"""Stages 5-6 and 8: steady-state verification, differential signatures, ON/OFF events.

Windows
-------
- Pre-window: the window_cycles cycles ending guard_cycles before the event's change cycle.
- Post-window: the first steady window_cycles-cycle window starting guard_cycles or more after the
  (last) change cycle, searched up to max_settle_cycles later (skips inrush/settling transients) and
  never reaching closer than guard_cycles to the next event. If no steady window exists, the
  least-spread window in that range is used (closest to the settled level) and the event is marked
  unsteady. Near the recording edges partial windows are used (only the partial change cycle is
  skipped; at the very start cycle 0 alone may be the pre-level).
- Steady: max-min of P within the window <= tol = max(floor_w, tol_sigma * sigma, tol_rel * |median P|)
  and the medians of the window halves differ by <= tol / 4 (no residual trend); see cusum.steady_windows.

Signatures (sign convention: post - pre, so ON events have dP > 0)
---------------------------------------------------------------
dP, dQ, dIrms = median(post) - median(pre) of the per-cycle P, Q1 and Irms. dIrms is the change of
total RMS current; it equals the appliance's own Irms only when its current is in phase with the
existing load. dQ is reported only when the recording's cycle windowing check passed and every cycle
in both windows is regular (the one-cycle DFT behind Q1 assumes a correct cycle window).

Sudden jumps (jumps.py)
-----------------------
K(x) is the trend-corrected jump across a transition of 1..max_jump_gap cycles starting at x
(straight-line fits to fit_cycles cycles on each side, so linear drift/ramps give K = 0 and a step
gives K = its size; curvature of inrush decays is gated). A jump is significant when its significance
is >= min ΔP = max(min_delta_p_w, min_delta_sigma * sigma).

Transition region of a candidate
--------------------------------
From change_cycle - jump_search_cycles to the later of (alarm_cycle + jump_search_cycles) and the
cycle where CUSUM resumed monitoring after this alarm (resume_cycle), never reaching the next
candidate. This covers the alarm cycle and every cycle CUSUM skipped while waiting for a steady
reference, so no cycle is left unexamined.

Anchoring (where the switch is)
-------------------------------
On drifting backgrounds CUSUM's change point (where the cumulative sum last left zero) can lie well
before the real step. For a single-candidate event the most significant jump in the transition
region is located; if the CUSUM change point has no significant jump of its own (within
+- jump_search_cycles), the jump lies further away than that, it explains at least
reanchor_min_fraction of the dP measured around it (so it is a clean switch and not the middle of a
longer soft rise), and no other
significant jump precedes it in the region (a staircase of switches: a same-direction jump at least 2
cycles earlier, or an opposite one beyond the jump kernel), the event is re-anchored on it.
change_cycle is the final anchor; cusum_change_cycle keeps the CUSUM estimate.

Abrupt, soft or gradual
-----------------------
- abrupt_dp_w is K at the anchor (most significant K within +- jump_search_cycles; summed over the
  members of a merged event). If |abrupt| < min_abrupt_fraction * |dP|: "Uncertain: gradual or
  multi-step change" (fast ramp, staircase, step on strong drift).
- If the transition region contains NO significant jump, the change is not a sudden switch. It is
  then accepted only as a soft transition (see _soft_transition): a steady pre-window, a rise lasting at most
  max_rise_cycles (0.4 s; soft starters, electronic ballasts and power supplies settle within about
  0.2-0.3 s, while thermal drift lasts seconds), a steady post-window, and flank slopes that explain
  at most max_soft_slope_fraction of the change (slope * (rise + window) <= 0.25 * |dP|, so a drift
  that merely passes the steadiness tolerance is not taken for a switch). That gives
  "Uncertain: soft transition over N cycles", timestamped at the start of the rise. Otherwise:
  "Rejected: gradual change". A candidate with any significant jump in its region is never rejected
  as gradual.

Switches during settling (split)
--------------------------------
Between the anchor (plus the jump kernel's extent) and the post-window start (and the CUSUM resume
cycle), the region is scanned for further significant jumps. Inside the transition this is done only
when the settling overshoots like an inrush (a monotonic soft rise has corners that the straight-line
fits cannot follow; a delayed transition without overshoot is already flagged "unsettled transition").
Inside an inrush settling P only moves against the event (the decay), so only a same-direction jump
that visibly moves P by >= min ΔP against the decay across its transition is split off; an
opposite-direction switch during the settling cannot be told apart from the decay itself (e.g. the
current drop at the end of a motor run-up) and is not split (documented limitation).
A jump inside the settling of the event
is reported as a separate row with dP/dQ/dIrms = K of P/Q/Irms at that cycle and status
"Uncertain: switch inside transition of previous candidate"; the main event's signature is reduced by
the split-off jump and its status says so ("contains another switch during settling (split)"). If
less than min ΔP remains for the main event (e.g. CUSUM alarmed on load wobble and the real switch
came later), it becomes "Rejected: below minimum ΔP (after split)". A jump found after the main post-window becomes a new
candidate verified normally.

Merging and absorption
----------------------
Candidates closer than window_cycles + 2 * guard_cycles share their windows. Candidates in such a
group that have no significant jump of their own (decaying inrush tails, drift) are not merged with
the others: they are listed as "Rejected: gradual change (within transition of adjacent candidate)".
If two or more candidates with their own jumps remain and their jumps are more than fit_cycles +
max_jump_gap cycles apart, they are separate switches: each is reported with its trend-corrected jump
as signature, status "Uncertain: closely spaced switches (ΔP from jump)" (their windows overlap, so
the windowed dP would mix them). Otherwise they are merged: "Uncertain: N overlapping candidates
merged".

Event direction: ON if dP > 0, OFF if dP < 0 (jump or CUSUM direction when dP cannot be computed).
Timestamp: start_sample of the anchor cycle / sampling rate.

Status (reasons combined with "; ")
-----------------------------------
- "Rejected: below minimum ΔP", "Rejected: gradual change", "Rejected: gradual change (within
  transition of adjacent candidate)": counted in the summary, kept in the returned table, not listed
  in the Excel events sheet.
- "Uncertain: near boundary", "Uncertain: next candidate too close", "Uncertain: soft transition over
  N cycles", "Uncertain: gradual or multi-step change", "Uncertain: unsteady pre-window",
  "Uncertain: unsteady post-window", "Uncertain: unsettled transition (possible multiple steps)"
  (post-window delayed without inrush-like overshoot), "Uncertain: contains another switch during
  settling (split)", "Uncertain: switch inside transition of previous candidate",
  "Uncertain: closely spaced switches (ΔP from jump)",
  "Uncertain: N overlapping candidates merged".
- "Verified": none of the above.
"""

from __future__ import annotations

import bisect
from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd

from .cusum import steady_tolerance, steady_windows
from .jumps import jump_at, jump_statistics, significant_jumps

VERIFIED = "Verified"
REJECTED_PREFIX = "Rejected"
SPLIT_STATUS = "Uncertain: switch inside transition of previous candidate"
ABSORBED_STATUS = "Rejected: gradual change (within transition of adjacent candidate)"
CLOSE_STATUS = "Uncertain: closely spaced switches (ΔP from jump)"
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
    steady_tol_rel: float = 0.02  # ... or 2 % of the window median power (largest applies)
    fit_cycles: int = 4  # cycles per side for the straight-line fits of the jump statistic K
    max_jump_gap: int = 3  # a switch completes within 1-3 cycles (<= 50 ms): longer is a soft transition
    curvature_gate: float = 3.0  # curvature bias is removed only when it exceeds 3 noise sd (jumps.py)
    jump_search_cycles: int = 2  # change-point uncertainty (+- cycles) around the anchor
    min_abrupt_fraction: float = 0.5  # at least half of dP must occur in the sudden jump to be a single switch
    reanchor_min_fraction: float = 0.8  # a re-anchored jump must explain >= 80 % of its dP (clean switch, not
    #                                     part of a longer soft rise, which a 3-cycle kernel only partly covers)
    max_rise_cycles: int = 24  # soft transitions must complete within 0.4 s (activation), drift takes seconds
    max_soft_slope_fraction: float = 0.25  # flank slopes may explain at most 25 % of a soft transition's dP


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
            "post_blocked": not post_fits and limit < n,
            "have": pre_end > pre_start and post_end > post_start}


def _delta(x: np.ndarray, wd: dict) -> float:
    return float(np.median(x[wd["post_start"] : wd["post_end"]]) - np.median(x[wd["pre_start"] : wd["pre_end"]]))


def _soft_transition(p, first, alarm, hi_bound, sigma, min_dp, cfg) -> tuple[int, int] | None:
    """(a, b) for a soft transition: rise in cycles a .. b-1 (<= max_rise_cycles), with steady flank
    windows [a-W, a) and [b, b+W) whose slopes explain <= max_soft_slope_fraction of the change.

    1. Levels: the latest steady window ending at or before the CUSUM change point (CUSUM's change
       point lies at most a few cycles into a rise, where the deviation first exceeded k) and the
       first steady window starting at or after the alarm, within max_rise_cycles.
    2. Rise bounds: the first cycle that leaves the pre level, and the last cycle not yet at the post
       level, by more than half the steady tolerance (the same scale that defines a steady window);
       the start is then walked back while cycles are still measurably (> max(3 sigma, 1 % of dP))
       off the pre level, so the timestamp marks where the rise began.
    3. Flank windows are re-taken just outside the rise and must be steady with small slope.
    """
    w, r, n = cfg.window_cycles, cfg.max_rise_cycles, p.size
    a0 = next((a for a in range(first, max(first - r, w) - 1, -1) if _steady(p[a - w : a], sigma, cfg)), None)
    if a0 is None:
        return None
    b0 = next((b for b in range(max(alarm, a0 + 1), min(a0 + r + w, hi_bound - w) + 1)
               if _steady(p[b : b + w], sigma, cfg)), None)
    if b0 is None:
        return None
    lvl0, lvl1 = float(np.median(p[a0 - w : a0])), float(np.median(p[b0 : b0 + w]))
    dp = lvl1 - lvl0
    if abs(dp) < min_dp:
        return None
    seg = np.arange(a0 - w, b0 + w)
    tol0 = 0.5 * steady_tolerance(lvl0, sigma, cfg.steady_tol_floor_w, cfg.steady_tol_sigma, cfg.steady_tol_rel)
    tol1 = 0.5 * steady_tolerance(lvl1, sigma, cfg.steady_tol_floor_w, cfg.steady_tol_sigma, cfg.steady_tol_rel)
    away0 = seg[np.abs(p[seg] - lvl0) > tol0]
    away1 = seg[np.abs(p[seg] - lvl1) > tol1]
    if away0.size == 0 or away1.size == 0:
        return None
    a, b = int(away0[0]), int(away1[-1]) + 1
    sign, thr = np.sign(dp), max(3.0 * sigma, 0.01 * abs(dp))
    while a - 1 > w and sign * (p[a - 1] - lvl0) > thr:  # walk back to where the rise measurably began
        a -= 1
    if not (w <= a < b <= min(hi_bound, n) - w) or b - a > r:
        return None
    pre, post = p[a - w : a], p[b : b + w]
    if not (_steady(pre, sigma, cfg) and _steady(post, sigma, cfg)):
        return None
    dp = float(np.median(post) - np.median(pre))
    drift = max(abs(_slope(pre)), abs(_slope(post))) * (b - a + w)
    if abs(dp) < min_dp or drift > cfg.max_soft_slope_fraction * abs(dp):
        return None
    return a, b


def _row(**kw) -> dict:
    row = {"n_merged": 1, "dq_var": np.nan, "abrupt_dp_w": np.nan, "pre_start": -1, "pre_end": -1,
           "post_start": -1, "post_end": -1}
    row.update(kw)
    return row


def verify_events(features: pd.DataFrame, candidates: pd.DataFrame, sigma: float, sampling_rate: float,
                  q_reliable: bool, config: VerifyConfig | None = None) -> tuple[pd.DataFrame, dict]:
    """Verify CUSUM candidates and compute differential signatures. Inputs are not modified.

    Returns (events, info); events has EVENT_TABLE_COLUMNS, one row per event, split-off switch,
    absorbed candidate or rejected candidate.
    """
    cfg = config or VerifyConfig()
    p = features["p_w"].to_numpy(dtype=float)
    q = features["q_var"].to_numpy(dtype=float)
    irms = features["irms_a"].to_numpy(dtype=float)
    regular = features["regular"].to_numpy(dtype=bool)
    starts = features["start_sample"].to_numpy()
    n, w, g, s = p.size, cfg.window_cycles, cfg.guard_cycles, cfg.jump_search_cycles
    min_dp = max(cfg.min_delta_p_w, cfg.min_delta_sigma * sigma)
    sep = cfg.fit_cycles + cfg.max_jump_gap
    k_p, s_p, gap = jump_statistics(p, cfg.fit_cycles, cfg.max_jump_gap, sigma, cfg.curvature_gate)

    def t_of(c):
        return float(starts[min(max(c, 0), n - 1)] / sampling_rate)

    def jumps(lo, hi):
        return significant_jumps(k_p, s_p, lo, hi, min_dp, sep)

    def _jump_row(x, cusum_cycle, status):
        """Event row whose signature is the trend-corrected jump at cycle x (P, Q and Irms)."""
        gx = int(gap[x])
        q_ok = q_reliable and regular[max(x - gx + 1 - cfg.fit_cycles, 0) : x + 1 + cfg.fit_cycles].all()
        kq = jump_at(q, x, gx, cfg.fit_cycles) if q_ok else np.nan
        return _row(change_cycle=x, cusum_change_cycle=cusum_cycle, last_change_cycle=x, time_s=t_of(x),
                    event="ON" if k_p[x] > 0 else "OFF", dp_w=float(k_p[x]), dq_var=kq,
                    dirms_a=jump_at(irms, x, gx, cfg.fit_cycles), abrupt_dp_w=float(k_p[x]),
                    pre_start=x - gx + 1 - cfg.fit_cycles, pre_end=x - gx + 1, post_start=x + 1,
                    post_end=x + 1 + cfg.fit_cycles, status=status)

    def _staircase(x, lo):
        """Another switch precedes x in the region: a same-direction significant jump at <= x-2 (K's
        only same-sign side lobe is at x+-1) or an opposite one beyond the kernel's reach."""
        for y in range(max(lo, 0), x - 1):
            if np.isfinite(s_p[y]) and s_p[y] >= min_dp:
                if np.sign(k_p[y]) == np.sign(k_p[x]) or y <= x - sep:
                    return True
        return False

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
        region = jumps(lo, hi)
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

        wd = _windows(p, first, last, limit, sigma, cfg)
        if (len(group) == 1 and region and abs(region[0] - first) > s and not jumps(first - s, first + s)
                and not _staircase(region[0], lo)):
            x = region[0]
            wx = _windows(p, x, x, limit, sigma, cfg)
            if wx["have"] and abs(k_p[x]) >= cfg.reanchor_min_fraction * abs(_delta(p, wx)):
                first = last = x  # re-anchor on the actual switch
                wd = wx

        # K needs fit + gap clean cycles on both sides of the anchor; closer to an edge it is not judged
        k_known = first - sep >= 0 and first + sep < n
        soft = None
        if wd["have"] and k_known and not region:
            soft = _soft_transition(p, first, alarm_hi, limit, sigma, min_dp, cfg)
            if soft is not None:
                a, b = soft
                first = last = a
                wd = {"pre_start": a - w, "pre_end": a, "pre_fits": True, "post_start": b, "post_end": b + w,
                      "post_fits": True, "post_steady": True, "post_blocked": False, "have": True}

        pre_start, pre_end, post_start, post_end = wd["pre_start"], wd["pre_end"], wd["post_start"], wd["post_end"]
        have = wd["have"]
        if not wd["pre_fits"] or (not wd["post_fits"] and not wd["post_blocked"]):
            reasons.append("near boundary")
        if wd["post_blocked"]:
            reasons.append("next candidate too close")

        dp = dq = dirms = abrupt = np.nan
        splits: list[int] = []
        injected: list[int] = []
        if have:
            pre, post = slice(pre_start, pre_end), slice(post_start, post_end)
            dp, dirms = _delta(p, wd), _delta(irms, wd)
            q_ok = q_reliable and regular[pre].all() and regular[post].all()
            dq = _delta(q, wd) if q_ok else np.nan
            sign = 1.0 if dp >= 0 else -1.0
            if soft is not None:
                reasons.append(f"soft transition over {soft[1] - soft[0]} cycles")
            else:
                members = [first] if len(group) == 1 else [c["cp"] for c in group]
                ks = []
                for c in members:
                    near = [x for x in range(max(c - s, 0), min(c + s, n - 1) + 1) if np.isfinite(s_p[x])]
                    same = [x for x in near if np.sign(k_p[x]) == sign]
                    if same:
                        ks.append(k_p[max(same, key=lambda x: s_p[x])])
                abrupt = float(np.sum(ks)) if ks else np.nan
                gradual = not np.isnan(abrupt) and abrupt * sign < cfg.min_abrupt_fraction * abs(dp)
                if wd["pre_fits"] and not _steady(p[pre], sigma, cfg):
                    reasons.append("unsteady pre-window")
                if gradual:
                    reasons.append("gradual or multi-step change")
                # switches during the settling wait / delayed post-window. Inside the transition only an
                # inrush-like (overshooting) settling is scanned: a monotonic soft rise has corners that
                # the straight-line fits cannot follow, and a non-overshooting delayed transition is
                # already flagged "unsettled transition (possible multiple steps)".
                scan_hi = min(max(post_start, resume) - 1, next_first - s - 1, n - 1)
                inrush = post_start > last + g and _overshoots(p[last + g : post_start], p[post], dp, sigma, cfg)
                for x2 in sorted(jumps(last + sep + 1, scan_hi)):
                    if x2 < post_start:
                        # inside an inrush settling P moves only against the event (decay); a split needs
                        # a same-direction switch that visibly moves P by >= min dP against the decay
                        x0 = x2 - int(gap[x2])
                        if inrush and np.sign(k_p[x2]) == sign and sign * (p[min(x2 + 1, n - 1)] - p[max(x0, 0)]) >= min_dp:
                            splits.append(x2)
                    else:  # beyond this event's post-window: verify as a candidate of its own
                        injected.append(x2)
                        new = [{"cp": x2, "alarm": x2, "dir": int(np.sign(k_p[x2])), "resume": x2 + 1, "cusum": -1}]
                        pos = bisect.bisect_left([grp[0]["cp"] for grp in queue], x2, lo=i + 1)
                        queue.insert(pos, new)
                if splits:
                    reasons.append("contains another switch during settling (split)")
                elif wd["post_fits"] and not wd["post_steady"]:
                    reasons.append("unsteady post-window")
                elif (wd["post_fits"] and not gradual and post_start > last + g
                      and not _overshoots(p[last + g : post_start], p[post], dp, sigma, cfg)):
                    reasons.append("unsettled transition (possible multiple steps)")
                if wd["post_fits"] and not wd["post_steady"] and splits:
                    reasons.append("unsteady post-window")
        if len(group) > 1:
            reasons.append(f"{len(group)} overlapping candidates merged")

        # jumps reported as events of their own (split off / injected) are not evidence for this one
        own_region = [x for x in region if all(abs(x - c) > sep for c in splits + injected)]
        if have and abs(dp) < min_dp:
            status = f"{REJECTED_PREFIX}: below minimum ΔP"
            splits = []
        elif have and k_known and not own_region and soft is None:
            status = f"{REJECTED_PREFIX}: gradual change"
            splits = []
        elif reasons:
            status = "Uncertain: " + "; ".join(reasons)
        else:
            status = VERIFIED

        for x2 in splits:  # split-off switches: signature from the jump itself
            row = _jump_row(x2, -1, SPLIT_STATUS)
            rows.append(row)
            dp -= row["dp_w"]
            dq = dq - row["dq_var"] if np.isfinite(dq) and np.isfinite(row["dq_var"]) else np.nan
            dirms = dirms - row["dirms_a"] if np.isfinite(row["dirms_a"]) else dirms
            n_split += 1

        if splits and abs(dp) < min_dp:  # nothing reportable remains once the split-off switches are removed
            status = f"{REJECTED_PREFIX}: below minimum ΔP (after split)"
        sign = np.sign(dp) if have and np.isfinite(dp) and dp != 0 else group[0]["dir"]
        rows.append(_row(change_cycle=first, cusum_change_cycle=cusum_first, last_change_cycle=last,
                         n_merged=len(group), time_s=t_of(first), event="ON" if sign > 0 else "OFF",
                         dp_w=dp, dq_var=dq, dirms_a=dirms, abrupt_dp_w=abrupt, pre_start=pre_start,
                         pre_end=pre_end, post_start=post_start, post_end=post_end, status=status))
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
