#!/usr/bin/env python3
"""ASCII volcano for the terminal (truecolor, no dependencies).

Run:       python3 volcano.py [--activity calm|active|paroxysm]
Snapshot:  python3 volcano.py --at 20 [--activity MODE]   (one plain-text frame)

Keys:  A activity (calm / active / paroxysm) · E erupt · L lightning · Space pause · R restart · Q/Esc quit
Mouse: click the crater for an eruption; click anywhere else for lightning in the ash cloud.
Tip:   shrink the terminal font (Cmd -) for more detail; the volcano scales to fit.

The simulation is a line-for-line port of the SIM-START ... SIM-END block in the three.js page
(ThreeJSASCIIVolcano/index.html). Keep the two in step. The view is WORLD_H units tall with y up from the
bottom edge; x runs across and the volcano stands in the middle of the view's width.
"""
import argparse
import math
import os
import re
import select
import shutil
import sys
import time

try:
    import termios
    import tty
except ImportError:  # non-POSIX: run without keyboard or mouse controls
    termios = tty = None

# ---------- simulation (port of the page's SIM block) ----------
TAU = math.tau
MODES = ["calm", "active", "paroxysm"]
# bombs per second, lava flow, plume size, lightning per second, falling ash, crater glow, seconds between bursts (min, max)
ACT = {
    "calm": (1.2, 0.35, 0.55, 0.04, 140, 0.45, 26, 40),
    "active": (6, 0.75, 0.85, 0.18, 300, 0.75, 12, 22),
    "paroxysm": (24, 1, 1.15, 0.7, 560, 1, 5, 9),
}
WORLD_H = 60
SEA_Y, CRATER_Y, CRATER_HALF = 14, 38, 3.6   # the sea's far edge, the crater rim, the crater's half width
GRAV, BOMB_COOL, SPOT_LIFE, BOLT_LIFE, BURST_FADE, BURST_BOMBS = 14, 0.22, 9, 0.35, 0.25, 40
FLOW_V, BLOB_RATE, WIND, CRATER_HIT = 2.2, 10, 1.2, 6
MAX_BOMBS, MAX_SPOTS, MAX_BLOBS, MAX_ASH, MAX_STEAM, MAX_BOLTS = 500, 400, 700, 560, 160, 8
# lava colour by temperature: crust, dark red, red, orange, yellow-white
LAVA = ((0, 0.06, 0.035, 0.03), (0.15, 0.32, 0.05, 0.02), (0.4, 0.85, 0.2, 0.03), (0.7, 1, 0.58, 0.1), (1, 1, 0.95, 0.7))
M32 = 0xFFFFFFFF


def imul(a, b):
    return (a * b) & M32


class Rng:
    """mulberry32, bit for bit the same as the page's rng()."""

    def __init__(self, seed):
        self.a = seed & M32

    def __call__(self):
        self.a = (self.a + 0x6D2B79F5) & M32
        t = self.a
        t = imul(t ^ (t >> 15), t | 1)
        t ^= (t + imul(t ^ (t >> 7), t | 61)) & M32
        return ((t ^ (t >> 14)) & M32) / 4294967296

    def uniform(self, lo, hi):
        return lo + (hi - lo) * self()


def hash2(x, y):
    h = (imul(x & M32, 374761393) + imul(y & M32, 668265263)) & M32
    h = imul(h ^ (h >> 13), 1274126177)
    return ((h ^ (h >> 16)) & M32) / 4294967296


def vnoise(x, y):
    xi, yi = math.floor(x), math.floor(y)
    xf, yf = x - xi, y - yi
    u, v = xf * xf * (3 - 2 * xf), yf * yf * (3 - 2 * yf)
    a, b, c, d = hash2(xi, yi), hash2(xi + 1, yi), hash2(xi, yi + 1), hash2(xi + 1, yi + 1)
    return a + (b - a) * u + (c - a) * v + (a - b - c + d) * u * v


def clamp(x, lo, hi):
    return min(hi, max(lo, x))


