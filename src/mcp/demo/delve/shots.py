"""shots: frames of the idle script on the host, side by side: python3 shots.py out name f1 f2 ... [--x0 --y0 --w --h --k]"""
import sys, os
import numpy as np
import delve as D, art as A
from stage0 import png
out, name = sys.argv[1], sys.argv[2]
opts = {a.split("=")[0][2:]: int(a.split("=")[1]) for a in sys.argv[3:] if a.startswith("--")}
fs = [int(a) for a in sys.argv[3:] if not a.startswith("--")]
x0, y0, w, h, k = opts.get("x0", 0), opts.get("y0", 0), opts.get("w", 320), opts.get("h", 200), opts.get("k", 2)
H = D.Host()
shots = []
for f in range(max(fs) + 1):
    H.frame()
    if f in fs:
        fb = D.compose(H)[y0:y0 + h, x0:x0 + w]
        shots.append(np.pad(np.kron(A.PAL[fb], np.ones((k, k, 1), np.uint8)), ((0, 2), (0, 2), (0, 0))))
        print(f, "player", H.px[0], H.py[0], "health", H.health, "aim", H.aim, "alive", H.alive, "blasts", H.blasts)
cols = 3
while len(shots) % cols:
    shots.append(np.zeros_like(shots[0]))
png(os.path.join(out, name), np.concatenate([np.concatenate(shots[i:i + cols], 1) for i in range(0, len(shots), cols)], 0))
