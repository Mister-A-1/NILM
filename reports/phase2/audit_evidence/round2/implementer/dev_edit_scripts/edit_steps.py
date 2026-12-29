from pathlib import Path
p = Path("tests/phase2/p2_steps.py"); s = p.read_text(encoding="utf-8")
def rep(old, new):
    global s
    assert old in s, old
    s = s.replace(old, new)
rep('''                  i_noise=0.0, v_noise=0.0, jitter=0.0, seed=0, ramps=()):''',
    '''                  i_noise=0.0, v_noise=0.0, jitter=0.0, seed=0, ramps=(), soft=(), inrush=(), drift=None):''')
rep('''    no step). i_noise''', '''    no step). soft = [(irms_A, t0_s, rise_s), ...] is a resistive load whose current rises linearly from
    0 to irms_A over rise_s (soft start). inrush = [(irms_A, t0_s, mult, tau_s), ...] is a resistive
    load switched on at t0 whose current starts at mult * irms_A and decays exponentially (time
    constant tau_s) to irms_A. drift = (irms_A_per_s, irms0_A) adds a resistive load whose current
    grows linearly in time from irms0 (slow background drift). i_noise''')
rep('''    if jitter:''', '''    unit = np.sqrt(2) * np.sin(w * t + p0)
    for irms, t0, rise in soft:
        i += irms * np.clip((t - t0) / rise, 0.0, 1.0) * unit
    for irms, t0, mult, tau in inrush:
        i += (t >= t0) * irms * (1 + (mult - 1) * np.exp(-np.maximum(t - t0, 0.0) / tau)) * unit
    if drift is not None:
        rate, irms0 = drift
        i += (irms0 + rate * t) * unit
    if jitter:''')
p.write_text(s, encoding="utf-8")
