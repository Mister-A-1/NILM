"""Round-5 tests: seeded random scenes from the independent generator (p2_indep), acceptance principles.

Covers the five Audit-4 findings and repeats the Round 1-4 behaviours on new random draws:
- F1 inseparable cancelling ON/OFF pairs: one Uncertain row with the net change, never Verified;
  non-cancelling close switches never carry the cancelling label;
- F2 soft starts under slow load wander: detected, ON, never Verified; wander alone gives no rows;
- F3 Verified rows: two switches a few cycles apart, switches on ramps with wander, ramps starting
  just before the switch: a Verified magnitude is always within the measurement tolerance;
- F4 window-length correction: 49.97/50.03/59.95/60.04 Hz (cycles of 599/600/601 and 499/500/501
  samples), bases >= 3000 W, small and large switches, a 3rd voltage harmonic, noise;
- F5 CUSUM clusters on steep ramps: every switch has exactly one row, no duplicates or phantoms;
- Rounds 1-4: early switches, inrush / run-up, OFF during a run-up, small switches on ramps,
  oscillations, exponentials and drift.
No expected values are hard-coded: each scene's truth comes from its own random parameters.
"""

import numpy as np
import pytest
from p2_indep import expo, oscillation, ramp, run_up, scene, soft, step

from phase2.cusum import detect_changes
from phase2.events import VERIFIED, verify_events
try:
    from phase2.events import CANCEL_REASON
except ImportError:  # round-4 code has no cancelling-pair status
    CANCEL_REASON = "possible cancelling ON/OFF pair (not an appliance signature; ΔP = net change)"
from phase2.features import cycle_features

RNG = np.random.default_rng(20261229)
T_CYC = 3  # a row "at" a switch: within 3 mains cycles


def _run(**kw):
    v, i, fs = scene(**kw)
    f, win = cycle_features(v, i, fs)
    cands, info = detect_changes(f["p_w"].to_numpy())
    events, _ = verify_events(f, cands, info["sigma_w"], fs, win["consistent"])
    return events[~events["status"].str.startswith("Rejected")].reset_index(drop=True)


def _tol(d):
    return max(3.0, 0.1 * abs(d))  # the Verified measurement tolerance (events.py)


def _pick(seq):
    return seq[int(RNG.integers(len(seq)))]


def _signed(lo, hi):
    return float(RNG.uniform(lo, hi)) * _pick((1, -1))


def _show(listed):
    return listed[["time_s", "event", "dp_w", "status"]].to_string()


# ---------- F1: cancelling ON/OFF pairs 3-4 cycles apart ----------

CANCEL = [dict(a=_signed(40, 800), gap=3 + k % 2, base=float(RNG.uniform(100, 2000)), freq=_pick((60.0, 50.0)),
               noise=_pick(("white", "lowfreq")), drift=_pick((0.0, 0.1, -0.1)), t1=float(RNG.uniform(1.8, 3.2)),
               seed=1000 + k) for k in range(24)]


@pytest.mark.parametrize("c", CANCEL, ids=[f"cancel{k}_gap{c['gap']}" for k, c in enumerate(CANCEL)])
def test_r5_cancelling_pair_is_one_uncertain_net_row(c):
    # a: ON then OFF (a > 0) or OFF then ON (a < 0) of the same load, gap cycles apart
    t1, t2 = c["t1"], c["t1"] + c["gap"] / c["freq"]
    comps = [step(c["a"], t1), step(-c["a"], t2)]
    if c["drift"]:
        comps.append(ramp(c["drift"] * c["freq"], 1.0, 4.5))
    base = c["base"] + abs(c["a"])
    listed = _run(components=comps, base_w=base, freq=c["freq"], noise=c["noise"], seed=c["seed"])
    near = listed[(listed["time_s"] >= t1 - T_CYC / c["freq"]) & (listed["time_s"] <= t2 + 15 / c["freq"])]
    assert len(near) == len(listed) == 1, _show(listed)
    e = near.iloc[0]
    assert e["status"].startswith(f"Uncertain: {CANCEL_REASON}"), e["status"]
    assert abs(e["dp_w"]) <= _tol(c["a"]) + abs(c["drift"]) * 12, e["dp_w"]  # the net change, not the edge
    assert abs(e["dirms_a"]) <= 0.1 * abs(c["a"]) / 230 + 0.05
    assert e["event"] == ("ON" if e["dp_w"] > 0 else "OFF") or e["dp_w"] == 0  # sign of the net change