def ss(a, b, x):
    t = clamp((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def lava_col(T):
    T = clamp(T, 0, 1)
    for i in range(1, len(LAVA)):
        if T <= LAVA[i][0]:
            a, b = LAVA[i - 1], LAVA[i]
            f = (T - a[0]) / (b[0] - a[0])
            return (a[1] + (b[1] - a[1]) * f, a[2] + (b[2] - a[2]) * f, a[3] + (b[3] - a[3]) * f)
    return (1, 0.95, 0.7)


class Obj:
    def __init__(self, **kw):
        self.__dict__.update(kw)


# ---- the land: the cone stands in the middle, R units to each side of its centre at the waterline
def layout(W):
    cx, R = 0.5 * W, clamp(0.36 * W, 24, 44)
    return Obj(W=W, cx=cx, R=R, village=[(cx - R - 6, cx - R + 8), (cx + R - 9, cx + R + 7)], rockW=0.26 * W, rockX=0.85 * W)


def cone_y(x, L):
    """Height of the ground (cone, crater dip, far shore) at x."""
    d = abs(x - L.cx)
    u = clamp((d - CRATER_HALF) / (L.R - CRATER_HALF), 0, 1)
    shore = SEA_Y + 0.7 + 0.6 * vnoise(x * 0.3, 1.5)
    y = SEA_Y + (CRATER_Y - SEA_Y) * math.pow(1 - u, 1.8) + 0.7 * vnoise(x * 0.45, 3.5) * (1 - u)
    if d < CRATER_HALF:
        q = d / CRATER_HALF
        y = CRATER_Y - 1.4 * (1 - q * q) + 0.3 * vnoise(x * 0.45, 3.5)
    return max(shore, y)


def dmax(y, L):
    """How far from the centre the cone's face reaches at height y (inverse of the smooth profile)."""
    return CRATER_HALF + (1 - math.pow(clamp((y - SEA_Y) / (CRATER_Y - SEA_Y), 0, 1), 1 / 1.8)) * (L.R - CRATER_HALF)


def plume_x(y, L):
    """The ash plume's centre: it leans downwind as it rises."""
    dy = max(0, y - CRATER_Y)
    return L.cx + 0.012 * dy * dy + 1.2 * math.sin(dy * 0.15)


def plume_half(y, p):
    dy = max(0, y - CRATER_Y)
    return (3.4 + 0.75 * dy) * (0.55 + 0.45 * p) * (1 + 0.35 * ss(8, 18, dy))


def rock_l(x, L):
    """The foreground rocks: a big outcrop on the left, a smaller one on the right. -1 where there is none."""
    return -1 if x > L.rockW else 3.5 + 7.5 * math.pow(1 - x / L.rockW, 1.4) + 1.2 * vnoise(x * 0.5, 21.5)


def rock_r(x, L):
    return -1 if x < L.rockX else 2.2 + 5 * math.pow((x - L.rockX) / (L.W - L.rockX), 1.3) + vnoise(x * 0.5, 23.5)


def make_channels(sim):
    """Four lava channels from the crater down the face of the cone; the first two reach the sea."""
    r, L, out = sim.r, sim.L, []
    for side, reach, weight in ((-1, 1, 1), (1, 1, 1), (1, 0.5, 0.6), (-1, 0.35, 0.5)):
        x, y = L.cx + side * r.uniform(0.6, 2.6), CRATER_Y - 1.5
        pts = [(x, y)]
        y_end = SEA_Y + 0.5 if reach >= 1 else CRATER_Y - (CRATER_Y - SEA_Y) * reach
        while y - 1.6 > y_end:
            y -= 1.6
            x += side * r.uniform(0, 1.3) + r.uniform(-1.2, 1.2)
            m = dmax(y, L) - 1.2
            x = L.cx + clamp(x - L.cx, -m, m)
            pts.append((x, y))
        x += side * r.uniform(0.2, 1)
        m = dmax(y_end, L) - 1.2
        x = L.cx + clamp(x - L.cx, -m, m)
        pts.append((x, y_end))
        cum = [0]
        for i in range(1, len(pts)):
            cum.append(cum[i - 1] + math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]))
        out.append(Obj(pts=pts, cum=cum, len=cum[-1], sea=reach >= 1, w=weight, acc=0.0))
    return out


def point_at(ch, d):
    """The point d units down a channel, with the unit normal across it: (x, y, nx, ny)."""
    p, c = ch.pts, ch.cum
    i = 0
    while i < len(p) - 2 and c[i + 1] < d:
        i += 1
    seg = c[i + 1] - c[i]
    f = (d - c[i]) / seg
    dx, dy = p[i + 1][0] - p[i][0], p[i + 1][1] - p[i][1]
    return p[i][0] + dx * f, p[i][1] + dy * f, -dy / seg, dx / seg


def grow_tree(sim):
    """The dead tree on the left rock: a leaning trunk and bare limbs that branch twice. Segments are (x0, y0, x1, y1, width)."""
    r, L, segs = sim.r, sim.L, []

    def limb(x, y, a, ln, w, level):
        x1, y1 = x + math.cos(a) * ln, y + math.sin(a) * ln
        segs.append((x, y, x1, y1, w))
        if level == 0:
            return
        n = 2 + math.floor(r() * 2)
        for k in range(n):
            t = 0.45 + 0.5 * r()
            da = (r() - 0.5) * 0.8 + (0.5 if k % 2 else -0.4)
            limb(x + (x1 - x) * t, y + (y1 - y) * t, a + da, ln * (0.45 + 0.25 * r()), max(0.25, w * 0.6), level - 1)

    bx = 0.075 * L.W
    by = rock_l(bx, L) - 0.4
    trunk = [(bx, by), (bx + 0.4, by + 4), (bx + 1.3, by + 8), (bx + 2.6, by + 11.5)]
    tw = (1.5, 1.2, 0.9)
    for i in range(3):
        segs.append((trunk[i][0], trunk[i][1], trunk[i + 1][0], trunk[i + 1][1], tw[i]))
    for i, a, ln, w in ((1, 2.4, 5, 0.7), (2, 0.5, 6, 0.6), (3, 1.9, 4, 0.5), (3, 0.9, 5, 0.5)):
        limb(trunk[i][0], trunk[i][1], a + (r() - 0.5) * 0.3, ln, w, 2)
    return segs


def make_sim(aspect, seed=1, mode="active"):
    Wu, A = WORLD_H * aspect, ACT[mode]
    sim = Obj(seed=seed, mode=mode, Wu=Wu, Hu=WORLD_H, t=0.0, r=Rng(seed * 977 + 13), L=layout(Wu), flow=A[1],
              plume=A[2], glow=A[5], burst=0.0, flash=0.0, fx=0.0, fy=0.0, bombAcc=0.0, nextBurst=0.0, bursts=0,
              strikes=0, boltN=0, channels=[], blobs=[], bombs=[], spots=[], ash=[], steam=[], bolts=[], tree=[])
    r = sim.r
    sim.channels = make_channels(sim)
    for c, ch in enumerate(sim.channels):                 # lava already on its way down when the night starts
        n = math.floor(ch.len * 2.2 * sim.flow * ch.w)
        for _ in range(n):
            sim.blobs.append(Obj(ch=c, d=r() * ch.len, o=r.uniform(-0.6, 0.6), v=FLOW_V * r.uniform(0.7, 1.3)))
    for _ in range(MAX_ASH):
        x, y, z = r() * Wu, r() * WORLD_H, r()
        sim.ash.append(Obj(x=x, y=y, z=z, ph=r() * TAU, e=r() < 0.2))
    sim.nextBurst = r.uniform(4, 8)
    sim.tree = grow_tree(sim)
    return sim


