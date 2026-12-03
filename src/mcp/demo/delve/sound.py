"""sound: DELVE's sound effects, as delve.asm plays them, and a rough rendering on the host.

Two pairs of SIDs, each pair written alike (right and left). The first pair:
voice 1 the spells, voice 2 the blasts, voice 3 the explorer and the jelly
(steps, a jump, a hurt, the jelly's hop). Each plays an effect: a list of
(frame, Hz, control, AD, SR) from its start; a new effect takes the voice if
it matters as much or more than the one playing, or that one is done. Every
effect lets its note go at frame 0 and strikes at frame 1: a SID starts a
note when it sees the gate go from 0 to 1. The second pair is the cave's
rumble and crackle: noise as loud as the cell unit says the cells are busy
(CCHANGED of the full steps), crackles the more often the louder.
"""
import numpy as np

SID_CLOCK = 1.0e6


def sidf(hz):
    return int(round(hz * 16777216 / SID_CLOCK))


def _fx(*notes, end):
    """an effect: notes (frame, Hz, control, AD, SR), the gate let go at frame 0 and at `end`"""
    ev = [(0, notes[0][1], notes[0][2] & 0xFE, notes[0][3], notes[0][4])] + list(notes)
    ev.append((end, notes[-1][1], notes[-1][2] & 0xFE, notes[-1][3], notes[-1][4]))
    return ev


# (voice, priority, events)
FX = {
    "zap": (0, 2, _fx((1, 1800, 0x41, 0x08, 0x00), (2, 1400, 0x41, 0x08, 0x00), (3, 1050, 0x41, 0x08, 0x00),
                      (4, 760, 0x41, 0x08, 0x00), end=6)),
    "whoosh": (0, 2, _fx((1, 2400, 0x81, 0x0A, 0x00), (3, 1700, 0x81, 0x0A, 0x00), (5, 1200, 0x81, 0x0A, 0x00),
                         (7, 900, 0x81, 0x0A, 0x00), end=10)),
    "hiss": (0, 1, _fx((1, 3200, 0x81, 0x00, 0x84), end=6)),
    "dig": (1, 1, _fx((1, 1300, 0x81, 0x09, 0x00), (2, 1000, 0x81, 0x09, 0x00), (4, 700, 0x81, 0x09, 0x00),
                      (6, 500, 0x81, 0x09, 0x00), end=9)),
    "burst": (1, 2, _fx((1, 1000, 0x81, 0x0A, 0x00), (3, 700, 0x81, 0x0A, 0x00), (5, 480, 0x81, 0x0A, 0x00),
                        (8, 330, 0x81, 0x0A, 0x00), end=14)),
    "boom": (1, 3, _fx((1, 700, 0x81, 0x0C, 0x00), (3, 480, 0x81, 0x0C, 0x00), (6, 320, 0x81, 0x0C, 0x00),
                       (10, 210, 0x81, 0x0C, 0x00), (15, 140, 0x81, 0x0C, 0x00), end=30)),
    "step": (2, 1, _fx((1, 95, 0x11, 0x03, 0x00), end=3)),
    "jump": (2, 2, _fx((1, 300, 0x41, 0x06, 0x00), (2, 420, 0x41, 0x06, 0x00), (3, 560, 0x41, 0x06, 0x00),
                       (4, 700, 0x41, 0x06, 0x00), end=7)),
    "hop": (2, 2, _fx((1, 220, 0x11, 0x07, 0x00), (2, 160, 0x11, 0x07, 0x00), (3, 120, 0x11, 0x07, 0x00),
                      (4, 100, 0x11, 0x07, 0x00), end=8)),
    "hurt": (2, 3, _fx((1, 130, 0x21, 0x05, 0x00), (3, 110, 0x21, 0x05, 0x00), end=6)),
}
FX_NAMES = list(FX)
STEP_EVERY = 12
RUMBLE_FROM, RUMBLE_SHIFT = 192, 6           # blocks changed in a frame's full steps: under the first, quiet
SID1_SET = ((0x02, 0x00), (0x03, 0x08), (0x05, 0x08), (0x06, 0x00), (0x0C, 0x09), (0x0D, 0x00), (0x13, 0x03), (0x14, 0x00),
            (0x09, 0x00), (0x0A, 0x08), (0x10, 0x00), (0x11, 0x08), (0x17, 0x00), (0x18, 0x0F))
SID2_SET = ((0x00, 0x00), (0x01, 0xC0), (0x05, 0x01), (0x06, 0x00), (0x07, 0x00), (0x08, 0x04), (0x0C, 0xA0), (0x0D, 0xC8),
            (0x15, 0x00), (0x16, 0x14), (0x17, 0x02), (0x04, 0x80), (0x0B, 0x81), (0x12, 0x00), (0x18, 0x10))