NONCANCEL = [dict(a=_signed(80, 800), ratio=_pick((0.3, 0.5, 1.6, 2.0)), gap=3 + k % 2, base=float(RNG.uniform(100, 2000)),
                  freq=_pick((60.0, 50.0)), noise=_pick(("white", "lowfreq")), t1=float(RNG.uniform(1.8, 3.2)),
                  seed=1100 + k) for k in range(16)]


@pytest.mark.parametrize("c", NONCANCEL, ids=[f"noncancel{k}" for k in range(len(NONCANCEL))])
def test_r5_non_cancelling_close_switches_not_labelled_cancelling(c):
    b = -c["a"] * c["ratio"]  # opposite direction, clearly different size
    t1, t2 = c["t1"], c["t1"] + c["gap"] / c["freq"]
    base = c["base"] + abs(c["a"]) + abs(b)
    listed = _run(components=[step(c["a"], t1), step(b, t2)], base_w=base, freq=c["freq"], noise=c["noise"],
                  seed=c["seed"])
    assert len(listed) >= 1, _show(listed)
    assert not listed["status"].str.contains("cancelling").any(), _show(listed)
    assert (listed["status"] != VERIFIED).all()  # each switch lies in the other's windows
    assert abs(listed["dp_w"].sum() - (c["a"] + b)) <= max(6.0, 0.05 * (abs(c["a"]) + abs(b))), _show(listed)


SEPARABLE = [dict(a=_signed(40, 600), gap=int(RNG.integers(12, 40)), base=float(RNG.uniform(100, 1500)),
                  freq=_pick((60.0, 50.0)), t1=float(RNG.uniform(1.8, 3.0)), seed=1200 + k) for k in range(10)]


@pytest.mark.parametrize("c", SEPARABLE, ids=[f"separable{k}" for k in range(len(SEPARABLE))])
def test_r5_separable_on_off_pair_keeps_two_rows(c):
    t1, t2 = c["t1"], c["t1"] + c["gap"] / c["freq"]
    listed = _run(components=[step(c["a"], t1), step(-c["a"], t2)], base_w=c["base"] + abs(c["a"]), freq=c["freq"],
                  seed=c["seed"])
    assert len(listed) == 2, _show(listed)
    assert not listed["status"].str.contains("cancelling").any()
    for (_, e), t, d in zip(listed.iterrows(), (t1, t2), (c["a"], -c["a"])):
        assert abs(e["time_s"] - t) * c["freq"] <= T_CYC
        assert e["event"] == ("ON" if d > 0 else "OFF")
        assert abs(e["dp_w"] - d) <= _tol(d)


# ---------- F2: soft starts under slow wander; wander alone gives nothing ----------

SOFTW = [dict(p=float(RNG.uniform(150, 800)), rise=float(RNG.uniform(0.12, 0.5)), shape=_pick(("linear", "smooth")),
              base=float(RNG.uniform(300, 2000)), noise=_pick(("white", "lowfreq")), freq=_pick((60.0, 50.0)),
              seed=1300 + k) for k in range(40)]


def _wander_level(c):
    return 0.001 * c["base"] if c["noise"] == "lowfreq" else 1.0  # lowfreq: 0.1 % of the base, rms