def set_activity(sim, mode):
    if mode in MODES:
        sim.mode = mode


def heat_of(sim):
    return sim.glow + 0.6 * sim.burst


def spawn_bomb(sim, power):
    if len(sim.bombs) >= MAX_BOMBS:
        return
    r = sim.r
    a = r.uniform(-0.5, 0.5)
    v = r.uniform(8, 20) * power
    sim.bombs.append(Obj(x=sim.L.cx + r.uniform(-1.8, 1.8), y=CRATER_Y - 0.6, vx=math.sin(a) * v, vy=math.cos(a) * v,
                         T=r.uniform(0.85, 1), s=r.uniform(0.35, 0.8)))


def step_bombs(sim, dt):
    A = ACT[sim.mode]
    sim.bombAcc += A[0] * (1 + 3 * sim.burst) * dt
    while sim.bombAcc >= 1:
        sim.bombAcc -= 1
        spawn_bomb(sim, 0.7 + 0.45 * sim.glow + 0.3 * sim.burst)
    keep = []
    for b in sim.bombs:
        b.vy -= GRAV * dt
        b.x += b.vx * dt
        b.y += b.vy * dt
        b.T = max(0, b.T - BOMB_COOL * dt)
        if b.x < -4 or b.x > sim.Wu + 4:
            continue
        if b.vy < 0:
            g = cone_y(b.x, sim.L)
            if b.y <= g:                                       # landed: a glowing spot on the cone, or back into the crater
                if abs(b.x - sim.L.cx) >= CRATER_HALF and len(sim.spots) < MAX_SPOTS:
                    sim.spots.append(Obj(x=b.x, y=g, T=b.T, age=0.0, s=b.s))
                continue
        keep.append(b)
    sim.bombs = keep


def step_spots(sim, dt):
    for s in sim.spots:
        s.age += dt
    sim.spots = [s for s in sim.spots if s.age < SPOT_LIFE]


def add_steam(sim, x, y, s):
    if len(sim.steam) < MAX_STEAM:
        sim.steam.append(Obj(x=x, y=y, age=0.0, life=sim.r.uniform(2.5, 4.5), s=s))


def step_flows(sim, dt):
    r = sim.r
    for c, ch in enumerate(sim.channels):
        ch.acc += BLOB_RATE * sim.flow * ch.w * dt
        while ch.acc >= 1:
            ch.acc -= 1
            if len(sim.blobs) < MAX_BLOBS:
                sim.blobs.append(Obj(ch=c, d=0.0, o=r.uniform(-0.6, 0.6), v=FLOW_V * r.uniform(0.7, 1.3)))
    keep = []
    for b in sim.blobs:
        ch = sim.channels[b.ch]
        b.d += b.v * (0.4 + 0.6 * sim.flow) * (1 - 0.55 * b.d / ch.len) * dt   # slower as it spreads and cools
        if b.d >= ch.len:
            if ch.sea:
                add_steam(sim, ch.pts[-1][0] + b.o, SEA_Y + 0.3, 0.6)
            continue
        keep.append(b)
    sim.blobs = keep


def step_ash(sim, dt):
    n, r = ACT[sim.mode][4], sim.r
    for i in range(n):
        a = sim.ash[i]
        a.x += (WIND * (0.4 + 0.6 * a.z) + 0.5 * math.sin(sim.t * (0.5 + a.z) + a.ph)) * dt
        a.y -= (0.7 + 2.2 * a.z) * dt
        if a.y < -1:
            a.y = r.uniform(CRATER_Y + 4, WORLD_H + 1)
            a.x = plume_x(a.y, sim.L) + (r() * 2 - 1) * plume_half(a.y, sim.plume)
        if a.x > sim.Wu + 3:
            a.x -= sim.Wu + 6
        elif a.x < -3:
            a.x += sim.Wu + 6


def step_steam(sim, dt):
    for s in sim.steam:
        s.age += dt
        s.y += 1.1 * dt
        s.x += 0.5 * WIND * dt
    sim.steam = [s for s in sim.steam if s.age < s.life]


def make_bolt(sim, x, y):
    """A lightning bolt around (x, y): a jagged stroke downward with one or two side branches. It flashes the plume."""
    r = sim.r
    ln = r.uniform(6, 13)
    steps = math.ceil(ln / 1.1)
    bx, by = x + r.uniform(-1.5, 1.5), y + ln / 2
    tx = x + r.uniform(-3, 3)
    pts = [(bx, by)]
    for k in range(1, steps + 1):
        by -= ln / steps
        bx += (tx - bx) / (steps - k + 1) + r.uniform(-0.9, 0.9)
        pts.append((bx, by))
    br = []
    nb = 1 + math.floor(r() * 2)
    for _ in range(nb):
        i0 = 1 + math.floor(r() * (len(pts) - 2))
        d = -1 if r() < 0.5 else 1
        m = 2 + math.floor(r() * 3)
        qx, qy = pts[i0]
        b = [(qx, qy)]
        for _ in range(m):
            qx += d * r.uniform(0.5, 1.3)
            qy -= r.uniform(0.4, 1.1)
            b.append((qx, qy))
        br.append(b)
    sim.boltN += 1
    sim.bolts.append(Obj(pts=pts, br=br, age=0.0, id=sim.boltN, x=x, y=y))
    if len(sim.bolts) > MAX_BOLTS:
        sim.bolts.pop(0)
    sim.flash, sim.fx, sim.fy = 1, x, y
    sim.strikes += 1


