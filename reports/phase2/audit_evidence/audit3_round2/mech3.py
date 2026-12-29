import sys; sys.path.insert(0, sys.argv[1]); from gen3 import make
import numpy as np, pandas as pd
from phase2.features import cycle_features
from phase2.cusum import detect_changes
from phase2.events import verify_events, VerifyConfig
from phase2.jumps import jump_statistics
pd.set_option("display.width", 250); pd.set_option("display.max_colwidth", 70)
def mech(name, **kw):
    v, i, fs = make(**kw); f, win = cycle_features(v, i, fs)
    c, info = detect_changes(f["p_w"].to_numpy())
    ev, _ = verify_events(f, c, info["sigma_w"], fs, win["consistent"])
    print("==", name, "sigma", round(info["sigma_w"], 3), "skipped", info["settling_cycles_skipped"]); print(c.to_string())
    print(ev[["cusum_change_cycle","change_cycle","time_s","dp_w","abrupt_dp_w","pre_start","post_start","status"]].to_string())
    return f
cfg = VerifyConfig()
f = mech("+30W mid of +0.5W/cyc ramp base100", loads=[(100,0,0,None),(30,0,2.5071,None)], ramps=[(0,90,1.0,4.0)])
p = f["p_w"].to_numpy(); c0 = int(np.searchsorted(f["time_s"], 2.5071) - 1)
k, s, g = jump_statistics(p, cfg.fit_cycles, cfg.max_jump_gap, 0.0, cfg.curvature_gate)
print("step cycle", c0, "P", np.round(p[c0-4:c0+5], 2)); print("K", np.round(k[c0-2:c0+3], 2), "S", np.round(s[c0-2:c0+3], 2))
mech("+10W mid of -0.5 ramp base100", loads=[(100,0,0,None),(10,0,2.5071,None)], ramps=[(90,0,1.0,4.0)])
mech("-100W early of -0.5 ramp base100 noisy", loads=[(100,0,0,None),(100,0,0,1.3071)], ramps=[(90,0,1.0,4.0)], si=0.05, sv=0.3)