def _soft_rows(c):
    t0 = 2.0
    listed = _run(components=[soft(c["p"], t0, c["rise"], c["shape"])], base_w=c["base"], freq=c["freq"],
                  noise=c["noise"], noise_level=_wander_level(c), seed=c["seed"])
    span = (listed["time_s"] >= t0 - 0.1) & (listed["time_s"] <= t0 + c["rise"] + 0.2)
    return listed, span, t0


@pytest.mark.parametrize("c", SOFTW, ids=[f"softw{k}_{c['noise']}" for k, c in enumerate(SOFTW)])
def test_r5_soft_start_never_wrong_direction_verified_or_elsewhere(c):
    listed, span, _ = _soft_rows(c)
    assert span.all(), _show(listed)
    assert (listed["event"] == "ON").all()
    assert (listed["status"] != VERIFIED).all()


def _soft_rate(noise):
    cases = [c for c in SOFTW if c["noise"] == noise]
    found = 0
    for c in cases:
        listed, span, t0 = _soft_rows(c)
        hit = listed[span & ((listed["dp_w"] - c["p"]).abs() <= np.maximum(5.0, 0.1 * c["p"]))]
        found += len(hit) > 0
    return found, len(cases)


def test_r5_soft_start_detection_rate_white_noise():
    found, n = _soft_rate("white")
    assert found / n >= 0.95, f"{found}/{n}"


def test_r5_soft_start_detection_rate_slow_wander():
    # documented limit (Round 5 report): under 0.1 % rms load wander a soft start whose levels are not
    # stable within the wander is not reported; the measured rate is printed in the assertion message
    found, n = _soft_rate("lowfreq")
    assert found / n >= 0.85, f"{found}/{n}"


WANDER = [dict(base=float(RNG.uniform(300, 3000)), level=_pick((0.001, 0.002, 0.004)), drift=_pick((0.0, 0.05, -0.05, 0.2)),
               freq=_pick((60.0, 50.0)), seed=1400 + k) for k in range(20)]


@pytest.mark.parametrize("c", WANDER, ids=[f"wander{k}" for k in range(len(WANDER))])
def test_r5_wander_and_drift_alone_give_no_rows(c):
    comps = [ramp(c["drift"] * c["freq"], 0.0, 6.0)] if c["drift"] else []
    listed = _run(components=comps, base_w=c["base"], freq=c["freq"], noise="lowfreq",
                  noise_level=c["level"] * c["base"], seed=c["seed"])
    assert len(listed) == 0, _show(listed)


DRIFTSOFT = [dict(p=float(RNG.uniform(60, 600)), rise=float(RNG.uniform(0.15, 0.5)), drift=_signed(0.02, 0.08),
                  base=float(RNG.uniform(300, 1500)), seed=1450 + k) for k in range(12)]


@pytest.mark.parametrize("c", DRIFTSOFT, ids=[f"driftsoft{k}" for k in range(len(DRIFTSOFT))])
def test_r5_soft_start_during_drift(c):
    t0 = 2.0
    listed = _run(components=[soft(c["p"], t0, c["rise"]), ramp(c["drift"] * 60, 0.5, 4.5)],
                  base_w=c["base"] + 20, seed=c["seed"])
    assert len(listed) == 1, _show(listed)
    e = listed.iloc[0]
    assert e["event"] == "ON" and e["status"] != VERIFIED
    assert t0 - 0.1 <= e["time_s"] <= t0 + c["rise"] / 2
    assert abs(e["dp_w"] - c["p"]) <= max(5.0, 0.1 * c["p"]) + abs(c["drift"]) * 60 * c["rise"]


# ---------- F3: Verified magnitudes ----------

TWOSTEP = [dict(a=float(RNG.uniform(15, 60)), b=float(RNG.uniform(100, 400)), gap=int(RNG.integers(2, 6)),
                sign=_pick((1, -1)), small_first=_pick((True, False)), base=float(RNG.uniform(200, 1500)),
                t1=float(RNG.uniform(1.8, 3.0)), seed=1500 + k) for k in range(16)]