def step_bolts(sim, dt):
    A, r = ACT[sim.mode], sim.r
    if r() < A[3] * (1 + 3 * sim.burst) * dt:                 # lightning of its own inside the plume
        y = r.uniform(CRATER_Y + 5, WORLD_H - 6)
        make_bolt(sim, plume_x(y, sim.L) + r.uniform(-0.6, 0.6) * plume_half(y, sim.plume), y)
    for b in sim.bolts:
        b.age += dt
    sim.bolts = [b for b in sim.bolts if b.age < BOLT_LIFE]


def erupt(sim):
    """An eruption: a burst of fast bombs, a brighter crater and more lightning for a few seconds."""
    A = ACT[sim.mode]
    sim.burst = 1
    for _ in range(BURST_BOMBS):
        spawn_bomb(sim, 1.15 + 0.3 * sim.glow)
    sim.nextBurst = sim.r.uniform(A[6], A[7])
    sim.bursts += 1
    return "eruption"


def strike(sim, x, y):
    """Lightning near (x, y), moved inside the plume."""
    yy = clamp(y, CRATER_Y + 5, WORLD_H - 4)
    h, px = plume_half(yy, sim.plume) * 0.75, plume_x(yy, sim.L)
    make_bolt(sim, clamp(x, px - h, px + h), yy)
    return "lightning strike"


def step_sim(sim, dt):
    sim.t += dt
    A, k = ACT[sim.mode], min(1, dt * 0.5)
    sim.flow += (A[1] - sim.flow) * k
    sim.plume += (A[2] - sim.plume) * k
    sim.glow += (A[5] - sim.glow) * k
    sim.burst = max(0, sim.burst - dt * BURST_FADE)
    sim.flash = max(0, sim.flash - dt * 5)
    sim.nextBurst -= dt
    if sim.nextBurst <= 0:
        erupt(sim)
    step_bombs(sim, dt)
    step_spots(sim, dt)
    step_flows(sim, dt)
    step_ash(sim, dt)
    step_steam(sim, dt)
    step_bolts(sim, dt)


def poke(sim, x, y):
    """A click at (x, y): on the crater it erupts; anywhere else lightning strikes the plume near there."""
    if abs(x - sim.L.cx) < CRATER_HIT and abs(y - CRATER_Y) < CRATER_HIT:
        return erupt(sim)
    return strike(sim, x, y)


def crater_light(sim, x, y):
    """Red light from the crater at (x, y), used to light the ash near it."""
    dx, dy = x - sim.L.cx, y - CRATER_Y - 3
    return heat_of(sim) * math.exp(-(dx * dx + dy * dy) / 196)


def status_text(sim):
    return "volcano · %s · %d bombs in the air · lava flow %d%% · %d lightning strikes · next burst in %d s" % (
        sim.mode, len(sim.bombs), math.floor(sim.flow * 100 + 0.5), sim.strikes, math.ceil(sim.nextBurst))


# ---- drawing as points: push(x, y, r, g, b, size, layer). Layers, back to front: 0 lava (crater lake, channels,
# flowing lava, cooling spots), 1 lava bombs, 2 village lights, rocks and the dead tree (static), 3 ash, embers and
# steam (round), 4 soft additive glow (crater, bombs, lightning).
def emit_rocks(sim, push):
    L = sim.L
    x = 0.15
    while x < L.W:
        top = rock_l(x, L) if x <= L.rockW else rock_r(x, L)
        if top >= 0:
            y = 0.15
            while y < top:
                k = 0.7 + 0.6 * hash2(math.floor(x * 3.3), math.floor(y * 3.3))
                if top - y < 0.7:                                    # the top edge catches the glow
                    push(x, y, 0.3 * k, 0.09 * k, 0.04 * k, 0.34, 2)
                else:
                    push(x, y, 0.035 * k, 0.028 * k, 0.032 * k, 0.34, 2)
                y += 0.3
        x += 0.3


def emit_village(sim, push):
    L = sim.L
    for a, b in L.village:
        x = a
        while x < b:
            h = hash2(math.floor(x * 7), 41)
            if h > 0.5:
                push(x, cone_y(x, L) + 0.25 + 0.6 * hash2(math.floor(x * 7), 42), 1, 0.78 - 0.2 * h, 0.35, 0.32, 2)
            x += 1.1


def emit_tree(sim, push):
    for i, (x0, y0, x1, y1, w) in enumerate(sim.tree):
        ln = math.hypot(x1 - x0, y1 - y0)
        n, m = max(1, math.ceil(ln / 0.3 - 1e-9)), max(1, math.ceil(w / 0.35 - 1e-9))   # the 1e-9 keeps both ports on the same count
        nx, ny = -(y1 - y0) / ln, (x1 - x0) / ln
        for a in range(n + 1):
            t = a / n
            x, y = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t
            for b in range(m):
                o = (0 if m == 1 else b / (m - 1) - 0.5) * w
                push(x + nx * o, y + ny * o, 0.012, 0.01, 0.012, max(0.3, w / m * 1.2), 2)
            if nx > 0.2:                                             # the side facing the volcano is lit
                push(x + nx * w / 2, y + ny * w / 2, 0.28, 0.08, 0.04, 0.3, 2)


def emit_static(sim, push):
    """The parts that never move, drawn once per layout."""
    emit_village(sim, push)
    emit_rocks(sim, push)
    emit_tree(sim, push)


