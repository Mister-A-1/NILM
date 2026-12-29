"""Round-4 tests: principles checked on seeded random scenes from an independent generator (p2_indep).

Parameters are drawn at random (fixed seed) from wide ranges instead of a fixed grid, and the
assertions are the owner's acceptance principles, not values of particular scenes:
1. a significant detected jump never silently disappears (a row exists near every switch);
2. Verified rows have the right direction and a measured dP within the measurement tolerance;
3. ambiguous cases are Uncertain, never Verified;
4. no fabricated magnitudes or opposite-direction rows (no phantoms, no double counting).
Mains at 60 Hz and 50 Hz, three noise characters (white, low-frequency wander, per-cycle spread).
"""

import numpy as np
import pytest
from p2_indep import expo, oscillation, ramp, run_up, scene, soft, step

from phase2.cusum import detect_changes
from phase2.events import RETURN_REASON, VERIFIED, verify_events
from phase2.features import cycle_features

RNG = np.random.default_rng(20261228)
T_CYC = 3  # a row "at" a switch: within 3 mains cycles
MULTI_FLAGS = ("multiple", "multi-step", "another switch", "merged", "split", "closely", "cancelling")


def _run(with_info=False, **kw):
    v, i, fs = scene(**kw)
    f, win = cycle_features(v, i, fs)
    cands, info = detect_changes(f["p_w"].to_numpy())
    events, vinfo = verify_events(f, cands, info["sigma_w"], fs, win["consistent"])
    listed = events[~events["status"].str.startswith("Rejected")].reset_index(drop=True)
    return (listed, vinfo) if with_info else listed


def _verified_ok(row, true_dp):
    """Verified rows: right direction and |dP - true| <= max(3 W, 10 %) (measurement tolerance)."""
    return (row["event"] == ("ON" if true_dp > 0 else "OFF")
            and abs(row["dp_w"] - true_dp) <= max(3.0, 0.1 * abs(true_dp)))


def _pick(seq):
    return seq[int(RNG.integers(len(seq)))]


def _signed(lo, hi):
    return float(RNG.uniform(lo, hi)) * _pick((1, -1))


# ---------- F1: switches on steep ramps (0.6-1.2 W/cycle), 60 and 50 Hz ----------

STEEP = [dict(d=_signed(40, 600) if k % 4 else _signed(600, 2500), slope=_pick((0.6, 0.8, 1.2)) * _pick((1, -1)),
              base=float(RNG.uniform(50, 2500)), noise=_pick(("white", "lowfreq", "spread")), freq=_pick((60.0, 50.0)),
              ts=float(RNG.uniform(1.6, 3.4)), seed=k) for k in range(24)]


@pytest.mark.parametrize("c", STEEP, ids=[f"steep{k}" for k in range(len(STEEP))])
def test_r4_switch_on_steep_ramp_has_one_row_with_measured_dp(c):
    base = c["base"] + max(-c["d"], 0)
    listed = _run(components=[ramp(c["slope"] * c["freq"], 1.0, 4.5), step(c["d"], c["ts"])], base_w=base,
                  freq=c["freq"], noise=c["noise"], seed=c["seed"])
    near = listed[(listed["time_s"] - c["ts"]).abs() * c["freq"] <= T_CYC]
    assert len(near) == 1, listed[["time_s", "dp_w", "status"]].to_string()  # principle 1
    e = near.iloc[0]
    assert e["event"] == ("ON" if c["d"] > 0 else "OFF")
    assert abs(e["dp_w"] - c["d"]) <= max(6.0, 0.05 * abs(c["d"]))  # the measured jump, not the ramp
    assert len(listed) == 1  # principle 4: the ramp itself produces no rows
    assert e["status"] != VERIFIED or _verified_ok(e, c["d"])


# ---------- F3: Verified rows on slow ramps carry no ramp bias ----------

SLOW = [dict(d=_signed(15, 80), slope=float(RNG.uniform(0.15, 0.5)) * _pick((1, -1)), base=float(RNG.uniform(300, 1500)),
             noise=_pick(("white", "spread")), level=float(RNG.uniform(0.5, 2.0)), ts=float(RNG.uniform(1.6, 3.4)),
             seed=100 + k) for k in range(24)]


@pytest.mark.parametrize("c", SLOW, ids=[f"slow{k}" for k in range(len(SLOW))])
def test_r4_verified_rows_on_slow_ramps_are_unbiased(c):
    load = (abs(c["d"]), 0.3 * abs(c["d"]), c["ts"], None) if c["d"] > 0 else (abs(c["d"]), 0.3 * abs(c["d"]), 0.0, c["ts"])
    listed, info = _run(with_info=True, components=[ramp(c["slope"] * 60, 1.0, 4.5)], loads=[load], base_w=c["base"],
                        noise=c["noise"], noise_level=c["level"], seed=c["seed"])
    near = listed[(listed["time_s"] - c["ts"]).abs() * 60 <= T_CYC]
    if abs(c["d"]) < 1.5 * info["min_delta_p_w"]:  # at the detection floor (8 noise sigmas): may be missed
        assert len(near) <= 1
        if len(near) == 0:
            return
    assert len(near) == 1, listed[["time_s", "dp_w", "status"]].to_string()
    e = near.iloc[0]
    assert e["event"] == ("ON" if c["d"] > 0 else "OFF")
    assert e["status"] != VERIFIED or _verified_ok(e, c["d"]), (e["dp_w"], e["status"])  # principle 2