@pytest.mark.parametrize("c", TWOSTEP, ids=[f"twostep{k}" for k in range(len(TWOSTEP))])
def test_r5_two_same_direction_switches_never_verified_as_their_sum(c):
    s = c["sign"]
    t1, t2 = c["t1"], c["t1"] + c["gap"] / 60
    if c["small_first"]:
        d1, d2 = s * c["a"], s * c["b"]
    else:
        d1, d2 = s * c["b"], s * c["a"]
    base = c["base"] + (c["a"] + c["b"]) * (s < 0)
    listed = _run(components=[step(d1, t1), step(d2, t2)], base_w=base, seed=c["seed"])
    assert len(listed) >= 1
    assert abs(listed["dp_w"].sum() - (d1 + d2)) <= max(6.0, 0.05 * (c["a"] + c["b"])), _show(listed)
    for _, e in listed[listed["status"] == VERIFIED].iterrows():
        assert any(abs(e["dp_w"] - d) <= _tol(d) for d in (d1, d2)), _show(listed)


RAMPW = [dict(d=_signed(15, 120), slope=_signed(0.1, 0.5), base=float(RNG.uniform(300, 2000)), level=_pick((0.0005, 0.001)),
              lead=float(RNG.uniform(0.05, 0.6)), ts=float(RNG.uniform(2.0, 3.2)), seed=1600 + k) for k in range(24)]


@pytest.mark.parametrize("c", RAMPW, ids=[f"rampw{k}" for k in range(len(RAMPW))])
def test_r5_verified_on_ramp_with_wander_or_late_ramp_start_is_accurate(c):
    # the ramp starts `lead` s before the switch (F3c), with slow wander (F3b)
    base = c["base"] + max(-c["d"], 0)
    listed = _run(components=[ramp(c["slope"] * 60, c["ts"] - c["lead"], 5.5), step(c["d"], c["ts"])], base_w=base,
                  noise="lowfreq", noise_level=c["level"] * c["base"], seed=c["seed"])
    near = listed[(listed["time_s"] - c["ts"]).abs() * 60 <= T_CYC]
    assert len(near) == 1, _show(listed)
    e = near.iloc[0]
    assert e["event"] == ("ON" if c["d"] > 0 else "OFF")
    if e["status"] == VERIFIED:
        assert abs(e["dp_w"] - c["d"]) <= _tol(c["d"]), _show(listed)


# ---------- F4: frequency offsets, large bases, harmonics ----------

FREQ = [dict(freq=f, d=_signed(40, 2000) if k % 3 else _signed(40, 120), base=float(RNG.uniform(3000, 5000)),
             q=float(RNG.uniform(0, 0.5)), noise=_pick(("white", "spread")), ts=float(RNG.uniform(1.5, 3.5)), seed=1700 + k)
        for k, f in enumerate([49.97, 50.03, 59.95, 60.04] * 6)]


@pytest.mark.parametrize("c", FREQ, ids=[f"freq{k}_{c['freq']}" for k, c in enumerate(FREQ)])
def test_r5_frequency_offset_large_base_switch_measured(c):
    f0 = round(c["freq"])
    d = c["d"]
    load = (abs(d), c["q"] * abs(d), c["ts"], None) if d > 0 else (abs(d), c["q"] * abs(d), 0.0, c["ts"])
    listed = _run(loads=[load], base_w=c["base"], freq=f0, freq_offset=c["freq"] - f0, noise=c["noise"], seed=c["seed"])
    assert len(listed) == 1, _show(listed)
    e = listed.iloc[0]
    assert abs(e["time_s"] - c["ts"]) * c["freq"] <= T_CYC
    assert e["event"] == ("ON" if d > 0 else "OFF")
    assert abs(e["dp_w"] - d) <= max(6.0, 0.05 * abs(d)), _show(listed)
    if e["status"] == VERIFIED:
        assert abs(e["dp_w"] - d) <= _tol(d)


