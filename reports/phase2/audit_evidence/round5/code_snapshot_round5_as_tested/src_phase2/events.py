"""Stages 5-6 and 8: steady-state verification, differential signatures, ON/OFF events.

Event evidence
--------------
CUSUM candidates only mark WHERE to look. The evidence for a switch is a significant sudden jump of the
per-cycle active power P: the trend-corrected jump statistic K of jumps.py (straight-line fits to
fit_cycles cycles on each side of a 1..max_jump_gap-cycle transition; linear drift or ramps give K = 0,
a step gives K = its size; curvature of inrush decays is gated; a local break test rejects smooth
shapes). A jump is significant when its significance S >= min ΔP = max(min_delta_p_w,
min_delta_sigma * sigma) and S >= min_delta_sigma * local noise sigma (local_sigma: robust scatter of
the second differences within +-30 cycles, so a noisier stretch needs a larger jump) and, since
round 5, S >= WANDER_MARGIN (1.33) * (min_delta_sigma / 2.12) * local_k_sd (robust scatter of K itself
within +-30 cycles, excluding +-7 cycles around the jump; in white noise sd(K) = 2.12 sigma, so the
rule is inactive there, while slow load wander gives K heavy tails and a jump must stand out from
that scatter). Every quantity (CUSUM, sigma, candidates, K, windowed ΔP) uses the P of
features.cycle_features, which is corrected for the +-1-sample quantisation of the zero-crossing
windows (P * N / N_mean, see features.py; alternating 499/500/501-sample windows otherwise create
+-P/N step-like glitches, about +-4 W at 2 kW). A "phantom" jump (jumps.phantom_jumps) is ignored: a jump on a flat stretch whose fit windows contain
other switches, with no level change across its own transition. Rules:
- Every significant jump found in a candidate's transition region produces an event row. Rejecting a
  candidate can never delete a jump; "Rejected" is used only when the region holds no significant jump.
  Significant jumps between a candidate's region and the next candidate (e.g. a switch during a steep
  ramp, where CUSUM stays in alarm) are verified as candidates of their own (cusum_change_cycle = -1);
  if such a jump has no steady level change on both sides it is a noise glitch:
  "Rejected: below minimum ΔP (jump without CUSUM alarm, steady level unchanged)".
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
The first jump of the group is the onset. Its timestamp is the CUSUM change point if that lies
within one cycle of the jump's transition span and within jump_search_cycles of the jump (from
max(first transition cycle - 1, jump - jump_search_cycles) to jump + 1; CUSUM marks the first
deviating cycle, and either estimate can be one cycle off where the partial cycle is absorbed into a
level), else the jump cycle. Round 5: a CUSUM point before the jump's transition is no longer used
(with the honest noise estimate CUSUM's backward change point can lie 2 cycles before a sharp step
on a noisy or drifting background); the jump cycle is kept as fallback because the transition
width of a small noisy jump is itself uncertain. If a CUSUM change point
has a significant jump of its own that non-maximum suppression merged into a larger jump less than
fit_cycles + 1 cycles later (two inseparable switches), the onset starts at that earlier jump.
Timestamp = start_sample of the anchor cycle / sampling rate.

ΔP of the first jump (sign convention: post - pre, so ON events have dP > 0)
----------------------------------------------------------------------------
D_s = median(post) - median(pre) - (sum of K of the later jumps of the same event) is the settled
steady-state change attributable to the onset. It is used as ΔP only when it can be trusted: the
pre-window is steady; there is no significant background slope (bias = slope * distance between the
window centres, the slope measured on up to slope_cycles = 30 cycles before the pre-window, not
crossing an earlier jump; significant when |bias| > max(steady_tol_floor_w, 3 standard errors of the
slope estimate from the local noise); then "background ramp" is added and the slope-free K is used,
unless K overshoots D_s + |bias| + tolerance, i.e. is the jump to an inrush peak); D_s has the sign of
K, |D_s| >= min ΔP, and either the post-window is steady or |K| > |D_s| (a transient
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
found immediately after the jump (no delayed settling, so no inrush); no significant background
slope; the post-window level sustained over the next window_cycles cycles (within the tolerance below
plus the background slope; else "post-switch level not sustained", e.g. an inrush plateau before a
motor run-up decay); and agreement between K and the windowed change within the measurement
tolerance |K - D_s| <= max(steady_tol_floor_w, max_jump_mismatch_fraction * |D_s|) = max(3 W, 10 %)
(not scaled by the noise sigma, so noise cannot widen it; the 10 % allows for the few-percent load
fluctuation of real loads in the first cycles, which a 4-cycle line fit sees and a 10-cycle median
does not). A larger difference is "transient after switch" (|K| > |D_s|), "ΔP magnitude uncertain"
(within 6 noise sigmas) or "gradual or multi-step change".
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
noise only (max(steady_tol_floor_w, steady_tol_sigma * sigma, steady_tol_sigma * local noise sigma of
the windows tested, the larger of the two sides)), not from the base load, so a soft start is judged
the same way on any base load (levels are tested on the length-corrected P). A rise of exactly
max_rise_cycles is accepted. The rise may span later
CUSUM candidates of the same rise (CUSUM re-alarms during a long rise); they are then "within
transition". Significant jumps inside the rise that are below soft_jump_fraction (25 %) of its change
are its scatter ("N small jump(s) within the rise" is added). A change between stable levels in fewer
than min_soft_rise_cycles (6) cycles is not soft but "possible multiple switches within the
transition". Direction is the sign of the level change. Otherwise: "Rejected: gradual change" (or
"below minimum ΔP").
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

Round 5 rules
-------------
- Cancelling pairs (F1): a jump whose return edge starts within fit_cycles + 1 cycles (inside its
  own post fit window), passes back over half of the jump within max_jump_gap cycles, after P really
  reached the switched level (excursion >= max(min ΔP, |K| / 2)), with steady levels on both sides and
  a net change within max(3 W, 10 % |K|) (all on P with the pre-event background slope removed), is
  one row: "Uncertain: possible cancelling ON/OFF pair (not an appliance signature; ΔP = net change)
  (excursion about X W)". ΔP, ΔQ and ΔIrms are the net windowed changes (about 0); the Event column
  is the sign of the net change (ON for net = 0 when the first edge was ON); never Verified. The
  excursion and the first edge's K (abrupt_dp_w) are kept for traceability.
- Close opposite switches that do not cancel (e.g. -480 W then +770 W 3-4 cycles later): when the
  return edge is a sharp switch (the new level reached within max_jump_gap cycles of its start, no
  delayed settling), two rows "Uncertain: closely spaced opposite switches (first ΔP from its jump,
  second ΔP = net change minus the first)", so the second switch is not lost.
- Verified accuracy (F3): (a) the guard cycles between the pre-window and the transition must be at
  the pre level and those after it at the post level (max(3 W, 6 sigma, 5 % of the change)), and a
  single switch leaves at most one transition cycle more than 5 % of the change away from both levels;
  else "possible multiple switches within the transition"; (b) slow load wander: if twice the
  wander uncertainty of the windowed change (sqrt(2) * RMS of 5-cycle block medians about a line before
  the event) exceeds the tolerance, "measurement scatter too large for the tolerance (noise or load
  wander)"; (c) the ramp bias is measured over the full slope window and its most recent half (a ramp
  that began inside the window), and a real (3 SE) bias that together with 2 x the windowed-median
  noise exceeds the tolerance gives "background ramp" even below the 3 W floor.
- Soft transitions (F2) are judged drift-aware: level stability and steadiness are tested on the
  residuals about a local line (a slow drift of up to 10 % of the change per stable window is
  allowed), the tolerance includes 4 x the measured wander, the flank slopes are measured over the
  stable_cycles windows, and a soft change smaller than 6 x the wander is not listed.
- CUSUM clusters (F5): the jump search starts at the first candidate of a cluster; every significant
  jump before the kept candidate is verified as its own candidate, and a cluster without jumps tries
  each of its candidates as a soft start.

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
  "Uncertain: possible multiple switches within the transition" (also when another significant jump
  was merged into this one by non-maximum suppression), "Uncertain: level change below
  minimum ΔP (spike, cancelling switches, or a jump at the noise limit)", "Uncertain: background ramp",
  "Uncertain: ΔP magnitude uncertain (...)", "Uncertain: post-switch level not sustained (...)",
  "Uncertain: measurement scatter too large for the tolerance (noise or load wander)" (round 5),
  "Uncertain: possible cancelling ON/OFF pair (not an appliance signature; ΔP = net change)
  (excursion about X W)" (round 5), "Uncertain: closely spaced opposite switches (...)" (round 5).
- "Rejected: below minimum ΔP (jump without CUSUM alarm, steady level unchanged)".
- "Verified": none of the above.

Accepted limitations (never Verified; listed as Uncertain whenever a significant jump exists)
------------------------------------------------------------------------------------------------
- Switches fewer than fit_cycles + 1 (5) cycles apart are one row: the larger jump suppresses the
  other. The row is Uncertain with a multiple-switch flag (or K disagrees with the windowed change),
  its ΔP is the settled net change or K, and the merged switch has no row of its own. 5-10 cycles
  apart both are listed, Uncertain. Two switches that cancel (+D then -D, or -D then +D) with the
  return edge inside the first jump's post fit window (about 3-4 cycles; at 5 cycles it depends on
  where in the cycle the switches fall) are one "possible cancelling ON/OFF pair" row; same-direction
  switches 2-4 cycles apart are one row with their summed ΔP and a multiple-switch flag (two 2 cycles
  apart look like one switch with a 2-cycle transition and are flagged only when both transition
  cycles are more than 5 % of the change from both levels).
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
- A 10 W soft start over 0.4-0.5 s can be lost in noise (it rises less than 0.5 W per cycle), and so
  can a 20 W soft start on a large (>= 800 W), noisy base.
- Soft starts under slow load wander (round 5 measurements, auditor grid): white noise 135/135
  detected; 0.1 % rms wander 71/90 (79 %); 0.4 % rms wander 64/135 (47 %; 30 W: 0-27 %, 150 W:
  40-60 %, 600 W: 80-87 %). A missed soft start under wander has either no row or a row a few cycles
  early; none is reported in the wrong direction or Verified. The safest behaviour was chosen: wider
  acceptance produced rows from wander alone.
- Under slow load wander, jumps that do not stand out from the local scatter of K are not
  reported (they are indistinguishable from the wander); a real switch of that size is then missed.
- S-curve soft starts are timestamped at the first cycle that leaves the old level, which can be
  late by about 1/6 of the rise.
- On steep ramps (>= 0.75 W/cycle) the timestamp of a switch can be up to about 3 cycles early, and a
  15 W switch on such a ramp over a large base can be lost (below the local noise significance).
- Small significant jumps inside a soft rise are taken as its scatter (no rows of their own).
- Smooth oscillations starting from or returning to a flat baseline have slope kinks that can give
  an Uncertain row at the kink.
- Below min ΔP (8 noise sigmas) a switch is not detected.
"""

