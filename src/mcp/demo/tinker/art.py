"""art: TINKER's palette, its blueprint sheet and its small pictures, all from code.

    python3 art.py [outdir]       out/art.png: the sheet, the pictures enlarged, the palette
"""
import os, sys
import numpy as np

W, H = 320, 200
COLOURS = [("none", (0, 0, 0)),
           ("sheet", (16, 34, 70)), ("grid", (24, 48, 92)), ("grid2", (36, 66, 120)),
           ("wall", (150, 170, 200)), ("frame", (110, 130, 165)), ("post", (80, 100, 140)),
           ("plank", (205, 150, 80)), ("domino", (236, 228, 205)), ("crate", (170, 110, 55)),
           ("lever", (230, 120, 50)), ("catapult", (220, 70, 60)), ("pivot", (250, 220, 110)),
           ("ball", (220, 60, 50)), ("ball_l", (255, 160, 140)), ("ball_d", (130, 25, 25)),
           ("light", (240, 240, 250)), ("light_l", (255, 255, 255)), ("light_d", (150, 160, 190)),
           ("goal", (90, 210, 110)), ("ink", (10, 14, 24)), ("text", (230, 235, 245))]
C = {name: i for i, (name, _) in enumerate(COLOURS)}


def palette():
    pal = np.zeros((256, 3), np.uint8)
    for i, (_, rgb) in enumerate(COLOURS):
        pal[i] = rgb
    return pal


PAL = palette()


def sheet():
    """the blueprint: a line every 8 pixels, a brighter one every 40"""
    img = np.full((H, W), C["sheet"], np.uint8)
    img[::8, :] = C["grid"]
    img[:, ::8] = C["grid"]
    img[::40, :] = C["grid2"]
    img[:, ::40] = C["grid2"]
    return img


def disc(r, body, light, dark):
    """a ball of radius r: (2r + 1) square, lit from the top left, 0 outside"""
    n = 2 * r + 1
    y, x = np.mgrid[:n, :n] - r
    d = x * x + y * y
    img = np.zeros((n, n), np.uint8)
    img[d <= r * r + r // 2] = C[body]
    img[(d <= r * r + r // 2) & (x + y >= r)] = C[dark]
    img[((x + r // 3) ** 2 + (y + r // 3) ** 2) <= max(1, r // 3) ** 2] = C[light]
    return img


def icon(kind):
    """the tray's picture of a part, 14 x 14"""
    img = np.zeros((14, 14), np.uint8)
    img[0, :] = img[-1, :] = img[:, 0] = img[:, -1] = C["grid2"]
    if kind == "wall":
        for i in range(10):
            img[11 - i, 2 + i] = img[12 - i, 2 + i] = C["wall"]
    elif kind == "ball":
        b = disc(5, "ball", "ball_l", "ball_d")
        img[1:12, 1:12][b != 0] = b[b != 0]
    elif kind == "light ball":
        b = disc(4, "light", "light_l", "light_d")
        img[2:11, 2:11][b != 0] = b[b != 0]
    elif kind == "plank":
        img[6:8, 2:12] = C["plank"]
    elif kind == "domino":
        img[2:12, 5] = img[2:12, 8] = img[2, 5:9] = img[11, 5:9] = C["domino"]
    elif kind == "crate":
        img[3:11, 3] = img[3:11, 10] = img[3, 3:11] = img[10, 3:11] = C["crate"]
        for i in range(8):
            img[3 + i, 3 + i] = C["crate"]
    elif kind in ("lever", "catapult"):
        c = C[kind]
        for i in range(10):
            img[4 + i * 4 // 10, 2 + i] = c
        if kind == "catapult":
            img[5:9, 11] = c
        img[7, 7] = C["pivot"]
        img[8:13, 7] = C["post"]
    elif kind == "run":
        for i in range(8):
            img[3 + i // 2: 11 - i // 2, 4 + i] = C["goal"]
    elif kind == "stop":                                            # (over the run icon while it runs: no 0 inside)
        img[1:-1, 1:-1] = C["ink"]
        img[4:10, 4:10] = C["catapult"]
    return img


CURSOR = np.array([[1 if c == "#" else 2 if c == "o" else 0 for c in row] for row in (
    "o......", "oo.....", "o#o....", "o##o...", "o###o..", "o####o.", "o#####o", "o##oooo", "o#o....", "oo.....")], np.uint8)
CURSOR = np.where(CURSOR == 1, C["text"], np.where(CURSOR == 2, C["ink"], 0)).astype(np.uint8)
BALL = disc(5, "ball", "ball_l", "ball_d")
LIGHT = disc(4, "light", "light_l", "light_d")
PIVOT = np.array([[0, C["pivot"], 0], [C["pivot"], C["ink"], C["pivot"]], [0, C["pivot"], 0]], np.uint8)


if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    sys.path.insert(0, os.path.join(here, "..", "..", "mcp4"))
    from stage0 import png
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(here, "out")
    os.makedirs(out, exist_ok=True)
    big = lambda a, k=8: np.kron(PAL[a], np.ones((k, k, 1), np.uint8))
    row = np.concatenate([np.pad(big(p), ((0, 88 - p.shape[0] * 8), (0, 8), (0, 0))) for p in (BALL, LIGHT, PIVOT)], 1)
    sw = np.kron(PAL[:len(COLOURS)][None], np.ones((16, 16, 1), np.uint8))
    sh = np.kron(PAL[sheet()], np.ones((2, 2, 1), np.uint8))
    w = max(row.shape[1], sw.shape[1], sh.shape[1])
    pad = lambda a: np.pad(a, ((0, 4), (0, w - a.shape[1]), (0, 0)))
    png(os.path.join(out, "art.png"), np.concatenate([pad(row), pad(sw), pad(sh)], 0))