# ---------- F2: genuine soft starts on large bases with noise ----------

SOFT = [dict(p=float(RNG.uniform(40, 600)), rise=float(RNG.uniform(0.15, 0.5)), shape=_pick(("linear", "s")),
             base=float(RNG.uniform(30, 2500)), noise=_pick(("white", "spread")), freq=_pick((60.0, 50.0)),
             seed=200 + k) for k in range(30)]


def _soft_outcome(c):
    t0 = 2.0
    listed = _run(components=[soft(c["p"], t0, c["rise"], c["shape"])], base_w=c["base"], freq=c["freq"],
                  noise=c["noise"], seed=c["seed"])
    span = (listed["time_s"] >= t0 - 0.1) & (listed["time_s"] <= t0 + c["rise"] + 0.2)
    return listed, span, t0


@pytest.mark.parametrize("c", SOFT, ids=[f"soft{k}" for k in range(len(SOFT))])
def test_r4_soft_start_never_wrong_direction_or_verified(c):
    listed, span, _ = _soft_outcome(c)
    assert (listed.loc[span, "event"] == "ON").all()  # direction from the level change (principle 4)
    assert (listed["status"] != VERIFIED).all()  # a soft start is never a clean switch (principle 3)
    assert span.all(), listed[["time_s", "dp_w", "status"]].to_string()  # no rows elsewhere


def test_r4_soft_start_detection_rate():
    found = 0
    for c in SOFT:
        listed, span, t0 = _soft_outcome(c)
        hit = listed[span & (listed["time_s"] <= t0 + c["rise"] / 2)
                     & ((listed["dp_w"] - c["p"]).abs() <= np.maximum(5.0, 0.1 * c["p"]))]
        found += len(hit) > 0
    assert found / len(SOFT) >= 0.85, f"{found}/{len(SOFT)}"  # practical target 85-90 %


# ---------- F4: same- and opposite-direction pairs 3-10 cycles apart ----------

PAIRS = []
for k in range(28):
    a = _signed(40, 600)
    same = k % 2 == 0
    b = (1 if same else -1) * np.sign(a) * abs(a) * float(RNG.uniform(0.3, 1.5) if same else RNG.uniform(0.3, 0.7))
    PAIRS.append(dict(a=a, b=float(b), gap=3 + k % 8, base=float(RNG.uniform(100, 1500)),
                      noise=_pick(("none", "white")), freq=_pick((60.0, 50.0)), t1=float(RNG.uniform(1.8, 3.2)),
                      seed=300 + k))
for k in range(16):  # equal magnitudes (the F4 case): same direction (+D, +D) and cancelling (+D, -D)
    a = _signed(40, 600)
    PAIRS.append(dict(a=a, b=a if k < 8 else -a, gap=3 + k % 8, base=float(RNG.uniform(100, 1500)),
                      noise=_pick(("none", "white")), freq=_pick((60.0, 50.0)), t1=float(RNG.uniform(1.8, 3.2)),
                      seed=340 + k))


def gap_ok(c):
    return c["gap"] <= 4  # closer than the fit windows (fit_cycles + 1): not separable


@pytest.mark.parametrize("c", PAIRS, ids=[f"pair{k}_gap{c['gap']}" for k, c in enumerate(PAIRS)])
def test_r4_close_pair_no_double_counting_no_phantom(c):
    t1, t2 = c["t1"], c["t1"] + c["gap"] / c["freq"]
    base = c["base"] + max(-c["a"], 0) + max(-c["b"], 0)
    level = 0.0 if c["noise"] == "none" else 1.0
    listed = _run(components=[step(c["a"], t1), step(c["b"], t2)], base_w=base, freq=c["freq"],
                  noise="white", noise_level=level, seed=c["seed"])
    cyc = 1 / c["freq"]
    span = listed[(listed["time_s"] >= t1 - T_CYC * cyc) & (listed["time_s"] <= t2 + 15 * cyc)]
    assert len(listed) == len(span), listed[["time_s", "dp_w", "status"]].to_string()  # nothing elsewhere
    assert 1 <= len(span) <= 2
    assert (span["status"] != VERIFIED).all()  # each switch lies in the other's windows (principle 3)
    net = c["a"] + c["b"]
    if len(span) == 1 and RETURN_REASON in span.iloc[0]["status"]:
        # a cancelling pair (spike) is one row flagged "level change below minimum dP"; by the existing
        # spike convention (test_p2_events) its dP is the measured first edge, not a fabricated value
        assert abs(net) < 0.2 * abs(c["a"]) and gap_ok(c)
        assert abs(span.iloc[0]["dp_w"] - c["a"]) <= max(6.0, 0.1 * abs(c["a"]))
        return
    assert abs(span["dp_w"].sum() - net) <= max(6.0, 0.05 * (abs(c["a"]) + abs(c["b"])))  # no double counting
    for _, e in span.iterrows():  # every row has the direction of a switch at its time, or of the net change
        at = [d for t, d in ((t1, c["a"]), (t2, c["b"])) if abs(e["time_s"] - t) <= T_CYC * cyc]
        assert np.sign(e["dp_w"]) in {np.sign(d) for d in at} | {np.sign(net)}
    if len(span) == 1:  # not separated: one row with the net change and a multi-switch flag
        assert any(f in span.iloc[0]["status"] for f in MULTI_FLAGS), span.iloc[0]["status"]