from __future__ import annotations

import bisect
from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd

from .cusum import steady_tolerance, steady_windows
from .jumps import jump_at, jump_statistics, local_jump_at, phantom_jumps, significant_jumps

VERIFIED = "Verified"
REJECTED_PREFIX = "Rejected"
SPLIT_STATUS = "Uncertain: switch inside transition of previous candidate"
ABSORBED_STATUS = "Rejected: gradual change (within transition of adjacent candidate)"
CLOSE_STATUS = "Uncertain: closely spaced switches (ΔP from jump)"
CLOSE_OPPOSITE_STATUS = ("Uncertain: closely spaced opposite switches (first ΔP from its jump, second ΔP = net change"
                         " minus the first)")
TRANSIENT_REASON = "transient after switch (inrush or another switch; ΔP = settled change)"
MULTI_STEP_REASON = "gradual or multi-step change"
FROM_JUMP_REASON = "ΔP from jump"
CANCEL_REASON = "possible cancelling ON/OFF pair (not an appliance signature; ΔP = net change)"
RETURN_REASON = "level change below minimum ΔP (spike, cancelling switches, or a jump at the noise limit)"
MULTI_IN_TRANSITION_REASON = "possible multiple switches within the transition"
RAMP_REASON = "background ramp"
UNCERTAIN_MAGNITUDE_REASON = "measurement scatter too large for the tolerance (noise or load wander)"
UNSUSTAINED_REASON = "post-switch level not sustained (inrush plateau or continuing change)"
MAGNITUDE_REASON = "ΔP magnitude uncertain (jump and settled change differ beyond 3 W / 10 %)"
NOISE_JUMP_STATUS = "Rejected: below minimum ΔP (jump without CUSUM alarm, steady level unchanged)"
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
    soft_jump_fraction: float = 0.25  # jumps inside a soft rise below 25 % of its change are its scatter
    min_soft_rise_cycles: int = 6  # shorter changes between stable levels are fast multi-cycle steps, not soft
    max_rise_cycles: int = 30  # soft transitions must complete within 0.5 s (activation), drift takes seconds
    max_soft_slope_fraction: float = 0.25  # flank slopes may explain at most 25 % of a soft transition's dP
    stable_cycles: int = 60  # a soft transition's levels must be stable for 1 s (60 Hz) on both sides
    slope_cycles: int = 30  # background slope before an event: measured on up to 30 cycles (0.5 s)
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


