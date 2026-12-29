"""Stage 4: adaptive two-sided CUSUM change detection on the per-cycle active power P.

Algorithm
---------
1. Noise scale: sigma = 1.4826 * MAD(diff(P)) / sqrt(2). First differences remove the load level,
   and the median ignores the few large differences caused by switching events, so sigma estimates
   the cycle-to-cycle noise of P from the signal itself (no labels, no tuning on ground truth).
2. Drift k and threshold h are expressed in units of sigma with absolute floors in watts:
   k = max(k_sigma * sigma, k_floor_w), h = max(h_sigma * sigma, h_floor_w). The floors stop a very
   clean signal (sigma -> 0) from triggering on numerical noise or tiny load fluctuations.
3. Reference level: after each (re)start the detector looks for the first steady window of
   ref_cycles cycles. If the window at the restart point already has its spread within tolerance
   (no transient, at most slow drift) it is used at once. Otherwise (inrush/settling transient) the
   detector waits, up to max_settle_cycles, for the first fully steady window, else the first
   spread-only window, else the least-spread window; restarts without a fully steady reference are
   counted as unsteady restarts. The reference mu is then
   the running mean of all cycles since that window began (self-starting CUSUM, which follows very
   slow drift better than a frozen reference).
4. Two-sided sums: g+ = max(0, g+ + (P - mu) - k), g- = max(0, g- - (P - mu) - k).
   An alarm is raised when either sum exceeds h.
5. Change point = the cycle after the last cycle at which the triggering sum was zero (i.e. where it
   last left zero). After an alarm the detector restarts at alarm + 1 with a fresh reference.

Input power (round 5)
---------------------
P is the per-cycle active power of features.cycle_features, already corrected for the window-length
quantisation (P * N / N_mean); sigma, k, h and the candidates are therefore free of the +-P/N glitches
of alternating 499/500/501-sample windows, and sigma is the honest cycle-to-cycle noise (on large
bases it was previously inflated by these glitches). CUSUM only proposes candidates; whether a row
is reported, and with which status, is decided in events.verify_events (a candidate never becomes
an appliance by itself).

Early events (start of recording)
---------------------------------
If the recording does not start with a steady window (e.g. a switch in the first cycles), the first
steady reference starts at cycle s0 > 0. The same CUSUM is then run BACKWARD in time from that
reference over cycles s0-1 ... 0, so a switch between the start-of-recording level and the first
steady level is still detected (its change point is the earliest cycle at the reference level). At
most one backward change is reported; such events have no full pre-window and verification marks
them "Uncertain: near boundary". info["initial_reference_cycle"] = s0 is reported in the summary.
A change too small to reach h within those s0 cycles is not detected; that limit is stated in the
summary row rather than hidden.

First-cycle limit: features exist only for complete cycles (between two measured rising zero
crossings). A switch before the first rising zero crossing leaves no complete cycle at the old
level: there is no pre-event level and it cannot be detected (the recording simply starts at the new
level). A switch inside cycle 0 or 1 leaves a single cycle (cycle 0, possibly partial) as the only
pre-level, so its dP is unreliable (e.g. 170.5 W or 150 W measured for 300 W steps); it is reported as
"Uncertain: near boundary". At most one backward change is reported, so a second switch inside the
initial blind interval (e.g. switches in cycles 2 and 7) is merged into the reported one.

Settling waits after an alarm (documented limitation)
-----------------------------------------------------
Between an alarm and the next steady reference (at most max_settle_cycles) the detector does not
monitor. A backward pass is NOT run there, because the cycles are normally the inrush/settling
transient of the event just detected and would produce spurious candidates. A second switch inside
that wait is not seen by CUSUM. Each candidate therefore records resume_cycle, and verification
(events.py) scans every cycle from the change point up to resume_cycle with the trend-corrected jump
statistic, so no cycle is left unexamined: a switch found there either becomes the event's anchor
or is reported as a separate (split) event. The number of waiting cycles is returned as
info["settling_cycles_skipped"] and reported in the summary.

Output candidates are only CUSUM alarms; they are verified separately (events.py).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd

CANDIDATE_COLUMNS = ["change_cycle", "alarm_cycle", "direction", "backward", "resume_cycle"]


@dataclass(frozen=True)
class CusumConfig:
    k_sigma: float = 3.0  # drift: deviations within ~3 noise sigmas are treated as noise
    k_floor_w: float = 2.0  # drift floor: ignore sub-2 W wander on very clean signals
    h_sigma: float = 12.0  # threshold: ~12 sigma of accumulated excess gives a very low false-alarm rate
    h_floor_w: float = 10.0  # threshold floor: a 10 W step (k=2 W) still alarms within 2 cycles
    ref_cycles: int = 10  # steady cycles that start the reference; long enough that inrush tails have decayed
    max_settle_cycles: int = 60  # wait at most ~1 s (60 Hz) for a steady reference after a restart
    steady_tol_floor_w: float = 3.0  # reference window is steady if max-min P <= this floor ...
    steady_tol_sigma: float = 6.0  # ... or this many noise sigmas ...
    steady_tol_rel: float = 0.02  # ... or 2 % of the window's median power (whichever is largest)


def robust_sigma(x: np.ndarray) -> float:
    """Noise scale of a series from the MAD of its first differences (Gaussian-consistent)."""
    d = np.diff(np.asarray(x, dtype=float))
    if d.size == 0:
        return 0.0
    return float(1.4826 * np.median(np.abs(d - np.median(d))) / np.sqrt(2))


def steady_tolerance(level: float, sigma: float, floor_w: float, tol_sigma: float, tol_rel: float) -> float:
    """Allowed max-min spread of P in a window considered steady."""
    return max(floor_w, tol_sigma * sigma, tol_rel * abs(level))


def steady_windows(p: np.ndarray, width: int, sigma: float, floor_w: float, tol_sigma: float,
                   tol_rel: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(steady flag, max-min spread, spread-within-tolerance flag) for every window of `width` cycles.

    Index = window start.

    A window is steady when (a) its max-min spread is within steady_tolerance and (b) the medians of
    its two halves differ by at most a quarter of that tolerance, so a slowly decaying inrush tail or
    ramp that happens to fit inside the spread limit is not mistaken for a steady level.
    """
    p = np.asarray(p, dtype=float)
    if p.size < width:
        return np.zeros(0, dtype=bool), np.empty(0), np.zeros(0, dtype=bool)
    w = np.lib.stride_tricks.sliding_window_view(p, width)
    spread = np.ptp(w, axis=1)
    half = width // 2
    trend = np.abs(np.median(w[:, width - half :], axis=1) - np.median(w[:, :half], axis=1))
    tol = np.maximum.reduce([np.full(spread.size, floor_w), np.full(spread.size, tol_sigma * sigma),
                             tol_rel * np.abs(np.median(w, axis=1))])
    spread_ok = spread <= tol
    return spread_ok & (trend <= tol / 4), spread, spread_ok