@pytest.mark.parametrize("freq", [49.97, 50.03, 59.95, 60.04])
@pytest.mark.parametrize("seed", [0, 1])
def test_r5_frequency_offset_large_base_no_switch_no_rows(freq, seed):
    f0 = round(freq)
    listed = _run(base_w=float(np.random.default_rng(seed).uniform(3000, 5000)), freq=f0, freq_offset=freq - f0,
                  noise="white", seed=1750 + seed)
    assert len(listed) == 0, _show(listed)


# ---------- F5: steep ramps with large and close switches ----------

STEEPJ = [dict(d1=_signed(300, 2500), d2=_signed(40, 2500), sep=int(RNG.integers(8, 30)), slope=_signed(0.8, 2.0),
               base=float(RNG.uniform(500, 2000)), t1=float(RNG.uniform(1.8, 2.8)), seed=1800 + k) for k in range(20)]


@pytest.mark.parametrize("c", STEEPJ, ids=[f"steepj{k}" for k in range(len(STEEPJ))])
def test_r5_steep_ramp_switches_each_have_one_row(c):
    t1, t2 = c["t1"], c["t1"] + c["sep"] / 60
    base = c["base"] + max(-c["d1"], 0) + max(-c["d2"], 0) + max(-c["slope"] * 60 * 3.5, 0)
    listed = _run(components=[ramp(c["slope"] * 60, 1.0, 4.5), step(c["d1"], t1), step(c["d2"], t2)], base_w=base,
                  seed=c["seed"])
    assert len(listed) == 2, _show(listed)  # no duplicates, no phantoms from re-alarms
    for t, d in ((t1, c["d1"]), (t2, c["d2"])):
        near = listed[(listed["time_s"] - t).abs() * 60 <= T_CYC]
        assert len(near) == 1, _show(listed)
        assert near.iloc[0]["event"] == ("ON" if d > 0 else "OFF")
        assert abs(near.iloc[0]["dp_w"] - d) <= max(6.0, 0.05 * abs(d)), _show(listed)


# ---------- Rounds 1-4 on new random draws ----------

MIXED = [dict(n=int(RNG.integers(2, 4)), base=float(RNG.uniform(100, 2000)), freq=_pick((60.0, 50.0)),
              noise=_pick(("white", "spread")), seed=1900 + k) for k in range(16)]


@pytest.mark.parametrize("c", MIXED, ids=[f"mixed{k}" for k in range(len(MIXED))])
def test_r5_well_separated_switches_one_row_each(c):
    rng = np.random.default_rng(c["seed"])
    times = 0.15 + np.sort(rng.choice(np.arange(10), c["n"], replace=False)) * 0.55  # incl. early switches
    ds = [float(rng.uniform(20, 800)) * (1 if rng.random() < 0.5 else -1) for _ in times]
    base = c["base"] + sum(max(-d, 0) for d in ds)
    listed = _run(components=[step(d, t) for d, t in zip(ds, times)], base_w=base, freq=c["freq"], noise=c["noise"],
                  seed=c["seed"])
    assert len(listed) == len(ds), _show(listed)
    for t, d in zip(times, ds):
        near = listed[(listed["time_s"] - t).abs() * c["freq"] <= T_CYC]
        assert len(near) == 1, _show(listed)
        e = near.iloc[0]
        assert e["event"] == ("ON" if d > 0 else "OFF")
        assert abs(e["dp_w"] - d) <= max(6.0, 0.05 * abs(d))
        if e["status"] == VERIFIED:
            assert abs(e["dp_w"] - d) <= _tol(d)


SMALLRAMP = [dict(d=_signed(10, 30), slope=_signed(0.05, 0.3), base=float(RNG.uniform(100, 800)),
                  ts=float(RNG.uniform(2.0, 3.0)), seed=1950 + k) for k in range(12)]