# ---------- shapes that are not switches ----------

SHAPES = ([("osc", dict(a=float(RNG.uniform(10, 150)), period=float(RNG.uniform(0.6, 2.5)), wave=_pick(("sine", "tri"))))
           for _ in range(10)]
          + [("drift", dict(rate=_signed(0.02, 0.3))) for _ in range(6)]
          + [("ramp", dict(d=_signed(20, 400), dur=float(RNG.uniform(0.6, 2.0)))) for _ in range(8)])
SHAPE_CASES = [dict(kind=k, base=float(RNG.uniform(50, 2000)), noise=_pick(("white", "spread", "lowfreq")),
                    freq=_pick((60.0, 50.0)), seed=400 + j, **par) for j, (k, par) in enumerate(SHAPES)]


@pytest.mark.parametrize("c", SHAPE_CASES, ids=[f"{c['kind']}{j}" for j, c in enumerate(SHAPE_CASES)])
def test_r4_non_switch_shapes_not_listed(c):
    """No rows for drift and 0.6-2 s ramps. An oscillation is never Verified; its only possible rows are
    Uncertain ones at the slope kinks where it starts from / returns to the flat baseline (documented limit)."""
    f = c["freq"]
    if c["kind"] == "osc":  # two whole periods from and back to the baseline
        comp = oscillation(c["a"], c["period"], 1.0, 2, c["wave"])
        listed = _run(components=[comp], base_w=c["base"] + 200, freq=f, noise=c["noise"], seed=c["seed"])
        assert (listed["status"] != VERIFIED).all()
        kinks = np.array([1.0, 1.0 + 2 * c["period"]])
        far = [t for t in listed["time_s"] if np.abs(kinks - t).min() * f > T_CYC]
        assert not far, listed[["time_s", "dp_w", "status"]].to_string()
        return
    elif c["kind"] == "drift":
        comp = ramp(c["rate"] * f, 0.0, 6.0)
    else:
        comp = ramp(c["d"] / c["dur"], 2.0, 2.0 + c["dur"])
    listed = _run(components=[comp], base_w=c["base"] + 200, freq=f, noise=c["noise"], seed=c["seed"])
    assert len(listed) == 0, listed[["time_s", "dp_w", "status"]].to_string()


EXPOS = [dict(d=_signed(20, 400), tau=float(RNG.uniform(0.03, 0.3)), base=float(RNG.uniform(100, 1500)),
              noise=_pick(("white", "spread")), seed=500 + k) for k in range(12)]


@pytest.mark.parametrize("c", EXPOS, ids=[f"expo{k}" for k in range(len(EXPOS))])
def test_r4_exponential_approach_never_verified_or_reversed(c):
    listed = _run(components=[expo(c["d"], 2.0, c["tau"])], base_w=c["base"] + max(-c["d"], 0), noise=c["noise"],
                  seed=c["seed"])
    assert len(listed) <= 1
    assert (listed["status"] != VERIFIED).all()
    assert (np.sign(listed["dp_w"]) == np.sign(c["d"])).all()


RUNUPS = [dict(p=float(RNG.uniform(200, 1500)), mult=float(RNG.uniform(3, 6)), plateau=float(RNG.uniform(0.05, 0.3)),
               tau=float(RNG.uniform(0.1, 0.4)), base=float(RNG.uniform(50, 800)), seed=600 + k) for k in range(8)]


@pytest.mark.parametrize("c", RUNUPS, ids=[f"runup{k}" for k in range(len(RUNUPS))])
def test_r4_motor_run_up_one_on_row_never_verified(c):
    listed = _run(components=[run_up(c["p"], 2.0, c["mult"], c["plateau"], c["tau"])], base_w=c["base"],
                  noise="white", seed=c["seed"])
    on = listed[(listed["time_s"] - 2.0).abs() * 60 <= T_CYC]
    assert len(on) == 1 and on.iloc[0]["event"] == "ON"  # the start is a switch (principle 1)
    assert (listed["status"] != VERIFIED).all()  # inrush / run-up: never a clean switch
    # an OFF row may only mark the (real) fall of the run-up power: inside the run-up, Uncertain
    end = 2.0 + c["plateau"] + 5 * c["tau"]
    off = listed[listed["event"] == "OFF"]
    assert ((off["time_s"] > 2.0) & (off["time_s"] <= end)).all(), listed[["time_s", "dp_w", "status"]].to_string()
