import sys, numpy as np, pandas as pd
sys.path.insert(0, 'src')
src = open(r'C:/Users/Lenovo/AppData/Local/Temp/claude/7e41250e0cd34b5a/f0fd9a93-af73-4fa3-ab03-372e95ef93cc/scratchpad/audit/b1_reaudit_synth.py', encoding='utf-8').read().split('NZ = dict')[0]
sys.argv = ['x', r'C:/Users/Lenovo/AppData/Local/Temp/claude/7e41250e0cd34b5a/f0fd9a93-af73-4fa3-ab03-372e95ef93cc/scratchpad/engineer/run_b1']; exec(src)
from phase2.features import cycle_features
from phase2.cusum import detect_changes
from phase2.events import verify_events
from phase2.jumps import jump_statistics
pd.set_option('display.width', 250); pd.set_option('display.max_columns', 30); pd.set_option('display.max_colwidth', 80)
def mech(name, show=None, **kw):
    v, i, fs = make(**kw)
    f, win = cycle_features(v, i, fs)
    c, info = detect_changes(f['p_w'].to_numpy())
    ev, _ = verify_events(f, c, info['sigma_w'], fs, win['consistent'])
    print('==', name, 'sigma', round(info['sigma_w'], 3)); print(c.to_string())
    print(ev[['cusum_change_cycle','change_cycle','time_s','pre_start','pre_end','post_start','post_end','dp_w','abrupt_dp_w','status']].round(2).to_string())
    if show:
        p = f['p_w'].to_numpy(); K, Sg, G = jump_statistics(p, 4, 3, info['sigma_w'], 3.0)
        a, b = show; print('P', np.round(p[a:b], 2)); print('K', np.round(K[a:b], 2)); print('S', np.round(Sg[a:b], 2)); print('G', G[a:b])
    return f
exec(open(r'C:/Users/Lenovo/AppData/Local/Temp/claude/7e41250e0cd34b5a/f0fd9a93-af73-4fa3-ab03-372e95ef93cc/scratchpad/engineer/dbg_cases.py').read())