class Sound:
    """what delve.asm's sound routine does, frame by frame: its counts are compared (run.py)"""

    def __init__(self):
        self.rnd, self.level, self.crk = 1, 0, 0
        self.fx = [None, None, None]                # per voice: (name, events, next, frame)
        self.started = 0                            # effects started
        self.cracks = 0
        self.frame = 0
        self.w = [(0, s, r, v) for s, regs in enumerate((SID1_SET, SID2_SET)) for r, v in regs]   # (frame, pair, reg, value)

    def random(self):
        r = self.rnd << 1
        self.rnd = (r & 255) ^ 0x1D if r > 255 else r
        return self.rnd

    def start(self, name):
        voice, prio, ev = FX[name]
        cur = self.fx[voice]
        if cur is None or prio >= FX[cur[0]][1]:
            self.fx[voice] = [name, ev, 0, 0]
            self.started += 1

    def step(self, events, changed):
        """events: the effects asked for this frame, in order; changed: CCHANGED"""
        f = self.frame
        self.frame += 1
        w = lambda pair, r, v: self.w.append((f, pair, r, v))
        for name in events:
            self.start(name)
        for voice in range(3):                      # the effects
            cur = self.fx[voice]
            if cur is None:
                continue
            name, ev, at, t = cur
            while at < len(ev) and ev[at][0] == t:
                _, hz, ctrl, ad, sr = ev[at]
                b = 7 * voice
                for r, val in ((b, sidf(hz) & 255), (b + 1, sidf(hz) >> 8), (b + 5, ad), (b + 6, sr), (b + 4, ctrl)):
                    w(0, r, val)
                at += 1
            self.fx[voice] = None if at == len(ev) else [name, ev, at, t + 1]
        v = changed - RUMBLE_FROM                   # the rumble: a step a frame toward how busy the cells are
        target = 0 if v < 0 else min(15, v >> RUMBLE_SHIFT)
        self.level += (target > self.level) - (target < self.level)
        w(1, 0x18, self.level | 0x10)
        if self.crk:                                # a crackle: the more often the louder
            self.crk = 0
            w(1, 0x04, 0x80)
        elif self.random() < self.level * 8:
            w(1, 0x01, self.random() | 0x60)
            w(1, 0x04, 0x81)
            self.crk = 1
            self.cracks += 1


def render(writes, frames, fps=60.0, rate=22050):
    """roughly what the SIDs are told to play, as 16-bit samples: the voices' waves and envelopes,
    no filter but a soft one on the rumble. For a listen without the machine; not the SIDs' sound"""
    att = np.array([2, 8, 16, 24, 38, 56, 68, 80, 100, 250, 500, 800, 1000, 3000, 5000, 8000]) / 1000.0
    spf, sub = rate / fps, 8
    n = int(frames * spf)
    regs = [bytearray(25), bytearray(25)]
    env, attack, phase = np.zeros(6), [False] * 6, np.zeros(6)
    out, roar = np.zeros(n), np.zeros(n)
    by_frame = {}
    for f, pair, r, v in writes:
        by_frame.setdefault(f, []).append((pair, r, v))
    for f in range(frames):
        for pair, r, v in by_frame.get(f, ()):
            if r in (4, 11, 18) and v & 1 and not regs[pair][r] & 1:
                attack[3 * pair + (r - 4) // 7] = True
            regs[pair][r] = v
        i0, i1 = int(f * spf), int((f + 1) * spf)
        m = i1 - i0
        for k in range(6):
            g = regs[k // 3]
            b = 7 * (k % 3)
            hz = (g[b] | g[b + 1] << 8) * SID_CLOCK / 16777216
            ctrl, ad, sr = g[b + 4], g[b + 5], g[b + 6]
            pts = [env[k]]
            for _ in range(sub):
                dt, e = 1.0 / (fps * sub), pts[-1]
                if ctrl & 1:
                    if attack[k]:
                        e += dt / att[ad >> 4]
                        if e >= 1:
                            e, attack[k] = 1.0, False
                    else:
                        e = (sr >> 4) / 15 + (e - (sr >> 4) / 15) * np.exp(-dt * 5 / (3 * att[ad & 15]))
                else:
                    e *= np.exp(-dt * 5 / (3 * att[sr & 15]))
                pts.append(e)
            env[k] = pts[-1]
            if max(pts) < 1e-4 or not ctrl & 0xF0:
                continue
            e = np.interp(np.arange(m) / m * sub, np.arange(sub + 1), pts)
            if ctrl & 0x80:
                idx = (phase[k] + np.arange(m) * hz * 16 / rate).astype(np.int64)
                wave = ((idx * 2654435761 >> 7) & 255) / 127.5 - 1
                phase[k] += m * hz * 16 / rate
            else:
                ph = (phase[k] + np.arange(m) * hz / rate) % 1.0
                duty = (g[b + 2] | (g[b + 3] & 15) << 8) / 4096
                wave = np.where(ph < duty, 1.0, -1.0) if ctrl & 0x40 else 2 * ph - 1 if ctrl & 0x20 else 2 * np.abs(2 * ph - 1) - 1
                phase[k] = (phase[k] + m * hz / rate) % 1.0
            vol = (regs[k // 3][0x18] & 15) / 15
            (roar if k == 4 else out)[i0:i1] += wave * e * vol * (0.5 if ctrl & 0x80 else 0.3)
    kern = np.exp(-np.arange(48) / 10.0)
    out += np.convolve(roar, kern / kern.sum(), "same") * 1.6
    return (np.clip(out * 0.6, -1, 1) * 32767).astype("<i2")
