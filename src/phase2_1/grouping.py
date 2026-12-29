"""Associate Phase 2 ON/OFF events with anonymous appliance groups (App1, App2, ...).

Input: the "events" table returned by phase2.disaggregation.disaggregate(). Only INPUT_COLUMNS are
read, so labels or markers in other columns could not influence the result. The input is not modified.

Method
------
1. Eligibility: Verified events, and Uncertain events whose every reason is in USABLE_REASONS (their ΔP
   is still the settled change of one switch). Any other or unknown reason makes an event ineligible.
2. ON/OFF pairs: an ON and a later OFF match when their magnitudes agree (see _cost). A pair is accepted
   only if no rival partner is nearly as good (rival_margin). Ineligible events cannot be grouped, but
   a lookalike ineligible event still counts as a rival. A partner is no rival if every lookalike load
   was off at some moment in between: it then belongs to another switching cycle (see _all_off_between).
3. Groups: pairs that do not overlap in time and agree ON with ON and OFF with OFF are one appliance.
4. A leftover event joins an existing group only as its first OFF or last ON (the partner lies outside
   the recording or was missed); anywhere else it would break the ON -> OFF alternation. It does not
   join if any other ungrouped event on that side, whatever its status, resembles the group as well.
Everything else stays Unassigned with a reason.

Limitations: two appliances with indistinguishable signatures used one after the other look like one
appliance switched twice and share a group. Confidence describes how well the reported signatures agree;
if the detector missed or merged a similar switch, even a High pair can be wrong.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np
import pandas as pd

from phase2.events import REJECTED_PREFIX, VERIFIED

UNASSIGNED = "Unassigned"
HIGH, MEDIUM = "High", "Medium"
INPUT_COLUMNS = ["time_s", "event", "dp_w", "dq_var", "dirms_a", "status"]
DECISION_COLUMNS = ["event_no", "appliance_id", "confidence", "decision"]

# Detector reasons (text outside parentheses) under which ΔP is still one switch's settled change.
USABLE_REASONS = frozenset({
    "transient after switch", "unsteady pre-window", "unsteady post-window", "unsettled transition",
    "gradual or multi-step change", "background ramp", "near boundary",
    "measurement scatter too large for the tolerance", "soft transition over N cycles",
})


@dataclass(frozen=True)
class GroupingConfig:
    dp_tol_rel: float = 0.20  # of the larger |ΔP|
    dp_tol_min_w: float = 3.0
    dq_tol_rel: float = 0.10  # of the larger apparent power sqrt(ΔP² + ΔQ²)
    dq_tol_min_var: float = 3.0
    dirms_tol_rel: float = 0.30  # cross-check only: ΔP tolerance plus 10 % for the other loads' phase
    dirms_tol_min_a: float = 0.05
    rival_margin: float = 0.5  # in units of the tolerance: a rival within this of the best is ambiguous
    high_max_cost: float = 0.5  # High confidence needs a mismatch of at most half the tolerance


def status_reasons(status: str) -> list[str]:
    """Reasons of an Uncertain status, without parenthesised detail and with numbers replaced by N."""
    text = status.split(": ", 1)[-1]
    while re.search(r"\([^()]*\)", text):
        text = re.sub(r"\s*\([^()]*\)", "", text)
    return [re.sub(r"\d+", "N", part.strip()) for part in text.split(";")]


def _ineligible_reason(row) -> str | None:
    if row.event not in ("ON", "OFF") or not np.isfinite(row.dp_w) or row.dp_w * _sign(row.event) <= 0:
        return "ΔP missing or inconsistent with the ON/OFF direction"
    if row.status == VERIFIED:
        return None
    unusable = [r for r in status_reasons(row.status) if r not in USABLE_REASONS]
    return f"Unreliable signature: {'; '.join(unusable)}" if unusable else None


def _sign(event: str) -> int:
    return 1 if event == "ON" else -1


def _cost(a: np.ndarray, b: np.ndarray, cfg: GroupingConfig) -> float:
    """Largest ΔP / ΔQ mismatch in units of its tolerance (<= 1 is a match); inf if ΔIrms contradicts.

    a, b are direction-normalised [ΔP, ΔQ, ΔIrms]: an OFF is negated, so it compares with its ON.
    Features that the detector did not report (NaN) are skipped.
    """
    dp_tol = max(cfg.dp_tol_min_w, cfg.dp_tol_rel * max(abs(a[0]), abs(b[0])))
    cost = abs(a[0] - b[0]) / dp_tol
    if np.isfinite(a[1]) and np.isfinite(b[1]):
        apparent = max(np.hypot(a[0], a[1]), np.hypot(b[0], b[1]))
        cost = max(cost, abs(a[1] - b[1]) / max(cfg.dq_tol_min_var, cfg.dq_tol_rel * apparent))
    if np.isfinite(a[2]) and np.isfinite(b[2]):
        if abs(a[2] - b[2]) > max(cfg.dirms_tol_min_a, cfg.dirms_tol_rel * max(abs(a[2]), abs(b[2]))):
            return float("inf")
    return float(cost)


def _all_off_between(i: int, j: int, cost: np.ndarray, step: np.ndarray) -> bool:
    """True if no load resembling ON i or OFF j was on at some moment between them.

    The lookalike loads that are on are counted from the start of the recording (step: +1 ON, -1 OFF).
    An OFF without an earlier ON shows a load that was on from the start, so the count starts there.
    """
    lookalike = (cost[i] <= 1) | (cost[j] <= 1)
    lookalike[[i, j]] = True
    on = np.cumsum(np.where(lookalike, step, 0))
    return bool((on[i:j] == min(0, on.min())).any())


def _find_pairs(cost, ons, offs, step, eligible, cfg) -> tuple[list[tuple[int, int]], set[int]]:
    """(accepted ON/OFF pairs, events with a match that was refused as ambiguous)."""
    edges = {(i, j): cost[i, j] for i in ons for j in offs
             if i < j and np.isfinite(cost[i, j]) and not _all_off_between(i, j, cost, step)}
    matches = {e: c for e, c in edges.items() if c <= 1 and eligible[e[0]] and eligible[e[1]]}
    pairs = [e for e, c in matches.items()
             if all(r >= c + cfg.rival_margin for o, r in edges.items() if o != e and (o[0] == e[0]) != (o[1] == e[1]))]
    paired = {k for e in pairs for k in e}
    ambiguous = {k for e in matches if not paired & set(e) for k in e}
    return sorted(pairs), ambiguous


def _best_group(costs: list[float], margin: float) -> tuple[int | None, bool]:
    """(index of the clearly best matching group or None, whether the choice was ambiguous)."""
    if not costs or min(costs) > 1:
        return None, False
    best = int(np.argmin(costs))
    if any(c < costs[best] + margin for g, c in enumerate(costs) if g != best):
        return None, True
    return best, False


def _no_match_reason(k: int, other: str, sig, cost, partners, refused) -> str:
    if not partners:
        return f"No match: no {'later' if other == 'OFF' else 'earlier'} {other} event"
    p = min(partners, key=lambda x: (cost[k, x], abs(sig[k, 0] - sig[x, 0])))
    if cost[k, p] <= 1:
        why = "has an unreliable signature" if refused[p] else "fits another event better"
        return f"No match: similar {other} event {p + 1} {why}"
    text = f"No match: closest {other} is event {p + 1} (ΔP differs by {abs(sig[k, 0] - sig[p, 0]):.1f} W"
    if np.isfinite(sig[k, 1]) and np.isfinite(sig[p, 1]):
        text += f", ΔQ by {abs(sig[k, 1] - sig[p, 1]):.1f} var"
    if not np.isfinite(cost[k, p]):
        text += f", ΔIrms by {abs(sig[k, 2] - sig[p, 2]):.2f} A"
    return text + ")"


def group_events(events: pd.DataFrame, config: GroupingConfig | None = None) -> pd.DataFrame:
    """Return the reported events in time order: their original columns plus DECISION_COLUMNS.

    Rejected detector candidates are not events and are left out. Input values are copied unchanged.
    """
    cfg = config or GroupingConfig()
    listed = events[~events["status"].str.startswith(REJECTED_PREFIX)]
    listed = listed.sort_values("time_s", kind="stable").reset_index(drop=True)
    ev = listed[INPUT_COLUMNS]
    n = len(ev)

    sig = ev[["dp_w", "dq_var", "dirms_a"]].to_numpy(dtype=float) * ev["event"].map(_sign).to_numpy()[:, None]
    refused = [_ineligible_reason(row) for row in ev.itertuples()]
    eligible = [r is None for r in refused]
    cost = np.array([[_cost(sig[a], sig[b], cfg) for b in range(n)] for a in range(n)]).reshape(n, n)
    ons = [k for k in range(n) if ev["event"][k] == "ON" and np.isfinite(sig[k, 0])]
    offs = [k for k in range(n) if ev["event"][k] == "OFF" and np.isfinite(sig[k, 0])]
    step = np.array([_sign(e) for e in ev["event"]], dtype=int)
    pairs, ambiguous = _find_pairs(cost, ons, offs, step, eligible, cfg)

    decision = [r or "" for r in refused]
    confidence = [""] * n
    for k in ambiguous:
        decision[k] = "Ambiguous: more than one similar candidate"

    # Pairs -> groups, in time order
    groups: list[list[tuple[int, int]]] = []

    def group_cost(g, k):
        """Mismatch between event k and the mean of the group's events of the same direction."""
        members = [p[0] if ev["event"][k] == "ON" else p[1] for p in g]
        return _cost(sig[members].mean(axis=0), sig[k], cfg)

    for i, j in pairs:
        costs = [max(group_cost(g, i), group_cost(g, j)) if g[-1][1] < i else float("inf") for g in groups]
        best, unclear = _best_group(costs, cfg.rival_margin)
        if unclear:
            decision[i] = decision[j] = "Ambiguous: pair fits more than one appliance group"
            continue
        complete = np.isfinite(sig[[i, j]]).all()
        high = complete and cost[i, j] <= cfg.high_max_cost and all(ev["status"][k] == VERIFIED for k in (i, j))
        for k, partner in ((i, j), (j, i)):
            confidence[k] = HIGH if high else MEDIUM
            decision[k] = f"Paired with event {partner + 1} (mismatch {100 * cost[i, j]:.0f}% of tolerance)"
        if best is None:
            groups.append([(i, j)])
        else:
            groups[best].append((i, j))

    # Leftover events: the first OFF or the last ON of an existing group
    members = [[k for p in g for k in p] for g in groups]
    grouped = {k for m in members for k in m}
    for k in range(n):
        if decision[k]:
            continue
        on = ev["event"][k] == "ON"
        costs = [group_cost(g, k) if (k > g[-1][1] if on else k < g[0][0]) else float("inf") for g in groups]
        best, unclear = _best_group(costs, cfg.rival_margin)
        if unclear:
            decision[k] = "Ambiguous: fits more than one appliance group"
        elif best is not None:
            first, last = groups[best][0][0], groups[best][-1][1]
            others = [group_cost(groups[best], x) for x in ons + offs
                      if x != k and x not in grouped and (x > first if on else x < last)]
            if any(c <= 1 or c < costs[best] + cfg.rival_margin for c in others):
                decision[k] = "Ambiguous: another similar event competes for the same group"
                continue
            members[best].append(k)
            confidence[k] = MEDIUM
            decision[k] = f"Joined by signature; matching {'OFF' if on else 'ON'} not detected"
        else:
            partners = [p for p in (offs if on else ons) if (p > k) == on]
            decision[k] = _no_match_reason(k, "OFF" if on else "ON", sig, cost, partners, refused)

    appliance = [UNASSIGNED] * n
    for number, group in enumerate(sorted(members, key=min), start=1):
        for k in group:
            appliance[k] = f"App{number}"
    return listed.assign(event_no=np.arange(1, n + 1), appliance_id=appliance, confidence=confidence, decision=decision)


def appliance_groups(grouped: pd.DataFrame) -> list[tuple[str, str, pd.DataFrame]]:
    """[(appliance ID, group confidence, its events in time order)]; High only if every event is High."""
    assigned = grouped[grouped["appliance_id"] != UNASSIGNED]
    return [(app, HIGH if (rows["confidence"] == HIGH).all() else MEDIUM, rows)
            for app, rows in assigned.groupby("appliance_id", sort=False)]
