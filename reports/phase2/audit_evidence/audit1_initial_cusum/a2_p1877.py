import sys, numpy as np
from pathlib import Path
d = Path(sys.argv[1]); v = np.load(d/"v1877.npy"); i = np.load(d/"i1877.npy"); fs = 30000.0
vc = v - v.mean()
z = np.flatnonzero((vc[:-1] < 0) & (vc[1:] >= 0)) + 1
# dedupe by min gap 30000/70
k=[z[0]]
for x in z[1:]:
    if x-k[-1] >= fs/70: k.append(x)
z=np.array(k); print("crossings", z.size, "dedup removed", 0)
P = np.array([np.mean(v[a:b]*i[a:b]) for a,b in zip(z[:-1], z[1:])])
I = np.array([np.sqrt(np.mean(i[a:b]**2)) for a,b in zip(z[:-1], z[1:])])
print("n cycles", P.size, "mean P", P.mean().round(3), "period", np.median(np.diff(z)), "freq", fs/np.mean(np.diff(z)))
rep = [(1.3579,"ON",51.5),(2.9421,"ON",67.93),(4.4429,"OFF",-14.03),(5.6603,"OFF",-48.61),(7.1111,"OFF",-43.67)]
for t,e,dp in rep:
    c = int(np.searchsorted(z[:-1], round(t*fs), side="right")-1)
    pre = np.median(P[c-13:c-3]); post = np.median(P[c+3:c+13])
    pre30 = np.median(P[c-35:c-5]); post60 = np.median(P[c+30:c+60])
    print(f"t={t} cyc={c} start_sample={z[c]} {e} rep dP={dp}  own med(post[c+3:c+13])-med(pre)={post-pre:.2f} longwin(post c+30..60 - pre c-35..-5)={post60-pre30:.2f}")
np.set_printoptions(linewidth=200, precision=1, suppress=True)
for a,b in ((60,100),(215,330)):
    print(f"P[{a}:{b}]", P[a:b])
print("sigma diffP", 1.4826*np.median(np.abs(np.diff(P)-np.median(np.diff(P))))/np.sqrt(2))