def _reference_start(steady, spread, spread_ok, start, cfg) -> tuple[int | None, bool]:
    """Reference window start in [start, start + max_settle].

    If the window at `start` itself has its spread within tolerance (no transient in progress, at
    most slow drift), the reference starts there immediately, so the detector never skips cycles on a
    slow ramp (drift candidates are rejected as gradual in events.py). Otherwise a transient is in
    progress (e.g. inrush) and the preference is: (1) first fully steady window (spread and trend);
    (2) else the first spread-only window; (3) else the least-spread window.
    Returns (start, fully_steady).
    """
    last = min(start + cfg.max_settle_cycles, steady.size - 1)
    if start > last:
        return None, False
    if spread_ok[start]:
        return start, bool(steady[start])
    for flags, full in ((steady, True), (spread_ok, False)):
        ok = np.flatnonzero(flags[start : last + 1])
        if ok.size:
            return start + int(ok[0]), full
    return start + int(np.argmin(spread[start : last + 1])), False


def _backward_change(p: np.ndarray, s0: int, ref_cycles: int, k: float, h: float):
    """CUSUM run backward from the reference at s0 over cycles s0-1 ... 0.

    Returns (change_cycle, alarm_cycle, forward_direction) or None. change_cycle is the earliest
    cycle still at the reference level (= first cycle of the new level in forward time).
    """
    mu = float(p[s0 : s0 + ref_cycles].mean())
    g_pos = g_neg = 0.0
    zero_pos = zero_neg = s0
    for t in range(s0 - 1, -1, -1):
        x = p[t] - mu
        g_pos = max(0.0, g_pos + x - k)
        g_neg = max(0.0, g_neg - x - k)
        if g_pos == 0.0:
            zero_pos = t
        if g_neg == 0.0:
            zero_neg = t
        if g_pos > h:  # earlier level higher -> forward decrease
            return zero_pos, t, -1
        if g_neg > h:
            return zero_neg, t, 1
    return None