def emit_lake(sim, push):
    L, heat = sim.L, heat_of(sim)
    top = CRATER_Y - 0.5 + 0.5 * sim.burst
    x = L.cx - CRATER_HALF + 0.4
    while x < L.cx + CRATER_HALF - 0.4:
        y = cone_y(x, L)
        while y < top:
            c = lava_col(0.45 + 0.3 * heat + 0.3 * vnoise(x * 0.9 + sim.t * 0.8, y * 1.3 - sim.t * 0.5))
            push(x, y, c[0], c[1], c[2], 0.34, 0)
            y += 0.3
        x += 0.3


def emit_flows(sim, push):
    for ch in sim.channels:                                   # the channel bed: a dull glow under the moving lava
        d = 0
        while d < ch.len:
            x, y, nx, ny = point_at(ch, d)
            T = (1 - 0.9 * d / ch.len) * (0.35 + 0.65 * sim.flow)
            c = lava_col(T * 0.6)
            for o in (-0.45, 0, 0.45):
                push(x + nx * o, y + ny * o, c[0], c[1], c[2], 0.42, 0)
            d += 0.4
    for b in sim.blobs:                                       # lava running down, hot near the crater, cooling as it goes
        ch = sim.channels[b.ch]
        x, y, nx, ny = point_at(ch, b.d)
        c = lava_col((1 - 0.85 * b.d / ch.len) * (0.6 + 0.4 * sim.flow))
        push(x + nx * b.o, y + ny * b.o, c[0], c[1], c[2], 0.5, 0)
    for s in sim.spots:                                       # landed bombs cooling on the cone
        c = lava_col(s.T * (1 - s.age / SPOT_LIFE))
        push(s.x, s.y + 0.2, c[0], c[1], c[2], 0.35 + 0.4 * s.s, 0)


def emit_bombs(sim, push):
    for b in sim.bombs:
        c = lava_col(b.T)
        for k in range(5, 0, -1):                             # a short trail behind it, back along its arc
            s, f = k * 0.03, (1 - k / 6) * 0.8
            push(b.x - b.vx * s, b.y - b.vy * s - 0.5 * GRAV * s * s, c[0] * f, c[1] * f, c[2] * f, b.s * 0.8, 1)
        push(b.x, b.y, c[0], c[1], c[2], b.s, 1)
        if b.T > 0.45:
            push(b.x, b.y, 0.55 * b.T, 0.18 * b.T, 0.03 * b.T, 2.2 + 2 * b.s, 4)


def emit_bolts(sim, push):
    for bo in sim.bolts:
        k = (1 - bo.age / BOLT_LIFE) * (1 if hash2(math.floor(bo.age * 40), bo.id) > 0.3 else 0.3)

        def line(pts, w):
            for i in range(len(pts) - 1):
                x0, y0 = pts[i]
                x1, y1 = pts[i + 1]
                n = max(1, math.ceil(math.hypot(x1 - x0, y1 - y0) / 0.25 - 1e-9))
                for a in range(n):
                    t = a / n
                    push(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, 1.3 * k, 1.3 * k, 1.6 * k, w, 4)

        line(bo.pts, 1.1)
        for b in bo.br:
            line(b, 0.8)
        push(bo.x, bo.y, 0.12 * k, 0.11 * k, 0.22 * k, 14, 4)


def emit_ash(sim, push):
    n = ACT[sim.mode][4]
    for i in range(n):
        a = sim.ash[i]
        if a.e:                                               # a glowing ember
            f = 0.55 + 0.45 * math.sin(sim.t * (3 + 4 * a.z) + a.ph)
            push(a.x, a.y, f, 0.42 * f, 0.08 * f, 0.18 + 0.3 * a.z, 3)
        else:                                                 # ash, lit red near the crater
            lt = crater_light(sim, a.x, a.y)
            push(a.x, a.y, 0.05 + 0.07 * a.z + 0.6 * lt, 0.045 + 0.05 * a.z + 0.18 * lt, 0.045 + 0.045 * a.z + 0.04 * lt,
                 0.15 + 0.25 * a.z, 3)
    heat = heat_of(sim)
    for s in sim.steam:                                       # steam where the lava meets the sea
        k = 1 - s.age / s.life
        push(s.x, s.y, (0.26 + 0.25 * heat) * k, (0.25 + 0.08 * heat) * k, (0.28 + 0.02 * heat) * k,
             s.s * (1 + 2.5 * s.age / s.life) * 1.5, 3)


def emit_dynamic(sim, push):
    """The parts that move or change, every frame."""
    emit_lake(sim, push)
    emit_flows(sim, push)
    emit_bombs(sim, push)
    emit_ash(sim, push)
    emit_bolts(sim, push)
    L, heat = sim.L, heat_of(sim)
    push(L.cx, CRATER_Y + 1, 0.5 * heat, 0.15 * heat, 0.03 * heat, 24, 4)
    push(L.cx, CRATER_Y, 0.8 * heat, 0.48 * heat, 0.16 * heat, 7, 4)
    for ch in sim.channels:
        if ch.sea:
            p = ch.pts[-1]
            push(p[0], SEA_Y + 0.4, 0.6 * sim.flow, 0.2 * sim.flow, 0.04 * sim.flow, 6, 4)


# ---------- terminal rendering (ports the page's land shader; static cells are cached) ----------
RAMP = " .,:-~=+*vxo%#&W@"
BG = (5, 3, 6)
SEED = 1
FPS = 24
MIN_W, MIN_H = 40, 16
MOUSE_ON, MOUSE_OFF = "\x1b[?1000h\x1b[?1006h", "\x1b[?1000l\x1b[?1006l"   # SGR click reports
MOUSE_RE = re.compile(r"\x1b\[<(\d+);(\d+);(\d+)([Mm])")
ESC_PREFIX_RE = re.compile(r"\x1b[\[O](<[\d;]*)?")


