from pathlib import Path
p = Path("src/phase2/jumps.py"); s = p.read_text(encoding="utf-8")
def rep(old, new):
    global s
    assert old in s, old
    s = s.replace(old, new)
rep('''        s = np.abs(k) - np.maximum(0.0, np.abs(bias) - gate * sd_b)''', '''        s = np.abs(k) - np.maximum(0.0, np.abs(bias) - gate * sd_b)
        s = s - GAP_PENALTY * (g - 1) * np.abs(k)  # prefer the shortest transition that explains the jump''')
rep('''For each c the gap with the largest S is kept (ties: the smallest gap).''', '''For each c the gap with the largest S is kept; S is reduced by GAP_PENALTY * (g - 1) * |K| so that,
when several gaps explain the same step equally, the shortest transition (the switch cycle) wins.''')
rep('''import numpy as np
''', '''import numpy as np

GAP_PENALTY = 0.02  # 2 % of |K| per extra transition cycle: tie-break only, far below min ΔP effects
''')
p.write_text(s, encoding="utf-8")
p = Path("src/phase2/events.py"); s = p.read_text(encoding="utf-8")
rep('''                             abrupt_dp_w=float(k_p[x2]), pre_start=x2 - cfg.fit_cycles, pre_end=x2,
                             post_start=x2 + gx, post_end=x2 + gx + cfg.fit_cycles, status=SPLIT_STATUS))''',
'''                             abrupt_dp_w=float(k_p[x2]), pre_start=x2 - gx + 1 - cfg.fit_cycles,
                             pre_end=x2 - gx + 1, post_start=x2 + 1, post_end=x2 + 1 + cfg.fit_cycles,
                             status=SPLIT_STATUS))''')
p.write_text(s, encoding="utf-8")
