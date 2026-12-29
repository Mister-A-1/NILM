import sys, numpy as np
sys.argv = [sys.argv[0], sys.argv[1]]
exec(open(sys.argv[0].replace("b2_mech.py","b1_reaudit_synth.py")).read().split("NZ = dict")[0])
from phase2.features import cycle_features
from phase2.cusum import detect_changes
from phase2.events import verify_events
def mech(name, **kw):
    v, i, fs = make(**kw)
    f, win = cycle_features(v, i, fs)
    c, info = detect_changes(f["p_w"].to_numpy())
    ev, _ = verify_events(f, c, info["sigma_w"], fs, win["consistent"])
    print("==", name); print(c.to_string())
    print(ev[["cusum_change_cycle","change_cycle","pre_start","pre_end","post_start","post_end","dp_w","abrupt_dp_w","status"]].to_string())
    return f
f = mech("+300W step at 2.5 (cycle ~150) in 0->60/3s ramp", loads=[(100,0,0,None),(300,0,2.5071,None)], ramps=[(0,60,1.0,4.0)])
p = f["p_w"].to_numpy(); print("P[128:160]", np.round(p[128:160],1))
mech("+20W step at 3.0 (cycle ~180) on 0.1 W/cyc drift", drift=6.0, loads=[(20,0,3.0071,None)])
mech("inrush 300 + 30W 18 cyc later", loads=[(100,0,0,None),(30,0,2.3071,None)], inrush=[(300, 2.0071, 5, 0.1)])