def sq(v):
    return v * v


def land(sim, x, y):
    """The page's land shader above the sea at one point, without the parts that change:
    (base colour, colour per unit of heat, star brightness)."""
    L = sim.L
    cx = L.cx
    t = (y - SEA_Y) / (sim.Hu - SEA_Y)
    k = math.pow(t, 0.6)
    base = (0.03 + (0.004 - 0.03) * k, 0.018 + (0.006 - 0.018) * k, 0.04 + (0.02 - 0.04) * k)
    gx, gy = (x - cx) / 26, (y - CRATER_Y) / 14
    sky = math.exp(-(gx * gx + gy * gy)) + 0.8 * math.exp(-(y - SEA_Y) / 6)
    H = (0.13 * sky, 0.03 * sky, 0.01 * sky)
    star = 0.0
    s = hash2(math.floor(x * 4.5), math.floor(y * 4.5))
    if s > 0.998 and y > SEA_Y + 6:
        star = 0.3 + 0.7 * (s - 0.998) / 0.002
    hy = SEA_Y + 2.5 + 5 * vnoise(x * 0.05, 2.5) + 1.5 * vnoise(x * 0.2, 5.5)
    if y < hy:                                                # far hills
        base, H, star = (0.016, 0.018, 0.03), (0.05 * sky, 0.012 * sky, 0.004 * sky), 0.0
    cy = cone_y(x, L)
    if y < cy:                                                # the cone: dark rock with gullies, lit from the crater
        n, g = vnoise(x * 0.7 + y * 0.25, y * 0.35), vnoise(x * 1.5, y * 0.12)
        f = (0.6 + 0.8 * n) * (0.75 + 0.5 * g)
        base = (0.028 * f, 0.021 * f, 0.024 * f)
        e1 = math.exp(-(cy - y) / 0.8)
        e2 = math.exp(-(cy - y) / 1.5) * math.exp(-(CRATER_Y - y) / 7)
        e3 = math.exp(-(CRATER_Y - y) / 9) * g
        H = (0.3 * e1 + 0.4 * e2 + 0.07 * e3, 0.08 * e1 + 0.09 * e2 + 0.018 * e3, 0.02 * e1 + 0.02 * e2 + 0.006 * e3)
        if abs(x - cx) < CRATER_HALF + 2:
            e4 = math.exp(-max(0, CRATER_Y - y) / 1.2)
            H = (H[0] + 0.7 * e4, H[1] + 0.22 * e4, H[2] + 0.04 * e4)
        star = 0.0
    return base, H, star


class Canvas:
    """Everything that never moves, worked out once per terminal size: each cell's base colour and heat term above the
    sea, its stars, whether the plume can reach it, the sea cells' fixed glow terms, and the village, rocks and tree
    stamped into cells."""

    def __init__(self, W, rows, sim):
        self.W, self.rows = W, rows
        self.cu, self.ru = sim.Wu / W, WORLD_H / rows
        L = sim.L
        ends = [ch.pts[-1][0] for ch in sim.channels if ch.sea]
        self.cells = []                                       # per row: list of per-cell tuples
        for r in range(rows):
            y = (rows - 1 - r + 0.5) * self.ru
            row = []
            for c in range(W):
                x = (c + 0.5) * self.cu
                if y >= SEA_Y:
                    base, H, star = land(sim, x, y)
                    plume = False
                    if y >= CRATER_Y - 1:
                        dy = max(0, y - CRATER_Y)
                        px = L.cx + 0.012 * dy * dy + 1.2 * math.sin(dy * 0.15)
                        plume = abs(x - px) < 1.3 * plume_half(y, 1.2)
                    row.append((0, x, y, base, H, star, plume))
                else:
                    dd = SEA_Y - y
                    eg = math.exp(-sq((x - L.cx) / (4 + 0.9 * dd))) * (1 - 0.6 * dd / SEA_Y)
                    ewide = math.exp(-sq((x - L.cx) / 24))
                    ew = 2 + 0.5 * dd
                    ent = (math.exp(-sq((x - ends[0]) / ew)) + math.exp(-sq((x - ends[1]) / ew))) * math.exp(-dd / 5)
                    row.append((1, x, y, dd, eg, ewide, ent))
            self.cells.append(row)
        self.stamp = {}                                       # layer 2: cell -> colour

        def push(x, y, r, g, b, size, layer):
            c, rr = self.cell(x, y)
            if 0 <= c < W and 0 <= rr < rows:
                self.stamp[(rr, c)] = (r, g, b)

        emit_static(sim, push)

    def cell(self, x, y):
        return math.floor(x / self.cu), self.rows - 1 - math.floor(y / self.ru)