@pytest.mark.parametrize("c", SMALLRAMP, ids=[f"smallramp{k}" for k in range(len(SMALLRAMP))])
def test_r5_small_switch_on_ramp(c):
    base = c["base"] + max(-c["d"], 0) + 60
    listed = _run(components=[ramp(c["slope"] * 60, 1.0, 4.5), step(c["d"], c["ts"])], base_w=base, seed=c["seed"])
    assert len(listed) <= 1, _show(listed)
    for _, e in listed.iterrows():  # if reported: at the switch, right direction, never a ramp-biased Verified row
        assert abs(e["time_s"] - c["ts"]) * 60 <= T_CYC
        assert e["event"] == ("ON" if c["d"] > 0 else "OFF")
        if e["status"] == VERIFIED:
            assert abs(e["dp_w"] - c["d"]) <= _tol(c["d"])


RUNUP5 = [dict(p=float(RNG.uniform(200, 1200)), mult=float(RNG.uniform(2.5, 6)), plateau=float(RNG.uniform(0.05, 0.25)),
               tau=float(RNG.uniform(0.1, 0.3)), off_after=_pick((None, 0.15, 0.3)), base=float(RNG.uniform(50, 800)),
               seed=2000 + k) for k in range(12)]


@pytest.mark.parametrize("c", RUNUP5, ids=[f"runup{k}" for k in range(len(RUNUP5))])
def test_r5_run_up_and_off_during_run_up(c):
    t0 = 2.0
    comp = run_up(c["p"], t0, c["mult"], c["plateau"], c["tau"])
    if c["off_after"] is not None:  # switched off while the run-up power is still decaying
        t_off = t0 + c["plateau"] + c["off_after"]
        comps = [lambda t, f=comp, t_off=t_off: f(t) * (t < t_off)]
    else:
        comps, t_off = [comp], None
    listed = _run(components=comps, base_w=c["base"], seed=c["seed"])
    on = listed[(listed["time_s"] - t0).abs() * 60 <= T_CYC]
    assert len(on) == 1 and on.iloc[0]["event"] == "ON", _show(listed)
    assert (listed["status"] != VERIFIED).all() or t_off is not None
    if t_off is not None:  # the OFF is reported at its time, as an OFF
        off = listed[(listed["time_s"] - t_off).abs() * 60 <= T_CYC]
        assert len(off) == 1 and off.iloc[0]["event"] == "OFF", _show(listed)
    assert (listed["time_s"] >= t0 - T_CYC / 60).all()


SHAPES5 = ([("osc", dict(a=float(RNG.uniform(10, 120)), period=float(RNG.uniform(0.6, 2.0)))) for _ in range(6)]
           + [("expo", dict(d=_signed(20, 300), tau=float(RNG.uniform(0.05, 0.3)))) for _ in range(6)])


@pytest.mark.parametrize("kind, par", SHAPES5, ids=[f"{k}{j}" for j, (k, _) in enumerate(SHAPES5)])
def test_r5_oscillation_and_exponential_never_verified(kind, par):
    seed = 2100 + int(par["tau" if kind == "expo" else "period"] * 1000)
    if kind == "osc":
        listed = _run(components=[oscillation(par["a"], par["period"], 1.0, 2)], base_w=400, noise="lowfreq",
                      noise_level=0.4, seed=seed)
        kinks = np.array([1.0, 1.0 + 2 * par["period"]])
        assert all(np.abs(kinks - t).min() * 60 <= T_CYC for t in listed["time_s"]), _show(listed)
    else:
        listed = _run(components=[expo(par["d"], 2.0, par["tau"])], base_w=400 + max(-par["d"], 0), seed=seed)
        assert len(listed) <= 1
        assert (np.sign(listed["dp_w"]) == np.sign(par["d"])).all()
    assert (listed["status"] != VERIFIED).all(), _show(listed)
