import sys, collections
sys.path.insert(0, sys.argv[1]); from gen3 import run
from pathlib import Path
OUT = Path(sys.argv[1]) / "w.xlsx"; NZ = dict(si=0.05, sv=0.3)
print("A_W period_s noise -> runs_with_listed_events / runs ; listed statuses")
for A in (10, 25, 50):
    for per in (0.8, 1.2, 1.6, 2.0):
        for nz in ("clean", "noisy"):
            hit, st = 0, collections.Counter()
            seeds = range(4) if nz == "noisy" else [0]
            for sd in seeds:
                r = run(OUT, T=6.0, loads=[(200, 0, 0, None)], wobble=[(A, per, 1.0, 5.0)], seed=sd, **(NZ if nz == "noisy" else {}))
                hit += bool(r["extras"])
                for e in r["extras"]: st[e["status"].split(" over")[0]] += 1
            print(f"{A:4} {per:4} {nz:6} -> {hit}/{len(seeds)}  {dict(st)}")
