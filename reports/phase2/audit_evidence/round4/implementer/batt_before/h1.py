import sys, itertools, collections
sys.path.insert(0, sys.argv[1]); from gen3 import run, fmt
from pathlib import Path
OUT = Path(sys.argv[1]) / "h1.xlsx"
NZ = dict(si=0.05, sv=0.3)
lines, stats = [], collections.Counter()
lost = []
for D, sgn, slope, base, pos in itertools.product((10, 20, 30, 100, 300), (1, -1), (0.05, 0.2, 0.5, -0.05, -0.2, -0.5), (50, 100, 300), ("early", "mid", "late")):
    ts = {"early": 1.3071, "mid": 2.5071, "late": 3.7071}[pos]
    mag = abs(slope)*180
    ramp = (0, mag, 1.0, 4.0) if slope > 0 else (mag, 0, 1.0, 4.0)
    load = (D, 0, ts, None) if sgn > 0 else (D, 0, 0, ts)
    for noisy in (False, True):
        if noisy and base != 100: continue
        r = run(OUT, expect=[(ts, sgn*D)], loads=[(base, 0, 0, None), load], ramps=[ramp], **(NZ if noisy else {}))
        x = r["res"][0]
        key = "noisy" if noisy else "clean"
        stats[(key, "total")] += 1
        if not x["found"]:
            stats[(key, "missed")] += 1; lost.append((D*sgn, slope, base, pos, key, x["why"]))
        else:
            stats[(key, x["status"].split(":")[0])] += 1
            if not x["dir_ok"]: stats[(key, "wrong_dir")] += 1; lost.append((D*sgn, slope, base, pos, key, "WRONG DIR " + x["status"] + f" dP={x['dp_got']:.2f}"))
            if abs(x["t_err"]) > 2: stats[(key, "t>2")] += 1
        stats[(key, "extras")] += len(r["extras"])
        if r["pause_actual"] != r["pause_reported"] or not r["rows_ok"]: stats[(key, "summary_mismatch")] += 1
        lines.append(fmt(f"D={sgn*D:+d} slope={slope:+.2f} base={base} pos={pos} {key}", r))
open(Path(sys.argv[1]) / "h1_out.txt", "w", encoding="utf-8").write("\n".join(lines))
print(dict(stats)); print("LOST / WRONG:", len(lost))
for l in lost: print("  ", l)