def _noise_steady(p_win: np.ndarray, tol: float, dp: float = 0.0) -> bool:
    """Steady with an absolute tolerance: spread <= tol and no trend between the window halves.

    With dp (the soft change being tested) the window is judged about its own straight line: the
    residual spread <= tol and the half-median trend <= max(tol / 4, SOFT_LEVEL_DRIFT * |dp|), so a
    slow wander much smaller than the change does not count as unsteady."""
    if p_win.size < 2:
        return False
    h = p_win.size // 2
    trend = abs(np.median(p_win[p_win.size - h :]) - np.median(p_win[:h]))
    if not dp:
        return bool(np.ptp(p_win) <= tol and trend <= tol / 4)
    xw = np.arange(p_win.size, dtype=float)
    resid = p_win - np.polyval(np.polyfit(xw, p_win, 1), xw)
    return bool(np.ptp(resid) <= tol and trend <= max(tol / 4, SOFT_LEVEL_DRIFT * abs(dp)))


def _stable_level(p: np.ndarray, start: int, stop: int, tol: float, w: int, dp: float = 0.0) -> bool:
    """[start, stop) is one stable level, judged about a straight line (drift-aware): every w-cycle block
    spreads <= tol about its own trend; the block medians scatter about their line by <= tol / 2 (an
    oscillation or a return towards another level does not follow a line) and the line itself moves
    over the stretch, each by <= max(tol / 2, SOFT_LEVEL_DRIFT * |dP|): slow background wander and
    drift much smaller than the change are allowed; wander or drift comparable to it is not a stable
    level."""
    if start < 0 or stop > p.size or stop - start < w:
        return False
    blocks = [p[j : j + w] for j in range(start, stop - w + 1, w)]
    xb = np.arange(w, dtype=float)
    for blk in blocks:
        if np.ptp(blk - np.polyval(np.polyfit(xb, blk, 1), xb)) > tol:
            return False
    med = np.array([np.median(blk) for blk in blocks])
    if med.size < 2:
        return True
    xm = np.arange(med.size, dtype=float)
    coef = np.polyfit(xm, med, 1)
    resid = med - np.polyval(coef, xm)
    lim = max(tol / 2, SOFT_LEVEL_DRIFT * abs(dp))
    return bool(np.ptp(resid) <= lim and abs(coef[0]) * (med.size - 1) <= lim)


SOFT_WANDER_TOL = 4.0  # soft-start level tolerance covers 4 x the measured block-median wander
SOFT_WANDER_FACTOR = 6.0  # a soft change must exceed 6 x the measured wander
SOFT_LEVEL_DRIFT = 0.1  # a stable level may drift by up to 10 % of the change over its 1 s

LOCAL_NOISE_HALF = 30  # cycles on each side used for the local noise estimate (about 0.5 s at 60 Hz)
LOCAL_NOISE_TRIM = 0.8  # keep the 80 % smallest residuals (switches add a few large second differences)
LOCAL_NOISE_WHITE = 1.46  # value of the statistic for unit-variance white noise (61 cycles; simulated)


def local_sigma(p: np.ndarray, lo: int, hi: int) -> float:
    """Robust per-cycle noise of P measured on cycles [lo, hi) (W; NaN if fewer than 12 cycles).

    Statistic: the second differences of P minus their running median over 5 values (this removes
    linear ramps, smooth soft rises and smooth curvature such as inrush decays, so only the
    cycle-to-cycle scatter remains); the RMS of the smallest LOCAL_NOISE_TRIM share of them (a switch
    adds a few large values, which are dropped), divided by its white-noise value. Unlike the global
    sigma (MAD of first differences), it also measures non-Gaussian scatter such as the alternating
    +-0.2 % cycle-length jitter of the per-cycle power on large loads, which the MAD can miss.
    """
    lo, hi = max(lo, 0), min(hi, p.size)
    if hi - lo < 12:
        return float("nan")
    y = p[lo:hi]
    d2 = y[2:] - 2 * y[1:-1] + y[:-2]
    med = np.median(np.lib.stride_tricks.sliding_window_view(np.pad(d2, 2, mode="edge"), 5), axis=1)
    a = np.sort(np.abs(d2 - med))[: int(np.ceil(LOCAL_NOISE_TRIM * d2.size))]
    return float(np.sqrt(np.mean(a**2)) / LOCAL_NOISE_WHITE)


K_WHITE_RATIO = 2.12  # sd of the jump statistic K in white noise, in noise sigmas (simulated, fit 4, gap 1-3)
WANDER_RATIO = 1.25  # K scatter above 1.25 x its white-noise value (global sigma) means correlated wander
WANDER_MARGIN = 1.33  # significance margin under wander (5 K-sd instead of 3.8)


def local_k_sd(k: np.ndarray, x: int, half: int, guard: int) -> float:
    """Robust sd (1.4826 * MAD) of the jump statistic K on cycles x - half .. x + half, without the
    cycles within guard of x (the jump's own side lobes); NaN if fewer than 20 values.

    In white noise this is K_WHITE_RATIO * sigma, so S >= min_delta_sigma / K_WHITE_RATIO * k_sd is
    the same 8-sigma rule; slow base-load wander (a correlated, random-walk-like change of P) raises
    the scatter of K but hardly the cycle-to-cycle sigma, so this keeps wander from passing as
    switches."""
    idx = np.r_[max(x - half, 0) : max(x - guard, 0), min(x + guard + 1, k.size) : min(x + half + 1, k.size)]
    v = k[idx]
    v = v[np.isfinite(v)]
    if v.size < 20:
        return float("nan")
    return float(1.4826 * np.median(np.abs(v - np.median(v))))


def wander_sd(p: np.ndarray, lo: int, hi: int, block: int = 5) -> float:
    """RMS residual of the block medians of P on [lo, hi) about their least-squares line (W); NaN if
    fewer than 4 blocks. Slow base-load wander moves block medians; white noise hardly does."""
    lo = max(lo, 0)
    nb = (hi - lo) // block
    if nb < 4:
        return float("nan")
    med = np.median(p[hi - nb * block : hi].reshape(nb, block), axis=1)
    x = np.arange(nb, dtype=float)
    coef = np.polyfit(x, med, 1)
    return float(np.sqrt(np.sum((med - np.polyval(coef, x)) ** 2) / max(nb - 2, 1)))