def render(sim, cv):
    W, rows, cu, ru = cv.W, cv.rows, cv.cu, cv.ru
    L, t, heat, fl = sim.L, sim.t, heat_of(sim), sim.flow
    flash, fx, fy = sim.flash, sim.fx, sim.fy
    plume = sim.plume
    pk = min(1, plume * 1.1)
    col = []
    for crow in cv.cells:
        row = []
        for cell in crow:
            if cell[0] == 0:                                  # above the sea
                _, x, y, base, H, star, cand = cell
                cr, cg, cb = base[0] + heat * H[0], base[1] + heat * H[1], base[2] + heat * H[2]
                dens = 0.0
                if cand:                                      # the ash plume, lit red from below
                    dy = max(0, y - CRATER_Y)
                    px = L.cx + 0.012 * dy * dy + 1.2 * math.sin(dy * 0.15)
                    hw = (3.4 + 0.75 * dy) * (0.55 + 0.45 * plume) * (1 + 0.35 * ss(8, 18, dy))
                    if abs(x - px) < 1.3 * hw:
                        n = (0.5 * vnoise(x * 0.09, y * 0.09 - t * 0.3) + 0.3 * vnoise(x * 0.23 + 7, y * 0.23 - t * 0.55)
                             + 0.2 * vnoise(x * 0.55 + 3, y * 0.55 - t * 0.9))
                        dens = ss(0, 0.35, 1 - abs(x - px) / hw + 0.6 * (n - 0.5)) * ss(CRATER_Y - 1, CRATER_Y + 2.5, y) * pk
                        b = ss(0.3, 0.75, n)
                        u = heat * math.exp(-dy / 14) * (0.15 + 0.85 * b)
                        a = 0.08 + b
                        pr, pg, pb = 0.3 * a + 1.1 * u, 0.24 * a + 0.35 * u, 0.22 * a + 0.08 * u
                        cr, cg, cb = cr + (pr - cr) * dens, cg + (pg - cg) * dens, cb + (pb - cb) * dens
                if star:
                    s = star * (1 - dens)
                    cr, cg, cb = cr + 0.75 * s, cg + 0.78 * s, cb + 0.9 * s
                if flash > 0:
                    e = flash * math.exp(-(sq(x - fx) + sq(y - fy)) / 150) * (0.3 + 0.7 * dens)
                    cr, cg, cb = cr + 0.28 * e + 0.03 * flash, cg + 0.26 * e + 0.03 * flash, cb + 0.42 * e + 0.03 * flash
            else:                                             # the sea, with the glow mirrored in its ripples
                _, x, y, dd, eg, ewide, ent = cell
                w = vnoise(x * 0.16, dd * 1.7 - t * 0.45)
                rip = ss(0.35, 0.8, w)
                cr, cg, cb = 0.006 + 0.012 * w, 0.01 + 0.012 * w, 0.024 + 0.012 * w
                hr = heat * rip
                cr += hr * (0.85 * eg + 0.12 * ewide)
                cg += hr * (0.27 * eg + 0.03 * ewide)
                cb += hr * (0.06 * eg + 0.008 * ewide)
                e = fl * rip * ent
                cr, cg, cb = cr + 0.7 * e, cg + 0.22 * e, cb + 0.04 * e
                if flash > 0:
                    e = flash * rip * math.exp(-sq((x - fx) / (10 + dd)))
                    cr, cg, cb = cr + 0.25 * e, cg + 0.25 * e, cb + 0.38 * e
                if dd < 0.35:                                 # the waterline
                    cr, cg, cb = cr + 0.04 + 0.15 * heat, cg + 0.02 + 0.04 * heat, cb + 0.02 + 0.01 * heat
            row.append([cr, cg, cb])
        col.append(row)

    layers = ([], [], [], [], [])
    emit_dynamic(sim, lambda x, y, r, g, b, size, layer: layers[layer].append((x, y, r, g, b, size)))

    def put(pts):
        for x, y, r, g, b, _ in pts:
            c, rr = cv.cell(x, y)
            if 0 <= c < W and 0 <= rr < rows:
                col[rr][c] = [r, g, b]

    put(layers[0])
    put(layers[1])
    for (rr, c), rgb in cv.stamp.items():
        col[rr][c] = list(rgb)
    for x, y, r, g, b, size in layers[3]:                     # ash, embers and steam, blended by the share of the cell they cover
        c, rr = cv.cell(x, y)
        if 0 <= c < W and 0 <= rr < rows:
            a = min(1.0, size * size / (cu * ru))
            cell = col[rr][c]
            cell[0] += (r - cell[0]) * a
            cell[1] += (g - cell[1]) * a
            cell[2] += (b - cell[2]) * a
    for x, y, r, g, b, size in layers[4]:                     # soft additive glow
        rad = size / 2
        ca0, rb = cv.cell(x - rad, y - rad)
        ca1, ra = cv.cell(x + rad, y + rad)
        if rad < ru:                                          # about a cell or smaller (lightning): light the cell it is in
            ca0, ra = cv.cell(x, y)
            if 0 <= ca0 < W and 0 <= ra < rows:
                cell = col[ra][ca0]
                cell[0] += r
                cell[1] += g
                cell[2] += b
            continue
        for rr in range(max(0, ra), min(rows, rb + 1)):
            cy = (rows - 1 - rr + 0.5) * ru
            for c in range(max(0, ca0), min(W, ca1 + 1)):
                d = math.hypot((c + 0.5) * cu - x, cy - y) / rad
                if d < 1:
                    f = (1 - d) ** 2
                    cell = col[rr][c]
                    cell[0] += r * f
                    cell[1] += g * f
                    cell[2] += b * f

    chars, colours = [], []
    n = len(RAMP)
    for row in col:
        crow, ccol = [], []
        for rr, gg, bb in row:
            lum = max(rr, gg, bb)
            idx = int(min(0.999, max(0.0, lum ** 0.75 * 1.1 if lum > 0 else 0.0)) * n)
            crow.append(RAMP[idx])
            k = (0.45 + 0.75 * lum) / max(lum, 1e-3)
            ccol.append((min(255, max(0, int(rr * k * 255))), min(255, max(0, int(gg * k * 255))),
                         min(255, max(0, int(bb * k * 255)))))
        chars.append(crow)
        colours.append(ccol)
    return chars, colours


def status(sim, paused, W, last_click):
    line = " " + status_text(sim) + (" · paused" if paused else "") + (" · " + last_click if last_click else "")
    line += " · A E L click Space R Q"
    return line[:W].ljust(W)


