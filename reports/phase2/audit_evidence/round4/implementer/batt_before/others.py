import sys, collections
sys.path.insert(0, sys.argv[1]); from gen3 import run, fmt
from pathlib import Path
D0 = Path(sys.argv[1]); OUT = D0 / "o.xlsx"
NZ = dict(si=0.05, sv=0.3); NZ2 = dict(si=0.15, sv=0.5)
def show(name, r): print(fmt(name, r))
print("=== events 3 cycles apart")
show("ON300 + ON200 3cyc", run(OUT, expect=[(2.0071, 300), (2.0571, 200)], loads=[(100,0,0,None),(300,0,2.0071,None),(200,0,2.0571,None)]))
show("ON300 + OFF100 3cyc", run(OUT, expect=[(2.0071, 300), (2.0571, -100)], loads=[(100,0,0,2.0571),(300,0,2.0071,None)]))
show("ON30 + ON20 3cyc", run(OUT, expect=[(2.0071, 30), (2.0571, 20)], loads=[(100,0,0,None),(30,0,2.0071,None),(20,0,2.0571,None)]))
show("ON300 + OFF300(other) 3cyc (net 0)", run(OUT, expect=[(2.0071, 300), (2.0571, -300)], loads=[(300,0,0,2.0571),(300,0,2.0071,None),(100,0,0,None)]))
for gap in (5, 6, 7, 8, 9, 12):
    show(f"ON300 + ON100 gap {gap}", run(OUT, expect=[(2.0071, 300), (2.0071+gap/60, 100)], loads=[(100,0,0,None),(300,0,2.0071,None),(100,0,2.0071+gap/60,None)]))
print("\n=== first-cycle limit")
for t0 in (0.001, 0.01, 0.02, 0.03):
    r = run(OUT, expect=[(t0, 300)], loads=[(100,0,0,None),(300,0,t0,None)]); show(f"ON300 at {t0}", r); print("   summary:", r["summ"]["Initial reference start"])
print("\n=== H1b: step position relative to CUSUM alarm on 0.1 W/cyc drift")
cnt = collections.Counter()
for D in (20, -20, 100, -100):
    for k in range(-5, 31):
        ts = 3.0071 + k/60
        load = (abs(D), 0, ts, None) if D > 0 else (abs(D), 0, 0, ts)
        r = run(OUT, expect=[(ts, D)], drift=6.0, loads=[load])
        x = r["res"][0]
        cnt[(D, "found" if x["found"] else "MISSED")] += 1
        if not x["found"] or not x["dir_ok"] or r["extras"] or r["pause_actual"] != r["pause_reported"]:
            show(f"  D={D} k={k}", r)
print(dict(cnt))
print("\n=== H1c: step after inrush, near end of monitoring pause")
for d in (45, 55, 62, 70):
    for D in (30, -30):
        t2 = 2.0071 + d/60
        loads = [(100,0,0,None)] + ([(30,0,t2,None)] if D > 0 else [(30,0,0,t2)])
        show(f"inrush400 tau.15 + {D:+d}W at +{d}cyc", run(OUT, expect=[(2.0071, 400), (t2, D)], loads=loads, inrush=[(400, 2.0071, 5, 0.15)]))
print("\n=== 10 W soft start vs base load")
for base in (50, 100, 200, 500):
    for dur in (0.2, 0.3, 0.4):
        show(f"soft10 base{base} {dur}s", run(OUT, expect=[(2.0071, 10)], loads=[(base,0,0,None)], soft=[(10, 2.0071, dur)], tol_cyc=3))
print("\n=== small steps, heavier noise si=0.15")
c = collections.Counter()
for dp in (6, 8, 10, 15, 20):
    for seed in range(5):
        r = run(OUT, expect=[(2.0071, dp), (4.0119, -dp)], loads=[(300,50,0,None),(dp,0,2.0071,4.0119)], seed=seed, **NZ2)
        for x in r["res"]: c[(dp, x["found"] and x["status"])] += 1
        c[(dp, "extras")] += len(r["extras"])
for k in sorted(c, key=str): print("  ", k, c[k])
print("\n=== 50 / 59.95 Hz on hard cases")
for f in (50.0, 59.95):
    show(f"{f}Hz +30W step mid 0.33 W/cyc ramp base 100", run(OUT, f=f, expect=[(2.5071, 30)], loads=[(100,0,0,None),(30,0,2.5071,None)], ramps=[(0, 60*f/60*1.0, 1.0, 4.0)]))
    show(f"{f}Hz inrush300 + 30W at +18cyc", run(OUT, f=f, expect=[(2.0071, 300), (2.0071+18/f, 30)], loads=[(100,0,0,None),(30,0,2.0071+18/f,None)], inrush=[(300, 2.0071, 5, 0.1)]))
    show(f"{f}Hz small 8W noisy", run(OUT, f=f, expect=[(2.0071, 8), (4.0119, -8)], loads=[(300,0,0,None),(8,0,2.0071,4.0119)], seed=3, **NZ))