def detect_changes(p, config: CusumConfig | None = None) -> tuple[pd.DataFrame, dict]:
    """Run the adaptive two-sided CUSUM on per-cycle power p.

    Returns (candidates, info). candidates has CANDIDATE_COLUMNS: change_cycle (estimated change
    point), alarm_cycle (cycle at which h was exceeded), direction (+1 increase, -1 decrease, in
    forward time), backward (1 if found by the backward pass over the initial blind interval) and
    resume_cycle (first cycle of the reference used after this alarm; cycles alarm+1 .. resume-1 were
    a settling wait in which CUSUM did not run - events.py scans them with the jump statistic).
    The input is not modified.
    """
    cfg = config or CusumConfig()
    p = np.asarray(p, dtype=float)
    sigma = robust_sigma(p)
    k = max(cfg.k_sigma * sigma, cfg.k_floor_w)
    h = max(cfg.h_sigma * sigma, cfg.h_floor_w)
    steady, spread, spread_ok = steady_windows(p, cfg.ref_cycles, sigma, cfg.steady_tol_floor_w, cfg.steady_tol_sigma,
                                    cfg.steady_tol_rel)

    rows, unsteady_restarts, start, skipped, initial_ref, pending = [], 0, 0, 0, None, None
    while True:
        s, found = _reference_start(steady, spread, spread_ok, start, cfg)
        if pending is not None:  # where monitoring resumed after the previous alarm
            rows[pending][4] = p.size if s is None else s
        if s is None:
            break
        unsteady_restarts += not found
        if initial_ref is None:
            initial_ref = s
            back = _backward_change(p, s, cfg.ref_cycles, k, h) if s > 0 else None
            if back is not None:
                rows.append([*back, 1, back[0] + 1])
        else:
            skipped += s - start
        total, count = float(p[s : s + cfg.ref_cycles].sum()), cfg.ref_cycles
        g_pos = g_neg = 0.0
        zero_pos = zero_neg = s + cfg.ref_cycles - 1
        alarm = None
        for t in range(s + cfg.ref_cycles, p.size):
            x = p[t] - total / count
            g_pos = max(0.0, g_pos + x - k)
            g_neg = max(0.0, g_neg - x - k)
            if g_pos == 0.0:
                zero_pos = t
            if g_neg == 0.0:
                zero_neg = t
            if g_pos > h:
                alarm, direction, change = t, 1, zero_pos + 1
                break
            if g_neg > h:
                alarm, direction, change = t, -1, zero_neg + 1
                break
            total += p[t]
            count += 1
        if alarm is None:
            break
        rows.append([change, alarm, direction, 0, p.size])
        pending = len(rows) - 1
        start = alarm + 1

    candidates = pd.DataFrame(rows, columns=CANDIDATE_COLUMNS, dtype=int)
    info = {
        "sigma_w": sigma,
        "k_w": k,
        "h_w": h,
        "n_candidates": len(rows),
        "n_unsteady_restarts": int(unsteady_restarts),
        "initial_reference_cycle": initial_ref,
        "settling_cycles_skipped": int(skipped),
        "config": asdict(cfg),
    }
    return candidates, info