def to_ansi(ch, co, line):
    out = ["\x1b[H", "\x1b[48;2;%d;%d;%dm" % BG]
    last = None
    for crow, ccol in zip(ch, co):
        for s, rgb in zip(crow, ccol):
            if rgb != last:
                out.append("\x1b[38;2;%d;%d;%dm" % rgb)
                last = rgb
            out.append(s)
        out.append("\r\n")
    out.append("\x1b[38;2;138;127;134m" + line)
    return "".join(out)


_pending = ""   # unfinished escape sequence carried over to the next read


def read_keys(fd):
    """Return keys pressed since the last frame: names, plus ("mouse", b, x, y, down) for SGR mouse events."""
    global _pending
    fresh = ""
    while select.select([fd], [], [], 0)[0]:
        chunk = os.read(fd, 64)
        if not chunk:
            break
        fresh += chunk.decode(errors="ignore")
    data, _pending = _pending + fresh, ""
    keys, i = [], 0
    while i < len(data):
        if data[i] == "\x1b":
            if data[i + 1:i + 2] in ("[", "O") and data[i + 2:i + 3] in ("A", "B", "C", "D"):
                i += 3                                   # arrow keys do nothing here
                continue
            m = MOUSE_RE.match(data, i)
            if m:
                keys.append(("mouse", int(m[1]), int(m[2]), int(m[3]), m[4] == "M"))
                i = m.end()
                continue
            if fresh and ESC_PREFIX_RE.fullmatch(data, i):   # split mid-sequence: finish it next frame
                _pending = data[i:]
                break
            if data.startswith("\x1b[<", i):   # malformed mouse report: skip it, never treat it as Esc
                i += 3
                continue
            keys.append("esc")
        else:
            keys.append(data[i].lower())
        i += 1
    return keys


def parse_args(argv):
    ap = argparse.ArgumentParser(description="ASCII volcano for the terminal.")
    ap.add_argument("--at", type=float, metavar="T", help="print one plain-text frame at T seconds and exit")
    ap.add_argument("--activity", choices=MODES, default="active", help="calm, active or paroxysm (default active)")
    return ap.parse_args(argv)


def view_size():
    W, H = shutil.get_terminal_size((100, 40))
    return W, H - 1                      # the last row is the status line


def bolt_now(sim):
    """Lightning at a random spot in the plume (the L key)."""
    return strike(sim, plume_x(50, sim.L) + (sim.r() - 0.5) * 12, 42 + sim.r() * 14)


def main():
    args = parse_args(sys.argv[1:])
    mode = args.activity

    def new_sim(W, rows):
        return make_sim(W / (rows * 2), SEED, mode)   # a terminal cell is about twice as tall as it is wide

    if args.at is not None:
        W, rows = view_size()
        if W < MIN_W or rows < MIN_H - 1:
            print("Make the terminal at least %dx%d." % (MIN_W, MIN_H))
            return
        sim = new_sim(W, rows)
        while sim.t + 1e-9 < args.at:
            step_sim(sim, min(1 / 30, args.at - sim.t))
        ch, _ = render(sim, Canvas(W, rows, sim))
        print("\n".join("".join(r).rstrip() for r in ch))
        print(status(sim, False, W, "").rstrip())
        return

    out = sys.stdout
    fd = sys.stdin.fileno()
    old = None
    if termios and sys.stdin.isatty():
        old = termios.tcgetattr(fd)
        tty.setcbreak(fd)
    out.write("\x1b[?1049h\x1b[?25l\x1b[48;2;%d;%d;%dm\x1b[2J" % BG + (MOUSE_ON if old else ""))
    sim, cv, size, paused, last_click = None, None, None, False, ""
    last = time.monotonic()
    try:
        while True:
            now = time.monotonic()
            dt, last = min(0.1, now - last), now
            W, rows = view_size()
            if (W, rows) != size:
                size = (W, rows)
                out.write("\x1b[2J")
                if W >= MIN_W and rows >= MIN_H - 1:
                    sim = new_sim(W, rows)
                    cv = Canvas(W, rows, sim)
                    last = time.monotonic()        # building the view is not night time
                else:
                    sim = cv = None
            for k in read_keys(fd) if old else []:
                if isinstance(k, tuple):
                    _, b, x, y, down = k
                    if down and not b & 64 and not b & 3 and sim:   # left button press; wheel ignored
                        last_click = poke(sim, (x - 0.5) * cv.cu, (rows - (y - 0.5)) * cv.ru)
                    continue
                if k in ("q", "esc"):
                    return
                if not sim:
                    continue
                if k == " ":
                    paused = not paused
                elif k == "r":
                    sim, last_click = new_sim(W, rows), ""
                elif k == "a":
                    mode = MODES[(MODES.index(mode) + 1) % len(MODES)]
                    set_activity(sim, mode)
                elif k == "e":
                    last_click = erupt(sim)
                elif k == "l":
                    last_click = bolt_now(sim)
            if not sim:
                out.write("\x1b[H\x1b[38;2;255;255;255mMake the terminal at least %dx%d." % (MIN_W, MIN_H))
                out.flush()
                time.sleep(0.3)
                continue
            if not paused:
                step_sim(sim, dt)
            ch, co = render(sim, cv)
            out.write(to_ansi(ch, co, status(sim, paused, W, last_click)))
            out.flush()
            time.sleep(max(0.0, 1 / FPS - (time.monotonic() - now)))
    except KeyboardInterrupt:
        pass
    finally:
        if old:
            termios.tcsetattr(fd, termios.TCSADRAIN, old)
        out.write((MOUSE_OFF if old else "") + "\x1b[0m\x1b[2J\x1b[?25h\x1b[?1049l")
        out.flush()


if __name__ == "__main__":
    main()