def _slope_se(n: int) -> float:
    """Standard error of _slope on n cycles of unit white noise (difference of two medians of n/2
    values, sd 1.2533 / sqrt(n/2) each, over a distance of n/2 cycles)."""
    h = max(n // 2, 1)
    return float(np.sqrt(2.0) * 1.2533 / np.sqrt(h) / h)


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


def _soft_transition(p, first, alarm, hi_bound, sigma, min_dp, cfg, stable_bound=None) -> tuple[int, int] | None:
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
    # local noise on each side (the per-cycle scatter grows with the level): the larger one applies
    s_loc = np.nanmax([local_sigma(p, first - st - w, first), local_sigma(p, alarm, min(alarm + r + st + w, hi_bound)),
                       0.0])
    tol = max(cfg.steady_tol_floor_w, cfg.steady_tol_sigma * sigma,
              cfg.steady_tol_sigma * s_loc if np.isfinite(s_loc) else 0.0)
    # slow base-load wander (block medians scattering about a straight line, measured on the 1 s before
    # the change and on the 1 s after the longest possible rise): the level tolerance also covers it,
    # and the change must stand clearly above it (|dP| >= SOFT_WANDER_FACTOR * wander, checked below)
    wander = np.nanmax([wander_sd(p, first - st, first), wander_sd(p, alarm + r, min(alarm + r + st, hi_bound)), 0.0])
    tol = max(tol, SOFT_WANDER_TOL * wander)
    # latest steady window ending at or before the alarm (on base-load wander the CUSUM change point can
    # lie well before the rise; the walk-back below still finds where the rise began)
    a0 = next((a for a in range(max(alarm, first), max(first - r, w) - 1, -1) if _noise_steady(p[a - w : a], tol)), None)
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
    # left the old level towards the new one / not yet at the new level (direction-aware: wander away
    # from the new level before the rise is not part of the rise)
    away0 = seg[np.sign(dp) * (p[seg] - lvl0) > tol / 2]
    away1 = seg[np.sign(dp) * (lvl1 - p[seg]) > tol / 2]
    if away0.size == 0 or away1.size == 0:
        return None
    a, b = int(away0[0]), int(away1[-1]) + 1
    sign, thr = np.sign(dp), min(max(3.0 * sigma, 0.01 * abs(dp)), tol / 2)
    while a - 1 > w and sign * (p[a - 1] - lvl0) > thr:  # walk back to where the rise measurably began
        a -= 1
    while b < n - w and sign * (lvl1 - p[b]) > thr:  # ... and forward to where it measurably ended
        b += 1
    frac = sign * (p[a:b] - lvl0) / abs(dp) if b > a else np.zeros(0)
    i25, i75 = (np.argmax(frac >= 0.25), np.argmax(frac >= 0.75)) if frac.size else (0, 0)
    if frac.size and frac.max() >= 0.75 and i75 > i25:  # noise hides the first cycles of a slow rise:
        a = max(min(a, int(round(a + i25 - (i75 - i25) / 2))), w)  # extrapolate the 25-75 % line to the old level
    if not (w <= a < b <= min(hi_bound, n) - w) or b - a > r + 2:  # + the partial cycle at each end
        return None
    pre, post = p[a - w : a], p[b : b + w]
    if not (_noise_steady(pre, tol, dp) and _noise_steady(post, tol, dp)):
        return None
    lvl0, lvl1 = float(np.median(pre)), float(np.median(post))
    dp = lvl1 - lvl0
    # background slope on each side: from the 1 s line fit when available (a 10-cycle window's slope is
    # dominated by wander), else from the 10-cycle window
    drift = max(abs(_long_slope(p, a - st, a, pre)), abs(_long_slope(p, b, b + st, post))) * (b - a + w)
    if abs(dp) < min_dp or drift > cfg.max_soft_slope_fraction * abs(dp):
        return None
    stable_bound = hi_bound if stable_bound is None else max(stable_bound, hi_bound)
    if b + st > min(stable_bound, n) or not (_stable_level(p, a - st, a, tol, w, dp) and _stable_level(p, b, b + st, tol, w, dp)):
        return None
    wander = np.nanmax([wander_sd(p, a - st, a), wander_sd(p, b, b + st), 0.0])
    if abs(dp) < SOFT_WANDER_FACTOR * wander:
        return None  # not clearly above the base-load wander
    crossed = np.flatnonzero(np.sign(dp) * (p[a:b] - (lvl0 + lvl1) / 2) >= -1e-9 * abs(dp))  # (rounding)
    if crossed.size == 0 or not 0.25 <= (crossed[0] + 0.5) / (b - a) <= 0.75:
        return None
    seg = np.sign(dp) * (p[a - 1 : b + 1] - lvl0) / abs(dp)  # 0 at the old level, 1 at the new one
    t10, t50, t90 = (_first_crossing(seg, lv) for lv in (0.1, 0.5, 0.9))
    if None in (t10, t50, t90) or not (t50 - t10 > 0 and t90 - t50 > 0):
        return None
    if not 1 / cfg.max_soft_asymmetry <= (t90 - t50) / (t50 - t10) <= cfg.max_soft_asymmetry:
        return None  # first-order (exponential) shape: fast start, long tail (or its mirror image)
    return a, b


def _long_slope(p, start, stop, fallback) -> float:
    """Least-squares slope (W per cycle) of P on [start, stop), or of the fallback window."""
    if start >= 0 and stop <= p.size and stop - start >= 20:
        return float(np.polyfit(np.arange(stop - start, dtype=float), p[start:stop], 1)[0])
    return _slope(fallback)


def _first_crossing(y, level) -> float | None:
    """Interpolated index where y first reaches level, or None."""
    k = np.flatnonzero(y >= level - 1e-9)  # (rounding: a level reached exactly counts)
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
    pj = p  # features.p_w is already length-corrected (features.length_corrected_power)
    k_p, s_p, gap = jump_statistics(pj, cfg.fit_cycles, cfg.max_jump_gap, sigma, cfg.curvature_gate)
    exclude = phantom_jumps(pj, k_p, s_p, gap, min_dp, cfg.fit_cycles)
    for x in np.flatnonzero(np.isfinite(s_p) & (s_p >= min_dp)):  # must also clear the local noise
        s_loc = local_sigma(pj, x - LOCAL_NOISE_HALF, x + LOCAL_NOISE_HALF + 1)
        if np.isfinite(s_loc) and s_p[x] < cfg.min_delta_sigma * s_loc:
            exclude[x] = True
        k_sd = local_k_sd(k_p, x, LOCAL_NOISE_HALF, sep)
        if np.isfinite(k_sd):
            # K scatters more than the cycle-to-cycle noise explains: correlated base-load wander, whose
            # K has heavier tails than white noise (simulated: 0.4 % of S >= 3.8 K-sd instead of
            # 0.03 %); the margin restores the white-noise false-alarm rate
            white = K_WHITE_RATIO * sigma
            margin = WANDER_MARGIN if k_sd > WANDER_RATIO * white else WANDER_MARGIN
            if s_p[x] < margin * cfg.min_delta_sigma / K_WHITE_RATIO * k_sd:
                exclude[x] = True  # not significant against the local scatter of K itself (slow wander)
    sig_cycles = [int(x) for x in np.flatnonzero(np.isfinite(s_p) & (s_p >= min_dp)) if not exclude[x]]
    claimed: list[int] = []  # jumps already reported (their side lobes must not be reported again)

    def t_of(c):
        return float(starts[min(max(c, 0), n - 1)] / sampling_rate)

    def jumps(lo, hi):
        return [x for x in significant_jumps(k_p, s_p, lo, hi, min_dp, nms, exclude)
                if all(abs(x - y) > nms for y in claimed)]

    def inject(xs):
        """Jumps after a group's region (CUSUM pause, or between candidates): each its own candidate."""
        for x2 in xs:
            new = [{"cp": x2, "alarm": x2, "dir": int(np.sign(k_p[x2])), "resume": x2 + 1, "cusum": -1, "jump": True}]
            queue.insert(bisect.bisect_left([grp[0]["cp"] for grp in queue], x2, lo=i + 1), new)

    def q_ok_at(x):
        gx = int(gap[x])
        return q_reliable and regular[max(x - gx + 1 - cfg.fit_cycles, 0) : x + 1 + cfg.fit_cycles].all()

    def fit_clean(x):
        """K at x is reliable when it agrees with the local jump R (no other change inside its fit windows)."""
        r = local_jump_at(pj, x, int(gap[x]), cfg.fit_cycles)
        tol = max(cfg.steady_tol_floor_w, cfg.steady_tol_sigma * sigma, cfg.max_jump_mismatch_fraction * abs(r))
        return not np.isfinite(r) or abs(k_p[x] - r) <= tol

    def jump_signature(x):
        """(dP, dQ, dIrms) of the jump at x: K of P, Q and Irms; the local jump R where K is contaminated."""
        gx, f = int(gap[x]), cfg.fit_cycles
        measure = jump_at if fit_clean(x) else local_jump_at
        dq = measure(q, x, gx, f) if q_ok_at(x) else np.nan
        dp = float(k_p[x]) if measure is jump_at else measure(pj, x, gx, f)
        return dp, dq, measure(irms, x, gx, f)

    def jump_q(x):
        return jump_signature(x)[1]

    def jump_irms(x):
        return jump_signature(x)[2]

    def several_in_transition(x):
        """A single switch leaves at most one cycle between the old and new level (its partial cycle);
        two or more transition cycles clearly between the levels (by more than 5 % of the change and the
        noise tolerance) mean more than one switch."""
        gx = int(gap[x])
        if gx < 2 or x - gx < 0 or x + 1 >= n:
            return False
        lo_lvl, hi_lvl = pj[x - gx], pj[x + 1]  # the cycles just before and after the transition
        margin = max(0.05 * abs(hi_lvl - lo_lvl), cfg.steady_tol_floor_w, cfg.steady_tol_sigma * sigma)
        tr = pj[x - gx + 1 : x + 1]
        between = (np.minimum(lo_lvl, hi_lvl) + margin < tr) & (tr < np.maximum(lo_lvl, hi_lvl) - margin)
        return int(np.sum(between)) >= 2

    def second_step(x, d_s):
        """A second sharp step within fit_cycles + 1 cycles after the jump at x, in the same direction
        (a pause, then a cycle-to-cycle change larger than 15 % of the settled change, the noise
        tolerance and twice the previous change): two switches closer than the fit windows, which the
        jump statistic cannot separate. An exponential approach has decreasing changes instead."""
        d = np.diff(pj[x : min(x + nms + 3, n)])  # d[j] = P[x + j + 1] - P[x + j]
        margin = max(0.15 * abs(d_s), cfg.steady_tol_floor_w, cfg.steady_tol_sigma * sigma)
        sgn = np.sign(d_s)
        return any(sgn * d[j] > margin and sgn * d[j] > 2 * abs(d[j - 1]) for j in range(2, d.size))

    def guard_levels_ok(x, wd, d_s):
        """The guard cycles between the pre-window and the jump's transition are at the pre level, and
        the guard_cycles cycles after it at the post level, within max(steady_tol_floor_w,
        steady_tol_sigma * (local) sigma, 5 % of the change): otherwise another (smaller) change lies
        between a window and the jump, e.g. two switches 3 cycles apart where noise hides the first."""
        x0 = x - int(gap[x]) + 1
        s_l = local_sigma(p, x - LOCAL_NOISE_HALF, x + LOCAL_NOISE_HALF + 1)
        tol_g = max(cfg.steady_tol_floor_w, cfg.steady_tol_sigma * max(sigma, s_l if np.isfinite(s_l) else 0.0),
                    0.05 * abs(d_s))
        pre_lvl = np.median(p[wd["pre_start"] : wd["pre_end"]])
        post_lvl = np.median(p[wd["post_start"] : wd["post_end"]])
        before = p[wd["pre_end"] : max(x0, wd["pre_end"])]
        # (after a delayed post-window, i.e. settling or inrush, the post side is judged by the
        # transient rules instead)
        after = p[x + 1 : min(wd["post_start"], x + 1 + cfg.guard_cycles)] if wd["post_start"] <= x + 1 + cfg.guard_cycles \
            else p[0:0]
        return bool(np.all(np.abs(before - pre_lvl) <= tol_g) and np.all(np.abs(after - post_lvl) <= tol_g))

    p_all = p

    def cancelling_pair(x, anchor, limit):
        """(return cycle, windows, net dP, K) if the jump at x is undone inside its own post fit window.

        After the transition of x, a return edge must start within fit_cycles cycles (inside the fit
        window of x, so the two edges cannot be measured separately) and bring P back past half of the
        jump within max_jump_gap cycles, P must reach at least max(min_dp, |K| / 2) from the old level
        in between (the excursion), both levels must be steady, and the net windowed change must be
        within the measurement tolerance max(steady_tol_floor_w, max_jump_mismatch_fraction * |K|).
        All level comparisons use P with the background slope before the event removed (round 5). A pair that does not cancel (e.g. +200 then -60 W) is not a match.

        A pair that passes half of the jump but does not cancel (e.g. -480 then +770 W) is returned
        with cancels=False when its return edge is a sharp switch: P reaches the new level within
        max_jump_gap cycles of the return start (an inrush or run-up decays over many cycles instead).
        The caller then reports two rows, so the second switch is not lost inside the first's window.
        Returns (return cycle, windows, net dP, K, return start, cancels) or None."""
        k1 = float(jump_signature(x)[0])
        sgn = np.sign(k1)
        if not np.isfinite(k1) or abs(k1) < min_dp:
            return None
        p = p_raw = p_all
        wd0 = _windows(p, anchor, anchor, limit, sigma, cfg)
        if not (wd0["have"] and wd0["pre_fits"]):
            return None
        # levels are compared after removing the background slope measured before the event (up to
        # slope_cycles cycles, not crossing an earlier jump): on a ramp the raw pre-window median lags
        # the level at the switch, and a single step on a ramp would otherwise look like a return
        s_lo = max(wd0["pre_end"] - cfg.slope_cycles, 0)
        s_lo = max([s_lo] + [y + 2 for y in sig_cycles if s_lo <= y < wd0["pre_end"]])
        slope = _slope(p[s_lo : wd0["pre_end"]]) if wd0["pre_end"] - s_lo >= w else 0.0
        slope = slope if np.isfinite(slope) else 0.0
        p = p - slope * (np.arange(n) - x)  # local detrend (this closure only)
        lvl0 = float(np.median(p[wd0["pre_start"] : wd0["pre_end"]]))
        # the return edge must start within fit_cycles + 1 cycles of the onset (x + 1 .. x + fit + 1): it
        # leaves the new level there (below 90 % of the jump) and is back past half within max_jump_gap
        start = next((c for c in range(x + 1, min(x + nms + 2, n)) if sgn * (p[c] - lvl0) < 0.9 * abs(k1)), None)
        if start is None:
            return None
        ret = next((c for c in range(start, min(start + cfg.max_jump_gap, n)) if sgn * (p[c] - lvl0) < 0.5 * abs(k1)),
                   None)
        if ret is None:
            return None
        # the switched level must really be reached (a large K from load wander without a plateau is no pair)
        if np.max(sgn * (p[x - int(gap[x]) + 1 : ret] - lvl0)) < max(min_dp, 0.5 * abs(k1)):
            return None
        wd_c = _windows(p, anchor, ret, limit, sigma, cfg)
        if not (wd_c["have"] and wd_c["post_fits"] and wd_c["post_steady"]
                and _steady(p[wd_c["pre_start"] : wd_c["pre_end"]], sigma, cfg)):
            return None
        net = _delta(p, wd_c)  # detrended net change (the row reports the raw windowed net)
        tol = max(cfg.steady_tol_floor_w, cfg.max_jump_mismatch_fraction * abs(k1))
        if abs(net) <= tol:
            return ret, wd_c, _delta(p_raw, wd_c), k1, start, True
        post_lvl = float(np.median(p[wd_c["post_start"] : wd_c["post_end"]]))
        tol_e = max(tol, cfg.steady_tol_sigma * sigma)
        reached = next((c for c in range(start, min(start + 2 * cfg.max_jump_gap, n)) if abs(p[c] - post_lvl) <= tol_e),
                       None)
        if (reached is None or reached - start + 1 > cfg.max_jump_gap or wd_c["post_start"] > wd_c["post_first"]
                or np.sign(net - k1) != -sgn or abs(net - k1) < min_dp):
            return None
        return ret, wd_c, _delta(p_raw, wd_c), k1, start, False

    def merged_neighbour(x, reported=()):
        """Another significant jump within fit_cycles of x (suppressed by non-maximum suppression) whose
        transition neither overlaps nor touches that of x or of a reported jump (a touching one is the
        other half of the same partial-cycle step): two switches too close to be measured separately."""
        spans = [(z - int(gap[z]) + 1, z) for z in {x, *reported}]
        for y in sig_cycles:
            y0 = y - int(gap[y]) + 1
            if abs(y - x) <= nms and not any(y0 <= z + 1 and y >= z0 - 1 for z0, z in spans):
                return True
        return False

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
        if not keep:  # no candidate with a jump: the first one stands for the cluster; the others are
            keep = grp[:1]  # tried as soft-transition starts if the first one fails (CUSUM may alarm on
            keep[0]["others"] = grp[1:]  # base-load wander a few cycles before a genuine soft start)
        for c in grp:
            if c not in keep:
                rows.append(_row(change_cycle=c["cp"], cusum_change_cycle=c["cusum"], last_change_cycle=c["cp"],
                                 time_s=t_of(c["cp"]), event="ON" if c["dir"] > 0 else "OFF", dp_w=np.nan,
                                 dirms_a=np.nan, status=ABSORBED_STATUS))
        if keep[0] is not grp[0]:
            # the cluster's earlier candidates have no jump of their own, but a jump may lie between them
            # and the first kept candidate (e.g. CUSUM re-alarming every few cycles on a steep ramp): the
            # search starts at the cluster's first candidate, and such a jump is its own candidate
            for x2 in jumps(grp[0]["cp"] - s, keep[0]["cp"] - s - 1):
                queue.append([{"cp": x2, "alarm": x2, "dir": int(np.sign(k_p[x2])), "resume": x2 + 1,
                               "cusum": -1, "jump": True}])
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
        absorbed_jumps = 0
        if found_in_region and first - sep >= 0 and first + sep < n:
            # jumps that are only the scatter of a soft rise: all inside a soft transition's rise and each
            # below soft_jump_fraction of its level change -> the soft transition is the event
            # (later candidates without a jump that start within the possible rise do not bound it, as in
            # the no-jump branch below, which then reports the soft transition and absorbs them)
            j = i + 1
            while j < len(queue) and not any(c["jump"] for c in queue[j]) \
                    and queue[j][0]["cp"] < alarm_hi + cfg.max_rise_cycles + w:
                j += 1
            soft_hi0 = queue[j][0]["cp"] - g if j < len(queue) else n
            kj = next((k for k in range(i + 1, len(queue)) if any(c["jump"] for c in queue[k])), None)
            soft = _soft_transition(pj, first, alarm_hi, soft_hi0, sigma, min_dp, cfg,
                                    queue[kj][0]["cp"] - g if kj is not None else n)
            if soft is not None and soft[1] - soft[0] >= cfg.min_soft_rise_cycles:
                a, b = soft
                d_soft = float(np.median(p[b : b + w]) - np.median(p[a - w : a]))
                if all(a <= x - int(gap[x]) + 1 and x < b and abs(k_p[x]) <= cfg.soft_jump_fraction * abs(d_soft)
                       for x in found_in_region):
                    claimed.extend(found_in_region)
                    absorbed_jumps = len(found_in_region)
                    found = [x for x in found if x not in found_in_region]
                    found_in_region = []

        if not found_in_region:
            # ---------- no significant jump: soft transition, or not a switch ----------
            wd = _windows(p, first, last, limit, sigma, cfg)
            k_known = first - sep >= 0 and first + sep < n  # K needs fit + gap cycles on both sides
            soft = None
            if wd["have"] and k_known:
                # CUSUM can alarm again during a long soft rise: later candidates without a jump that start
                # within the rise may belong to it (they are absorbed if the soft transition spans them)
                j = i + 1
                while j < len(queue) and not any(c["jump"] for c in queue[j]) \
                        and queue[j][0]["cp"] < alarm_hi + cfg.max_rise_cycles + w:
                    j += 1
                soft_hi = queue[j][0]["cp"] - g if j < len(queue) else n
                # the 1 s level-stability test is bounded by the next candidate WITH a jump only: candidates
                # without one (e.g. CUSUM re-alarming on base-load wander) cannot hide a switch, and a real
                # gradual change there fails the stability test on the data itself
                kj = next((k for k in range(i + 1, len(queue)) if any(c["jump"] for c in queue[k])), None)
                stab_hi = queue[kj][0]["cp"] - g if kj is not None else n
                inside = jumps(lo, min(soft_hi + g - s - 1, n - 1)) if j > i + 1 else []
                soft = _soft_transition(pj, first, alarm_hi, soft_hi, sigma, min_dp, cfg, stab_hi) if j > i + 1 else None
                if soft is not None and inside:
                    d_soft = float(np.median(p[soft[1] : soft[1] + w]) - np.median(p[soft[0] - w : soft[0]]))
                    if not all(soft[0] <= x - int(gap[x]) + 1 and x < soft[1]
                               and abs(k_p[x]) <= cfg.soft_jump_fraction * abs(d_soft) for x in inside):
                        soft = None  # a real jump lies in the span: do not absorb the later candidates
                if soft is not None:
                    claimed.extend(inside)
                    absorbed_jumps += len(inside)
                    found = [x for x in found if x not in inside]
                    while i + 1 < len(queue) and i + 1 < j and queue[i + 1][0]["cp"] < soft[1] + w:
                        for c in queue.pop(i + 1):
                            rows.append(_row(change_cycle=c["cp"], cusum_change_cycle=c["cusum"],
                                             last_change_cycle=c["cp"], time_s=t_of(c["cp"]),
                                             event="ON" if c["dir"] > 0 else "OFF", dp_w=np.nan, dirms_a=np.nan,
                                             status=ABSORBED_STATUS))
                    limit = queue[i + 1][0]["cp"] - g if i + 1 < len(queue) else n
                else:
                    soft = _soft_transition(pj, first, alarm_hi, limit, sigma, min_dp, cfg, stab_hi)
                for c2 in group[0].get("others", []) if soft is None else []:
                    soft = _soft_transition(pj, c2["cp"], max(c2["alarm"], alarm_hi), limit, sigma, min_dp, cfg, stab_hi)
                    if soft is not None:
                        break
                if soft is not None:
                    a, b = soft
                    first = last = a
                    wd = {"pre_start": a - w, "pre_end": a, "pre_fits": True, "post_start": b, "post_end": b + w,
                          "post_fits": True, "post_steady": True, "post_blocked": False, "have": True}
            inject(found)  # later jumps before the next candidate (e.g. a step on a steep ramp) are not lost
            if not wd["pre_fits"] or (not wd["post_fits"] and not wd["post_blocked"]):
                reasons.append("near boundary")
            if wd["post_blocked"]:
                reasons.append("next candidate too close")
            dp = dq = dirms = np.nan
            if wd["have"]:
                pre, post = slice(wd["pre_start"], wd["pre_end"]), slice(wd["post_start"], wd["post_end"])
                dp, dirms = _delta(p, wd), _delta(irms, wd)
                dq = _delta(q, wd) if q_reliable and regular[pre].all() and regular[post].all() else np.nan
                if soft is not None and soft[1] - soft[0] < cfg.min_soft_rise_cycles:
                    # a fast change of several cycles between two stable levels without a single clean jump:
                    # several switches in a row (or one with a long partial transition), not a soft start
                    reasons.append(MULTI_IN_TRANSITION_REASON)
                elif soft is not None:
                    reasons.append(f"soft transition over {soft[1] - soft[0]} cycles")
                    if absorbed_jumps:
                        reasons.append(f"{absorbed_jumps} small jump(s) within the rise")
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
        x0 = onset - int(gap[onset]) + 1  # first cycle of the onset jump's transition
        near = [c["cp"] for c in group if max(x0 - 1, onset - s) <= c["cp"] <= onset + 1]
        anchor = near[0] if near else onset
        pair = cancelling_pair(onset, anchor, limit)
        if pair is not None:
            # an ON and an OFF (or OFF and ON) too close to be measured separately that cancel: one row
            # with the net change; the edges are not an appliance signature
            ret, wd_c, net, k1, ret_start, cancels = pair
            consumed = [x for x in found if onset < x <= ret + nms]
            claimed.extend([onset] + consumed)
            inject([x for x in found if x > ret + nms])
            pre_c, post_c = slice(wd_c["pre_start"], wd_c["pre_end"]), slice(wd_c["post_start"], wd_c["post_end"])
            q_ok = q_reliable and regular[pre_c].all() and regular[post_c].all()
            if not cancels:
                # two opposite switches closer than the fit windows that do not cancel: the first is
                # measured by its jump, the second as the net windowed change minus the first
                dp1, dq1, di1 = jump_signature(onset)
                dq_net = _delta(q, wd_c) if q_ok else np.nan
                rows.append(_row(change_cycle=anchor, cusum_change_cycle=cusum_first, last_change_cycle=onset,
                                 n_merged=len(group), time_s=t_of(anchor), event="ON" if k1 > 0 else "OFF",
                                 dp_w=dp1, dq_var=dq1 if q_ok else np.nan, dirms_a=di1, abrupt_dp_w=k1,
                                 pre_start=wd_c["pre_start"], pre_end=wd_c["pre_end"], post_start=onset + 1,
                                 post_end=ret_start, status=CLOSE_OPPOSITE_STATUS))
                rows.append(_row(change_cycle=ret_start, cusum_change_cycle=-1, last_change_cycle=ret,
                                 n_merged=1, time_s=t_of(ret_start), event="ON" if k1 < 0 else "OFF",
                                 dp_w=net - dp1, dq_var=dq_net - dq1, dirms_a=_delta(irms, wd_c) - di1,
                                 abrupt_dp_w=net - dp1, pre_start=onset + 1, pre_end=ret_start,
                                 post_start=wd_c["post_start"], post_end=wd_c["post_end"], status=CLOSE_OPPOSITE_STATUS))
                n_split += 1
                i += 1
                continue
            excursion = float(np.max(np.sign(k1) * (p[onset - int(gap[onset]) + 1 : ret] - np.median(p[pre_c]))))
            reasons_c = [CANCEL_REASON + f" (excursion about {excursion:.0f} W)"]
            if len(group) > 1:
                reasons_c.append(f"{len(group)} overlapping candidates merged")
            rows.append(_row(change_cycle=anchor, cusum_change_cycle=cusum_first, last_change_cycle=ret,
                             n_merged=len(group), time_s=t_of(anchor),
                             event="ON" if (net > 0 or (net == 0 and k1 > 0)) else "OFF",
                             dp_w=net, dq_var=_delta(q, wd_c) if q_ok else np.nan, dirms_a=_delta(irms, wd_c),
                             abrupt_dp_w=k1, pre_start=wd_c["pre_start"], pre_end=wd_c["pre_end"],
                             post_start=wd_c["post_start"], post_end=wd_c["post_end"],
                             status="Uncertain: " + "; ".join(reasons_c)))
            i += 1
            continue
        # the event's jumps: the onset plus every jump that starts before the post-window of those so far
        event_jumps = [onset]
        rest = [x for x in found if x > onset + nms]
        wd = _windows(p, anchor, anchor, limit, sigma, cfg)
        while rest and rest[0] - int(gap[rest[0]]) + 1 < wd["post_end"]:  # starts before the post-window ends
            event_jumps.append(rest.pop(0))
            wd = _windows(p, anchor, event_jumps[-1], limit, sigma, cfg)
        inject(rest)  # after the post-window (CUSUM pause or before the next candidate): own candidate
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
        use_settled = consistent = no_level_change = False
        if wd["have"]:
            pre, post = slice(wd["pre_start"], wd["pre_end"]), slice(wd["post_start"], wd["post_end"])
            pre_ok = _steady(p[pre], sigma, cfg)
            post_ok = _steady(p[post], sigma, cfg)
            d_s = _delta(p, wd) - sum(jump_signature(x)[0] for x in later)
            # measurement tolerance for K vs the settled change: 3 W or 10 % (not scaled by the noise sigma)
            tol = max(cfg.steady_tol_floor_w, cfg.max_jump_mismatch_fraction * abs(d_s))
            consistent = abs(j0[0] - d_s) <= tol
            # a background slope before the switch biases the windowed change by slope * window distance.
            # The slope is measured on up to slope_cycles cycles before the pre-window end (not crossing an
            # earlier jump); the bias counts when it exceeds steady_tol_floor_w (3 W) and 3 standard errors
            # of its own estimate (local noise). Then the slope-free jump K is the change, unless K
            # is the jump to an inrush peak (then the settled change is kept and the row is flagged).
            dist = ((wd["post_start"] + wd["post_end"]) - (wd["pre_start"] + wd["pre_end"])) / 2
            s_lo = max(wd["pre_end"] - cfg.slope_cycles, 0)
            s_lo = max([s_lo] + [x + 2 for x in sig_cycles if s_lo <= x < wd["pre_end"]])
            if wd["pre_end"] - s_lo < w:
                s_lo = wd["pre_start"]
            s_pre = local_sigma(p, s_lo - w, wd["pre_end"])
            bias, bias_sig, bias_real = 0.0, False, False
            # the slope over the full slope window and over its most recent half (a ramp that began
            # inside the slope window is under-estimated by the full window); either significant counts
            for lo_s in sorted({s_lo, max(s_lo, wd["pre_end"] - max(cfg.slope_cycles // 2, w))}):
                b_try = _slope(p[lo_s : wd["pre_end"]]) * dist
                se_try = _slope_se(wd["pre_end"] - lo_s) * dist * (s_pre if np.isfinite(s_pre) else sigma)
                sig_try = abs(b_try) > max(cfg.steady_tol_floor_w, 3.0 * se_try)
                if (sig_try, abs(b_try)) > (bias_sig, abs(bias)):
                    bias, bias_sig = b_try, sig_try
                # a real (3 SE) ramp bias that, with the random uncertainty of the windowed change
                # (2 x 1.2533 sigma sqrt(2 / w) for two window medians), exceeds the tolerance: the
                # settled change cannot be trusted to the tolerance even though the bias is below the floor
                u_d = 1.2533 * np.sqrt(2.0 / w) * (s_pre if np.isfinite(s_pre) else sigma)
                bias_real = bias_real or (abs(b_try) > 3.0 * se_try and abs(b_try) + 2.0 * u_d > tol)
            # measurement uncertainty from slow load wander: the scatter of 5-cycle block medians about a
            # straight line before the event (no switch inside) is what the wander adds to each window
            # median (white noise contributes only about 0.5 sigma); the windowed change then carries
            # about sqrt(2) times that. It must leave the change well inside the tolerance (2 sd <= tol),
            # else the magnitude is not reliable enough for Verified.
            u_w = np.sqrt(2.0) * wander_sd(p, s_lo, wd["pre_end"])
            if np.isfinite(u_w) and 2.0 * u_w > tol:
                reasons.append(UNCERTAIN_MAGNITUDE_REASON)
            overshoot = abs(j0[0]) > abs(d_s) + abs(bias) + tol  # K = jump to an inrush peak, not the change
            use_settled = (pre_ok and (not bias_sig or overshoot) and np.sign(d_s) == sign and abs(d_s) >= min_dp
                           and (post_ok or abs(j0[0]) > abs(d_s)))
            if bias_sig or bias_real:
                reasons.append(RAMP_REASON)
            if use_settled:
                dp = d_s
                dirms = _delta(irms, wd) - sum(jump_irms(x) for x in later)
                q_ok = q_reliable and regular[pre].all() and regular[post].all()
                dq = _delta(q, wd) - sum(jump_q(x) for x in later) if q_ok else np.nan
            if wd["pre_fits"] and not pre_ok:
                reasons.append("unsteady pre-window")
            if pre_ok and post_ok and not guard_levels_ok(onset, wd, d_s):
                reasons.append(MULTI_IN_TRANSITION_REASON)  # a change between a window and the jump
            if use_settled and not consistent:
                if abs(j0[0]) > abs(d_s):
                    reasons.append(TRANSIENT_REASON)
                elif abs(j0[0] - d_s) <= max(cfg.steady_tol_floor_w, cfg.steady_tol_sigma * sigma):
                    reasons.append(MAGNITUDE_REASON)  # differ by more than the tolerance, but within the noise
                else:
                    reasons.append(MULTI_STEP_REASON)
                    if second_step(onset, d_s):
                        reasons.append(MULTI_IN_TRANSITION_REASON)
            delayed = wd["post_start"] > wd["post_first"]
            if use_settled and consistent and delayed:
                tr = p[wd["post_first"] : wd["post_start"]]
                reasons.append(TRANSIENT_REASON if _overshoots(tr, p[post], dp, sigma, cfg)
                               else "unsettled transition (possible multiple steps)")
            if wd["post_fits"] and not wd["post_steady"]:
                reasons.append("unsteady post-window")
            # the settled level must persist: each of the next two w-cycle windows (up to the next
            # significant jump, which is a switch of its own) may differ from the post-window by the
            # measurement tolerance plus the background slope, else the post-window sat on an inrush
            # plateau or the load is still changing without a jump (e.g. a motor run-up decay)
            centre = (wd["post_start"] + wd["post_end"]) / 2
            nxt = [x - int(gap[x]) + 1 - g for x in sig_cycles if x > event_jumps[-1] + nms]
            horizon = min(nxt + [n])
            for a0 in (wd["post_end"], wd["post_end"] + w):
                if wd["post_steady"] and a0 + w <= horizon:
                    drift = abs(bias / dist) * (a0 + w / 2 - centre)
                    if abs(np.median(p[a0 : a0 + w]) - np.median(p[post])) > tol + drift:
                        reasons.append(UNSUSTAINED_REASON)
                        break
            if pre_ok and post_ok and abs(d_s) < min_dp:
                reasons.append(RETURN_REASON)
                no_level_change = True
        if MULTI_IN_TRANSITION_REASON not in reasons and (several_in_transition(onset)
                                                          or merged_neighbour(onset, event_jumps)):
            reasons.append(MULTI_IN_TRANSITION_REASON)
        if not use_settled:
            dp, dq, dirms = j0
            reasons.append(FROM_JUMP_REASON)
        if later:
            reasons.append("contains another switch during settling (split)")
        if len(group) > 1:
            reasons.append(f"{len(group)} overlapping candidates merged")
        status = "Uncertain: " + "; ".join(reasons) if reasons else VERIFIED
        if no_level_change and cusum_first < 0:
            # a jump without a CUSUM alarm whose steady level does not change: a glitch at the noise limit
            status = NOISE_JUMP_STATUS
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
