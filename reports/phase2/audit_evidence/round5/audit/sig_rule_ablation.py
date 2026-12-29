"""Item 6: effect of the round-5 K-scatter significance rule in WHITE noise. Same scenes run with the rule as shipped and with
it neutralised in-process (phase2.events.WANDER_MARGIN monkeypatched to 1e-9; no file is changed). Steps of k * sigma_hat."""
import sys, itertools, numpy as np
D0 = sys.argv[1]; sys.argv = [sys.argv[0], D0, "FLOOR"]
exec(open(D0 + "/r4rerun/r4grid.py", encoding="utf-8").read().split("NZ = (")[0].replace('R = np.random.default_rng({"RAMPJ": 1, "HOLD": 2, "PAIR": 3, "SLOWN": 4, "SOFT": 5, "SOFT2": 6}[FAM] + 4040)', '').replace('OUT = D0 / f"tmp_{FAM}.xlsx"', 'OUT = D0 / "tmp_abl.xlsx"'))
import phase2.events as E
SHIP = E.WANDER_MARGIN; rng = np.random.default_rng(606); res = {}
for base, f in itertools.product((50, 300, 1000, 3000), (60.05, 49.97)):
    v, i, fs = make(f=f, V=127.0, base=base, noise="white", nlev=3.0, seed=base); s0 = disaggregate(v, i, fs, OUT)["cusum"]["sigma_w"]
    for mult, rep, sgn in itertools.product((9, 10, 11, 12, 14), range(4), (1, -1)):
        D = mult * s0; ts = float(rng.uniform(1.5, 4.5)); load = (D, 0, ts, None) if sgn > 0 else (D, 0, 0, ts)
        v, i, fs = make(f=f, V=127.0, base=base, loads=[load], noise="white", nlev=3.0, seed=int(rng.integers(1e9)))
        for mode, wm in (("shipped", SHIP), ("rule_off", 1e-9)):
            E.WANDER_MARGIN = wm; ev = disaggregate(v, i, fs, OUT)["events"]; L = ev[~ev.status.str.startswith("Rejected")]
            hit = bool(((L.time_s - ts).abs() * f <= 3).any()); extra = int(((L.time_s - ts).abs() * f > 3).sum())
            k = (mode, mult); a = res.setdefault(k, [0, 0, 0]); a[0] += hit; a[1] += 1; a[2] += extra
E.WANDER_MARGIN = SHIP; OUT.unlink(missing_ok=True)
for mult in (9, 10, 11, 12, 14):
    s, o = res[("shipped", mult)], res[("rule_off", mult)]
    print(f"step = {mult} sigma: detected shipped {s[0]}/{s[1]} (extra rows {s[2]}), rule neutralised {o[0]}/{o[1]} (extra rows {o[2]})")
