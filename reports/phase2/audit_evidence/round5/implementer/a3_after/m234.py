import sys, collections
sys.path.insert(0, sys.argv[1]); from gen3 import run, fmt
from pathlib import Path
D0 = Path(sys.argv[1]); OUT = D0 / "m.xlsx"
NZ = dict(si=0.05, sv=0.3); NZ2 = dict(si=0.15, sv=0.5)
L = []
def rec(name, r): L.append(fmt(name, r)); return r

# ---------- M2: soft starts vs ramps ----------
conf = collections.Counter()
for P in (10, 50, 300):
    for dur in (0.2, 0.3, 0.4, 0.5):
        for nz, kw in (("clean", {}), ("n1s0", dict(seed=0, **NZ)), ("n1s1", dict(seed=1, **NZ)), ("n1s2", dict(seed=2, **NZ)), ("n2s0", dict(seed=0, **NZ2))):
            # genuine soft start (switch with soft rise)
            r = rec(f"M2 soft {P}W {dur}s {nz}", run(OUT, expect=[(2.0071, P)], loads=[(200, 0, 0, None)], soft=[(P, 2.0071, dur)], tol_cyc=3, **kw))
            x = r["res"][0]; conf[("soft", P, dur, "listed" if x["found"] else "missed")] += 1
            if r["extras"]: conf[("soft", P, dur, "extra")] += len(r["extras"])
            # background drift shapes of similar size/duration that are NOT switches:
            # (a) exponential approach (thermal), tau = dur/3
            r = rec(f"M2 expo-drift {P}W tau={dur/3:.3f} {nz}", run(OUT, loads=[(200, 0, 0, None)], expo=[(P, 2.0071, dur/3)], **kw))
            conf[("expo", P, dur, "listed" if r["extras"] else "not")] += 1
            # (b) same-size ramp embedded in slow drift (continuing slope before and after)
            r = rec(f"M2 ramp-in-drift {P}W {dur}s {nz}", run(OUT, loads=[(200, 0, 0, None)], ramps=[(0, P, 2.0071, 2.0071 + dur), (0, 0.05*240, 0.5, 4.5)], **kw))
            conf[("ramp_in_drift", P, dur, "listed" if r["extras"] else "not")] += 1
            # (c) one half-period of a slow wobble (rise then fall back), amplitude P/2, period 4*dur
            r = rec(f"M2 wobble A={P/2}W period={4*dur}s {nz}", run(OUT, loads=[(200, 0, 0, None)], wobble=[(P/2, 4*dur, 1.5, 1.5 + 8*dur)], **kw))
            conf[("wobble", P, dur, "listed" if r["extras"] else "not")] += 1
            # (d) longer ramp same size, 2x the bound (0.8-1.0 s)
            r = rec(f"M2 ramp {P}W {2*dur}s {nz}", run(OUT, loads=[(200, 0, 0, None)], ramps=[(0, P, 2.0071, 2.0071 + 2*dur)], **kw))
            conf[("ramp2x", P, dur, "listed" if r["extras"] else "not")] += 1
print("M2 confusion:")
for k in sorted(conf, key=str): print("  ", k, conf[k])

# ---------- M3: switch during inrush settling ----------
m3 = []
for nz, kw in (("clean", {}), ("noisy", dict(seed=1, **NZ))):
    for sep in (10, 14, 18, 25, 40):
        for D2 in (10, 30, 100):
            for sgn in (1, -1):
                t2 = 2.0071 + sep/60
                loads = [(100, 0, 0, None)] + ([(D2, 0, t2, None)] if sgn > 0 else [(D2, 0, 0, t2)])
                r = rec(f"M3 inrush300 + {sgn*D2:+d}W at +{sep}cyc {nz}", run(OUT, expect=[(2.0071, 300), (t2, sgn*D2)], loads=loads, inrush=[(300, 2.0071, 5, 0.1)], **kw))
                a, b = r["res"]
                m3.append((nz, sep, sgn*D2, a["found"] and a["status"], b["found"] and b["status"], a.get("dp_got"), b.get("dp_got"), b.get("why")))
print("\nM3 (nz, sep, D2, main_status, second_status, main_dP, second_dP, second_why):")
for row in m3: print("  ", row)

# ---------- M4: long inrush tails ----------
m4 = []
for nzn, kw in (("clean", {}), ("n1", dict(seed=2, **NZ)), ("n2", dict(seed=2, **NZ2))):
    for tau in (0.2, 0.3, 0.4):
        for P in (100, 400, 1000):
            r = rec(f"M4 tail {P}W tau={tau} {nzn}", run(OUT, T=6.0, expect=[(1.5071, P)], loads=[(100, 0, 0, None)], inrush=[(P, 1.5071, 4, tau)], **kw))
            fo = [e for e in r["extras"]]
            # genuine OFF of the separate 100 W base load during the tail (+0.3 s) and after it (+2.5 s)
            r2 = rec(f"M4 tail {P}W tau={tau} + OFF100 during {nzn}", run(OUT, T=6.0, expect=[(1.5071, P), (1.8071, -100)], loads=[(100, 0, 0, 1.8071)], inrush=[(P, 1.5071, 4, tau)], **kw))
            r3 = rec(f"M4 tail {P}W tau={tau} + OFF100 after {nzn}", run(OUT, T=6.0, expect=[(1.5071, P), (4.0071, -100)], loads=[(100, 0, 0, 4.0071)], inrush=[(P, 1.5071, 4, tau)], **kw))
            m4.append((nzn, tau, P, r["res"][0]["found"] and r["res"][0]["status"], len(fo), [round(e["dp"], 1) for e in fo],
                       r2["res"][1]["found"] and r2["res"][1]["status"], r2["res"][1].get("why"), len(r2["extras"]),
                       r3["res"][1]["found"] and r3["res"][1]["status"], len(r3["extras"])))
print("\nM4 (nz, tau, P, ON_status, n_extra, extra_dPs, OFF_during_status, why, extras, OFF_after_status, extras):")
for row in m4: print("  ", row)
open(D0 / "m234_out.txt", "w", encoding="utf-8").write("\n".join(L))
