"""Flat 2D 'In this town... one wish' Pezzo video. Draws 1080x1920 frames, outputs 720x1280 PNGs.
Usage: python3 render.py <out_dir> [--sheet]   (reads timing.json next to this file)"""
import json, math, os, random, sys
from multiprocessing import Pool
from PIL import Image, ImageDraw, ImageFont, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
TM = json.load(open(os.path.join(HERE, 'timing.json')))
L = TM['lines']; DUR = TM['dur'] + .2; FPS = 30
W, H = 1080, 1920
OL = (22, 18, 30)
FONT = '/usr/share/fonts/opentype/inter/Inter-Black.otf'
_fc = {}
def font(n):
    if n not in _fc: _fc[n] = ImageFont.truetype(FONT, n)
    return _fc[n]

# shot start times = line starts (first shot from 0)
CUTS = [0] + [l['start'] - .15 for l in L[1:]] + [DUR]
def shot_at(t):
    for i in range(len(CUTS) - 1):
        if t < CUTS[i + 1]: return i, t - CUTS[i], CUTS[i + 1] - CUTS[i]
    return len(CUTS) - 2, t - CUTS[-2], CUTS[-1] - CUTS[-2]

def word_time(line, word):
    """Approximate time a word is spoken, by character position."""
    x = L[line]; i = x['text'].find(word)
    return x['start'] + (x['end'] - x['start']) * i / len(x['text'])

# ---------- drawing helpers ----------
def hexc(h): h = h.lstrip('#'); return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
def rr(d, box, r, fill, o=7): d.rounded_rectangle(box, r, fill=fill, outline=OL, width=o)
def ell(d, box, fill, o=7): d.ellipse(box, fill=fill, outline=OL, width=o)
def poly(d, pts, fill, o=7): d.polygon(pts, fill=fill, outline=OL, width=o)
def limb(d, p0, p1, w, fill, o=7):
    for col, ww in ((OL, w + 2 * o), (fill, w)):
        d.line([p0, p1], fill=col, width=int(ww))
        for p in (p0, p1): d.ellipse((p[0] - ww / 2, p[1] - ww / 2, p[0] + ww / 2, p[1] + ww / 2), fill=col)
def rot_rect(cx, cy, w, h, a):
    c, s = math.cos(a), math.sin(a)
    return [(cx + x * c - y * s, cy + x * s + y * c) for x, y in ((-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2))]
def star(cx, cy, r, k=4, inner=.35, a0=0):
    pts = []
    for i in range(k * 2):
        rr_ = r if i % 2 == 0 else r * inner; a = a0 + math.pi * i / k
        pts.append((cx + rr_ * math.sin(a), cy - rr_ * math.cos(a)))
    return pts
def gradient(top, bot, w=W, h=H):
    g = Image.new('RGB', (1, h))
    for y in range(h):
        f = y / (h - 1); g.putpixel((0, y), tuple(int(top[i] + (bot[i] - top[i]) * f) for i in range(3)))
    return g.resize((w, h))
def text(d, xy, s, size, fill=(255, 230, 0), stroke=10, anchor='mm'):
    d.text(xy, s, font=font(size), fill=fill, stroke_width=stroke, stroke_fill=OL, anchor=anchor)

SKIN_P = hexc('e8b98a'); TWIST = hexc('2b1b12'); GOLD = hexc('ffc21a'); CREAM = hexc('f3e7c9')

def face(d, hx, hy, s, eyes='open', mouth='smile', brow='calm', slits=False, look=(0, 0)):
    o = max(4, int(6 * s))
    for side in (-1, 1):
        ex, ey = hx + side * 58 * s, hy - 5 * s
        if eyes == 'open':
            ell(d, (ex - 24 * s, ey - 30 * s, ex + 24 * s, ey + 30 * s), (255, 255, 255), o)
            px, py = ex + look[0] * 8 * s, ey + 4 * s + look[1] * 8 * s
            d.ellipse((px - 12 * s, py - 14 * s, px + 12 * s, py + 14 * s), fill=OL)
            d.ellipse((px - 4 * s, py - 9 * s, px + 3 * s, py - 2 * s), fill=(255, 255, 255))
        elif eyes == 'closed':
            d.arc((ex - 24 * s, ey - 14 * s, ex + 24 * s, ey + 22 * s), 10, 170, fill=OL, width=o + 2)
        elif eyes == 'shades':
            pass
        # brows
        by = ey - 44 * s
        if brow == 'calm': p0, p1 = (ex - 26 * s, by + 2 * s), (ex + 26 * s, by - 2 * s * side)
        elif brow == 'angry': p0, p1 = (ex - 26 * s * side, by - 8 * s), (ex + 26 * s * side, by + 10 * s)
        elif brow == 'sly': p0, p1 = (ex - 26 * s, by + (8 if side < 0 else -10) * s), (ex + 26 * s, by + (2 if side < 0 else -2) * s)
        else: p0, p1 = (ex - 26 * s, by - 10 * s), (ex + 26 * s, by - 10 * s)
        d.line([p0, p1], fill=OL, width=int(14 * s))
        if slits:  # two slits on his left brow (viewer's right), one on the right
            n = 2 if side > 0 else 1
            for j in range(n):
                f = .55 + j * .2 if side > 0 else .3
                cx = p0[0] + (p1[0] - p0[0]) * f; cy = p0[1] + (p1[1] - p0[1]) * f
                d.line([(cx - 3 * s, cy - 10 * s), (cx + 3 * s, cy + 10 * s)], fill=SKIN_P, width=int(6 * s))
    my = hy + 62 * s
    if mouth == 'smile': d.arc((hx - 45 * s, my - 35 * s, hx + 45 * s, my + 20 * s), 20, 160, fill=OL, width=o + 2)
    elif mouth == 'grin':
        d.chord((hx - 55 * s, my - 30 * s, hx + 55 * s, my + 40 * s), 0, 180, fill=(255, 255, 255), outline=OL, width=o)
    elif mouth == 'open':
        ell(d, (hx - 32 * s, my - 18 * s, hx + 32 * s, my + 36 * s), hexc('7a1020'), o)
        d.ellipse((hx - 18 * s, my + 12 * s, hx + 18 * s, my + 32 * s), fill=hexc('ff6b7a'))
    elif mouth == 'o': ell(d, (hx - 16 * s, my - 10 * s, hx + 16 * s, my + 24 * s), hexc('7a1020'), o)
    elif mouth == 'smirk': d.line([(hx - 30 * s, my + 8 * s), (hx + 10 * s, my + 6 * s), (hx + 38 * s, my - 12 * s)], fill=OL, width=o + 3, joint='curve')
    elif mouth == 'flat': d.line([(hx - 30 * s, my + 5 * s), (hx + 30 * s, my + 5 * s)], fill=OL, width=o + 2)

def kid(d, x, y, s, skin, shirt, pants, shoes='#ffffff', sleeves=None, arms=(12, 12), eyes='open', mouth='smile',
        brow='calm', hair=None, kind=None, look=(0, 0), bob=0):
    """Feet at (x,y). arms=(left, right) degrees from straight down, outward positive."""
    o = max(4, int(7 * s)); y = y + bob
    skin, shirt, pants, shoes = [hexc(c) if isinstance(c, str) else c for c in (skin, shirt, pants, shoes)]
    sleeves = hexc(sleeves) if isinstance(sleeves, str) else (sleeves or shirt)
    # legs
    for side in (-1, 1):
        rr(d, (x + side * 55 * s - 38 * s, y - 175 * s, x + side * 55 * s + 38 * s, y - 20 * s), 14 * s, pants, o)
        rr(d, (x + side * 55 * s - 46 * s, y - 40 * s, x + side * 55 * s + 50 * s, y), 18 * s, shoes, o)
    # arms (behind body edges)
    hands = []
    for side, a in ((-1, arms[0]), (1, arms[1])):
        sx, sy = x + side * 112 * s, y - 375 * s
        ar = math.radians(a); ex, ey = sx + side * math.sin(ar) * 175 * s, sy + math.cos(ar) * 175 * s
        limb(d, (sx, sy), (ex, ey), 58 * s, sleeves, o)
        hands.append((ex, ey))
    # body
    rr(d, (x - 120 * s, y - 410 * s, x + 120 * s, y - 150 * s), 40 * s, shirt, o)
    if kind == 'pezzo':
        d.rectangle((x - 6 * s, y - 400 * s, x + 6 * s, y - 160 * s), fill=OL)
        for j in range(4): d.ellipse((x + 16 * s, y - (370 - j * 55) * s, x + 30 * s, y - (356 - j * 55) * s), fill=CREAM)
        rr(d, (x - 120 * s, y - 180 * s, x + 120 * s, y - 150 * s), 10 * s, CREAM, o)
    for hx_, hy_ in hands: ell(d, (hx_ - 32 * s, hy_ - 32 * s, hx_ + 32 * s, hy_ + 32 * s), skin, o)
    # neck + head
    hx, hy = x, y - 560 * s
    if kind == 'pezzo':  # twists behind head
        for k in range(-4, 5):
            if abs(k) < 3: continue
            tx = hx + k * 42 * s
            rr(d, (tx - 15 * s, hy - 60 * s, tx + 15 * s, hy + 105 * s), 15 * s, TWIST, o - 1)
    rr(d, (hx - 150 * s, hy - 135 * s, hx + 150 * s, hy + 130 * s), 90 * s, skin, o)
    if hair: hair(d, hx, hy, s)
    if kind == 'pezzo':
        d.pieslice((hx - 162 * s, hy - 250 * s, hx + 162 * s, hy + 40 * s), 180, 360, fill=hexc('151515'), outline=OL, width=o)
        rr(d, (hx - 170 * s, hy - 128 * s, hx + 170 * s, hy - 70 * s), 22 * s, hexc('262626'), o)
        for k in (-2, -1, 1, 2):  # twists falling past cuff
            tx = hx + k * 58 * s
            rr(d, (tx - 13 * s, hy - 80 * s, tx + 13 * s, hy - 35 * s), 13 * s, TWIST, o - 2)
    if kind == 'cop':
        rr(d, (hx - 160 * s, hy - 150 * s, hx + 160 * s, hy - 85 * s), 18 * s, hexc('1d2f6b'), o)
        poly(d, [(hx - 150 * s, hy - 140 * s), (hx - 120 * s, hy - 250 * s), (hx + 120 * s, hy - 250 * s), (hx + 150 * s, hy - 140 * s)], hexc('24398a'), o)
        poly(d, star(hx, hy - 185 * s, 40 * s, 5, .45), GOLD, o - 2)
        rr(d, (hx - 175 * s, hy - 95 * s, hx + 175 * s, hy - 70 * s), 12 * s, hexc('111a3d'), o)
    face(d, hx, hy, s, eyes, mouth, brow, slits=(kind == 'pezzo'), look=look)
    if kind == 'cop':  # shades + mustache
        for side in (-1, 1):
            rr(d, (hx + side * 58 * s - 48 * s, hy - 35 * s, hx + side * 58 * s + 48 * s, hy + 25 * s), 18 * s, hexc('101010'), o)
            d.line([(hx + side * 58 * s - 30 * s, hy - 22 * s), (hx + side * 58 * s - 10 * s, hy - 22 * s)], fill=(120, 140, 200), width=int(8 * s))
        d.line([(hx - 30 * s, hy - 5 * s), (hx + 30 * s, hy - 5 * s)], fill=OL, width=int(10 * s))
        d.chord((hx - 70 * s, hy + 20 * s, hx + 70 * s, hy + 80 * s), 180, 360, fill=hexc('3a2414'), outline=OL, width=o)
        rr(d, (x - 60 * s, y - 360 * s, x - 10 * s, y - 320 * s), 8 * s, GOLD, o - 2)  # badge
    if kind == 'pezzo':  # gold chain + crowned P
        d.arc((x - 80 * s, y - 440 * s, x + 80 * s, y - 280 * s), 20, 160, fill=OL, width=int(16 * s))
        d.arc((x - 80 * s, y - 440 * s, x + 80 * s, y - 280 * s), 20, 160, fill=GOLD, width=int(9 * s))
        cx, cy = x, y - 262 * s
        ell(d, (cx - 34 * s, cy - 30 * s, cx + 34 * s, cy + 38 * s), GOLD, o - 2)
        poly(d, [(cx - 30 * s, cy - 28 * s), (cx - 26 * s, cy - 58 * s), (cx - 10 * s, cy - 40 * s), (cx, cy - 64 * s), (cx + 10 * s, cy - 40 * s), (cx + 26 * s, cy - 58 * s), (cx + 30 * s, cy - 28 * s)], GOLD, o - 3)
        d.text((cx, cy + 6 * s), 'P', font=font(max(10, int(44 * s))), fill=OL, anchor='mm')
    return hands

def pezzo(d, x, y, s, **kw):
    kw.setdefault('arms', (10, 10))
    return kid(d, x, y, s, SKIN_P, '#141414', '#2d3a55', '#f5f5f5', sleeves=CREAM, kind='pezzo', **kw)

def house(d, x, ground, w, h, wall, roof, door='#7a3b1d', win_lit=False):
    rr(d, (x, ground - h, x + w, ground), 6, hexc(wall))
    poly(d, [(x - 30, ground - h + 4), (x + w / 2, ground - h - w * .48), (x + w + 30, ground - h + 4)], hexc(roof))
    rr(d, (x + w * .4, ground - h * .42, x + w * .6, ground), 10, hexc(door))
    wc = hexc('ffe08a') if win_lit else hexc('bfe6ff')
    for wx in (x + w * .12, x + w * .66):
        rr(d, (wx, ground - h * .8, wx + w * .22, ground - h * .52), 6, wc)
        d.line([(wx + w * .11, ground - h * .8), (wx + w * .11, ground - h * .52)], fill=OL, width=5)

def cloud(d, x, y, s):
    for dx, dy, r in ((0, 0, 60), (60, -25, 70), (125, 0, 55), (60, 15, 60)):
        d.ellipse((x + (dx - r) * s, y + (dy - r) * s, x + (dx + r) * s, y + (dy + r) * s), fill=(255, 255, 255))

# ---------- backgrounds (cached per process) ----------
_bg = {}
def bg(name):
    if name in _bg: return _bg[name].copy()
    if name in ('town', 'yard', 'yard_red'):
        red = name == 'yard_red'
        im = gradient(hexc('ff3b2f' if red else '4fb3ff'), hexc('ff9a4a' if red else 'c9efff'))
        d = ImageDraw.Draw(im)
        if not red:
            d.ellipse((780, 160, 960, 340), fill=hexc('fff27a'), outline=OL, width=7)
            cloud(d, 90, 330, 1.1); cloud(d, 560, 470, .8)
        else:
            d.ellipse((780, 160, 960, 340), fill=hexc('ffd0a0'), outline=OL, width=7)
        g = 1350
        rr(d, (-20, g, W + 20, H + 20), 0, hexc('7a1f12' if red else '5fd35a'))
        if name == 'town':
            cols = [('ff8fa3', 'c2185b'), ('ffd166', 'e76f51'), ('8ecae6', '264653'), ('b8f2a0', '2a9d8f'), ('f4a261', '6d3b1f')]
            for i, x in enumerate(range(-80, W, 260)):
                c = cols[i % len(cols)]; house(d, x, g, 220, 300 + (i % 3) * 60, c[0], c[1])
            rr(d, (-20, g, W + 20, g + 160), 0, hexc('9aa3ad'))
            for x in range(0, W, 140): d.rectangle((x, g + 74, x + 70, g + 86), fill=(255, 255, 255))
            # birthday banner
            d.line([(40, 600), (540, 680), (1040, 600)], fill=OL, width=6)
            for i in range(12):
                f = i / 11; bx = 60 + f * 960; by = 600 + 80 * (1 - (2 * f - 1) ** 2)
                poly(d, [(bx - 30, by), (bx + 30, by), (bx, by + 60)], hexc(['ff4d6d', 'ffd23f', '3bceac', '5e60ce'][i % 4]), 5)
        else:  # Pezzo's house + lawn + fence
            dark = red
            house(d, 230, g, 620, 560, '#ffd84d' if not dark else '#d9a23a', '#e63946' if not dark else '#7b1a1a', win_lit=dark)
            for x in range(-20, W + 40, 70):
                rr(d, (x, g + 120, x + 46, g + 250), 8, hexc('ffffff' if not dark else 'd8c8c8'), 6)
            rr(d, (-20, g + 160, W + 20, g + 190), 6, hexc('ffffff' if not dark else 'd8c8c8'), 6)
        _bg[name] = im
    elif name == 'party':
        im = gradient(hexc('7b5cff'), hexc('c86bff')); d = ImageDraw.Draw(im)
        for x in range(-100, W + 100, 180):
            d.arc((x, 120, x + 180, 300), 0, 180, fill=hexc('ffd23f'), width=14)
        for i in range(60):
            r_ = random.Random(i); cx, cy = r_.uniform(0, W), r_.uniform(300, 1200)
            d.ellipse((cx - 9, cy - 9, cx + 9, cy + 9), fill=hexc(['ff4d6d', 'ffd23f', '3bceac', 'ffffff'][i % 4]))
        rr(d, (-20, 1300, W + 20, H + 20), 0, hexc('8a4b2a'))
        _bg[name] = im
    elif name == 'burst':
        im = Image.new('RGB', (W, H), hexc('5a2bd6')); d = ImageDraw.Draw(im)
        for i in range(24):
            a0 = i * 2 * math.pi / 24; a1 = a0 + math.pi / 24
            d.polygon([(W / 2, H * .42), (W / 2 + 3000 * math.cos(a0), H * .42 + 3000 * math.sin(a0)), (W / 2 + 3000 * math.cos(a1), H * .42 + 3000 * math.sin(a1))], fill=hexc('7b4dff'))
        _bg[name] = im
    elif name == 'gold':
        im = Image.new('RGB', (W, H), hexc('ff9f1c')); d = ImageDraw.Draw(im)
        for i in range(24):
            a0 = i * 2 * math.pi / 24; a1 = a0 + math.pi / 24
            d.polygon([(W / 2, H * .42), (W / 2 + 3000 * math.cos(a0), H * .42 + 3000 * math.sin(a0)), (W / 2 + 3000 * math.cos(a1), H * .42 + 3000 * math.sin(a1))], fill=hexc('ffc93c'))
        _bg[name] = im
    return _bg[name].copy()

def ease(x): x = max(0, min(1, x)); return x * x * (3 - 2 * x)
def pop(lt, at, d=.18):
    x = (lt - at) / d
    if x < 0: return 0
    if x > 1: return 1
    return 1.25 * math.sin(x * math.pi * .5) - .25 * math.sin(x * math.pi) * 0  # overshoot-ish
def popscale(t, at):
    x = (t - at) / .2
    if x < 0: return 0
    if x >= 1: return 1
    return .5 + .75 * x - .25 * x * x + .25 * math.sin(x * math.pi)

def talking(t, li):
    x = L[li]
    return x['start'] <= t <= x['end'] and int(t * 10) % 2 == 0

def saucer(d, cx, cy, s, t):
    ell(d, (cx - 110 * s, cy - 130 * s, cx + 110 * s, cy + 10 * s), hexc('a8e6ff'))
    ell(d, (cx - 300 * s, cy - 50 * s, cx + 300 * s, cy + 70 * s), hexc('b8c0cc'))
    rr(d, (cx - 220 * s, cy - 5 * s, cx + 220 * s, cy + 40 * s), 18 * s, hexc('24398a'), 6)
    d.text((cx, cy + 18 * s), 'WISH POLICE', font=font(int(34 * s)), fill=(255, 255, 255), anchor='mm')
    on = int(t * 6) % 2
    ell(d, (cx - 90 * s, cy - 175 * s, cx - 10 * s, cy - 125 * s), hexc('ff2a2a' if on else '701010'))
    ell(d, (cx + 10 * s, cy - 175 * s, cx + 90 * s, cy - 125 * s), hexc('2a6bff' if not on else '10204f'))

# ---------- shots: each returns (world image, zoom, focus) ----------
def s0(t, lt, dur):
    im = bg('town'); d = ImageDraw.Draw(im)
    walk = lt * 2.2
    pezzo(d, 540, 1560, 1.15, arms=(14 + 10 * math.sin(walk * 3), 14 - 10 * math.sin(walk * 3)), bob=-abs(math.sin(walk * 3)) * 14,
          mouth='open' if talking(t, 0) else 'smile')
    # the fountain sign
    rr(im_d := d, (300, 470, 780, 560), 26, hexc('ffffff'))
    text(d, (540, 515), 'HAPPY 10TH!', 58, fill=hexc('ff4d6d'), stroke=6)
    return im, 1.0 + .06 * lt / dur, (540, 1100)

def s1(t, lt, dur):
    tA, tB = word_time(1, 'Toys'), word_time(1, 'A dog')
    im = bg('town'); d = ImageDraw.Draw(im)
    if t < tA:  # money rain
        r_ = random.Random(3)
        for i in range(40):
            x0 = r_.uniform(0, W); sp = r_.uniform(500, 900); ph = r_.uniform(0, 2000)
            y0 = (ph + sp * lt) % 2100 - 150; a = lt * r_.uniform(-3, 3)
            poly(d, rot_rect(x0, y0, 120, 62, a), hexc('7ed957'), 5)
            d.text((x0, y0), '$', font=font(40), fill=hexc('1d6b1d'), anchor='mm')
        kid(d, 540, 1600, 1.15, '#8d5524', '#2ec4b6', '#264653', arms=(150, 150), mouth='grin', eyes='open',
            hair=lambda d, hx, hy, s: d.chord((hx - 155 * s, hy - 150 * s, hx + 155 * s, hy + 20 * s), 180, 360, fill=OL))
        return im, 1.04, (540, 1050)
    if t < tB:  # giant toy robot
        rx, ry = 760, 1580; o = 8
        rr(d, (rx - 150, ry - 520, rx + 150, ry - 140), 30, hexc('ff6b6b'), o)
        rr(d, (rx - 120, ry - 760, rx + 120, ry - 540), 30, hexc('cfd8dc'), o)
        for ex in (-50, 50): ell(d, (rx + ex - 30, ry - 690, rx + ex + 30, ry - 630), hexc('ffd23f'), o)
        d.line([(rx, ry - 760), (rx, ry - 830)], fill=OL, width=10); ell(d, (rx - 22, ry - 860, rx + 22, ry - 816), hexc('ff4d6d'), o)
        for lx in (-80, 50): rr(d, (rx + lx, ry - 150, rx + lx + 40, ry), 10, hexc('90a4ae'), o)
        kid(d, 340, 1600, 1.0, '#f1c27d', '#ff9f1c', '#3a86ff', arms=(70, 110), mouth='grin',
            hair=lambda d, hx, hy, s: d.chord((hx - 155 * s, hy - 150 * s, hx + 155 * s, hy + 20 * s), 180, 360, fill=hexc('d4a017'), outline=OL, width=7))
        return im, 1.04 + .04 * (t - tA), (540, 1100)
    # talking dog
    dx, dy = 680, 1560; o = 8; br = hexc('c68642')
    rr(d, (dx - 170, dy - 260, dx + 130, dy - 90), 70, br, o)
    for lx in (-140, -60, 40, 100): rr(d, (dx + lx, dy - 120, dx + lx + 40, dy), 16, br, o)
    rr(d, (dx + 60, dy - 420, dx + 260, dy - 230), 70, br, o)
    ell(d, (dx + 40, dy - 440, dx + 110, dy - 330), hexc('8b5a2b'), o)
    ell(d, (dx + 150, dy - 360, dx + 190, dy - 320), (255, 255, 255), 5); d.ellipse((dx + 162, dy - 350, dx + 182, dy - 328), fill=OL)
    ell(d, (dx + 235, dy - 330, dx + 275, dy - 300), OL, 3)
    talk = int(t * 10) % 2
    d.arc((dx + 170, dy - 310, dx + 250, dy - 250), 20, 150, fill=OL, width=8)
    if talk: ell(d, (dx + 195, dy - 285, dx + 235, dy - 245), hexc('7a1020'), 5)
    rr(d, (dx - 130, dy - 760, dx + 340, dy - 560), 50, (255, 255, 255))
    poly(d, [(dx + 120, dy - 565), (dx + 170, dy - 565), (dx + 150, dy - 470)], (255, 255, 255))
    d.rectangle((dx + 122, dy - 575, dx + 168, dy - 555), fill=(255, 255, 255))
    text(d, (dx + 105, dy - 660), "WHAT'S UP.", 62, fill=OL, stroke=0)
    kid(d, 280, 1600, 1.0, '#ffdbac', '#e63946', '#1d3557', arms=(35, 35), mouth='o', eyes='open', look=(1, 0),
        hair=lambda d, hx, hy, s: d.chord((hx - 155 * s, hy - 150 * s, hx + 155 * s, hy + 20 * s), 180, 360, fill=hexc('5a3825'), outline=OL, width=7))
    return im, 1.06, (540, 1150)

def s2(t, lt, dur):
    tw = word_time(2, 'and wished')
    im = bg('party'); d = ImageDraw.Draw(im)
    closed = t >= word_time(2, 'I closed')
    hands = pezzo(d, 540, 1700, 1.25, arms=(-35, -35) if closed else (12, 12), eyes='closed' if closed else 'open',
                  mouth='open' if talking(t, 2) else ('smirk' if t > tw else 'smile'))
    # table + cake in front
    rr(d, (-20, 1660, W + 20, 1760), 14, hexc('ffffff'))
    rr(d, (300, 1440, 780, 1670), 30, hexc('ff8fab'))
    rr(d, (300, 1440, 780, 1500), 30, hexc('fff0f5'))
    text(d, (540, 1585), '10', 90, fill=hexc('ffd23f'), stroke=7)
    for i in range(10):
        cx = 330 + i * 46
        rr(d, (cx - 10, 1350, cx + 10, 1445), 6, hexc(['5e60ce', '3bceac', 'ffd23f', 'ff4d6d'][i % 4]), 4)
        fl = 1 + .15 * math.sin(t * 20 + i)
        if t < tw + .3: poly(d, [(cx, 1350 - 52 * fl), (cx - 13, 1335), (cx, 1328), (cx + 13, 1335)], hexc('ffb703'), 4)
    if t >= tw:
        k = t - tw
        for i in range(14):
            r_ = random.Random(i); a = r_.uniform(0, 2 * math.pi); dist = 120 + 900 * ease(k / 1.2) * r_.uniform(.5, 1)
            sx, sy = 540 + math.cos(a) * dist, 1000 + math.sin(a) * dist * .8
            poly(d, star(sx, sy, 40 + 20 * math.sin(k * 8 + i), 4, .3), hexc('fff27a'), 5)
    return im, 1.0 + .12 * ease(lt / dur), (540, 1050)

def s3(t, lt, dur):
    f = ease(lt / .9)
    im = Image.blend(bg('yard'), bg('yard_red'), f); d = ImageDraw.Draw(im)
    land = 1.0 + .2 * (dur - 1.0)
    p = ease(lt / land)
    sy = -300 + p * 1580
    if lt > .5:  # tractor beam
        beam = Image.new('RGBA', (W, H)); bd = ImageDraw.Draw(beam)
        bd.polygon([(220, sy + 40), (500, sy + 40), (640, 1450), (80, 1450)], fill=(255, 255, 160, 70))
        im.paste(beam, (0, 0), beam); d = ImageDraw.Draw(im)
    saucer(d, 360, sy, 1.0, t)
    pezzo(d, 800, 1800, .85, arms=(25, 25), eyes='open', mouth='o', look=(0, -1))
    shake = 18 * math.exp(-6 * (lt - land)) * math.sin(lt * 60) if lt > land else 0
    if int(t * 6) % 2 and lt > .8:
        ov = Image.new('RGB', (W, H), (255, 40, 40) if int(t * 3) % 2 else (40, 90, 255)); im = Image.blend(im, ov, .1)
    return im, 1.03, (540 + shake, 1000 + shake * .5)

def s4(t, lt, dur):
    im = bg('yard_red'); d = ImageDraw.Draw(im)
    saucer(d, 850, 520, .55, t)
    on = int(t * 6) % 2
    kid(d, 540, 2350, 2.1, '#c68642', '#24398a', '#1d2f6b', '#111111', arms=(12, 150 if lt > .3 else 30), kind='cop',
        eyes='shades', mouth='open' if talking(t, 4) else 'flat', brow='angry')
    rr(d, (180, 270, 900, 380), 30, hexc('ff2a2a' if on else 'c40000'))
    text(d, (540, 325), 'ILLEGAL WISH', 66, fill=(255, 255, 255), stroke=6)
    return im, 1.0 + .05 * lt / dur, (540, 1000)

def s5(t, lt, dur):
    tl = word_time(5, 'legal')
    im = bg('gold' if t >= tl else 'burst'); d = ImageDraw.Draw(im)
    for i in range(10):
        r_ = random.Random(i + 40)
        poly(d, star(r_.uniform(60, W - 60), r_.uniform(300, 1300), 26 + 14 * math.sin(t * 6 + i), 4, .3), hexc('fff27a'), 4)
    pezzo(d, 540, 2330, 2.0, arms=(30, 165 if t >= tl else 20), eyes='open', brow='sly', mouth='open' if talking(t, 5) else 'smirk')
    if t >= tl:
        sc = popscale(t, tl)
        st = Image.new('RGBA', (700, 260)); sd = ImageDraw.Draw(st)
        sd.rounded_rectangle((10, 10, 690, 250), 30, outline=hexc('0a8f3c'), width=22, fill=(255, 255, 255, 230))
        sd.text((350, 130), 'LEGAL', font=font(150), fill=hexc('0a8f3c'), anchor='mm')
        st = st.rotate(-12, expand=True, resample=Image.BICUBIC)
        if sc > 0:
            st = st.resize((max(1, int(st.width * sc)), max(1, int(st.height * sc))), Image.BICUBIC)
            im.paste(st, (540 - st.width // 2, 520 - st.height // 2), st)
    shake = 14 * math.exp(-7 * (t - tl)) * math.sin(t * 70) if t >= tl else 0
    return im, 1.0 + .05 * lt / dur, (540 + shake, 960)

KIDC = [('#8d5524', '#2ec4b6'), ('#f1c27d', '#ff9f1c'), ('#ffdbac', '#e63946'), ('#c68642', '#5e60ce'), ('#e0ac69', '#06d6a0'),
        ('#6b3e26', '#ffd23f'), ('#ffdbac', '#3a86ff'), ('#f1c27d', '#ef476f')]
def s6(t, lt, dur):
    tp = word_time(6, 'Part two')
    im = bg('yard'); d = ImageDraw.Draw(im)
    # Pezzo in the doorway (the door is drawn by bg)
    pezzo(d, 540, 1350, .62, arms=(20, 150), eyes='open', brow='sly', mouth='smirk')
    # crowd behind fence (rows)
    signs = ['1 WISH PLS', 'PICK ME', 'PONY!!', 'PEZZO!!']
    for row, (yy, sc, n) in enumerate(((1640, .52, 9), (1800, .6, 7), (1990, .72, 6))):
        for i in range(n):
            r_ = random.Random(row * 20 + i); sk, sh = KIDC[(i + row * 3) % len(KIDC)]
            x = (i + .5) * W / n + r_.uniform(-25, 25)
            jump = -abs(math.sin(t * 7 + i * 1.3 + row)) * 30
            up = r_.random() < .5
            hands = kid(d, x, yy, sc, sk, sh, '#2b2d42', arms=(150, 150) if up else (30, 30), mouth='open' if int(t * 8 + i) % 2 else 'grin', bob=jump,
                        hair=lambda d, hx, hy, s, c=r_.choice(['#2b1b12', '#5a3825', '#d4a017', '#111111']): d.chord((hx - 155 * s, hy - 150 * s, hx + 155 * s, hy + 20 * s), 180, 360, fill=hexc(c), outline=OL, width=6))
            if row == 2 and i % 2 == 0:
                hx_ = x; hy_ = yy - 830 * sc + jump
                rr(d, (hx_ - 120, hy_ - 60, hx_ + 120, hy_ + 30), 10, (255, 255, 255), 6)
                d.line([(hx_, hy_ + 30), (hx_, hy_ + 140)], fill=hexc('8a4b2a'), width=14)
                d.text((hx_, hy_ - 15), signs[(i // 2) % 4], font=font(36), fill=OL, anchor='mm')
    if t >= tp:
        sc = popscale(t, tp)
        if sc > 0:
            tx = Image.new('RGBA', (1000, 300)); td = ImageDraw.Draw(tx)
            td.text((500, 150), 'PART 2?', font=font(190), fill=hexc('ffe600'), stroke_width=16, stroke_fill=OL, anchor='mm')
            tx = tx.resize((int(1000 * sc), int(300 * sc)), Image.BICUBIC)
            im.paste(tx, (540 - tx.width // 2, 520 - tx.height // 2), tx)
    return im, 1.0 + .05 * lt / dur, (540, 1100)

SHOTS = [s0, s1, s2, s3, s4, s5, s6]

# ---------- captions + badges ----------
def chunks(line):
    words = line['text'].upper().split(); out = []; cur = ''
    for w_ in words:
        if cur and len(cur) + 1 + len(w_) > 14: out.append(cur); cur = w_
        else: cur = (cur + ' ' + w_).strip()
    out.append(cur)
    n = sum(len(c) for c in out); t = line['start']; res = []
    for c in out:
        d_ = (line['end'] - line['start']) * len(c) / n; res.append((t, t + d_, c)); t += d_
    return res
CAPS = []
for li, l in enumerate(L):
    if li == 6: l = dict(l, text=l['text'].replace(' Part two?', ''), end=word_time(6, 'Part two'))
    CAPS += chunks(l)
def caption_at(t):
    for i, (a, b, c) in enumerate(CAPS):
        nxt = CAPS[i + 1][0] if i + 1 < len(CAPS) else b + .4
        if a <= t < max(b, min(nxt, b + .35)): return a, c
    return None

def badge_at(t):
    if t < CUTS[2]: return 'LVL 1 - ONE WISH'
    if t < CUTS[3]: return 'LVL 10 - BIRTHDAY'
    if t < CUTS[5]: return 'WANTED LVL 5'
    if t < word_time(5, 'legal'): return 'WISH #2'
    return 'LVL 99 - UNLIMITED WISHES'

def frame(i):
    t = i / FPS
    si, lt, dur = shot_at(t)
    im, z, (fx, fy) = SHOTS[si](t, lt, dur)
    cw, ch = W / z, H / z
    x0 = min(max(fx - cw / 2, 0), W - cw); y0 = min(max(fy - ch / 2, 0), H - ch)
    im = im.crop((int(x0), int(y0), int(x0 + cw), int(y0 + ch))).resize((W, H), Image.BICUBIC)
    d = ImageDraw.Draw(im)
    b = badge_at(t)
    bw = font(50).getlength(b) + 70
    rr(d, (540 - bw / 2, 120, 540 + bw / 2, 210), 45, hexc('1b1b2f'), 7)
    d.text((540, 165), b, font=font(50), fill=hexc('ffe600'), anchor='mm')
    c = caption_at(t)
    if c:
        a, s = c; sc = popscale(t, a)
        if sc > 0:
            sz = int(118 * sc)
            while font(sz).getlength(s) > 980 and sz > 40: sz -= 4
            text(d, (540, 1700 if si in (4, 5) else 1470), s, sz, stroke=max(4, int(12 * sc)))
    return im.resize((720, 1280), Image.LANCZOS)

def render(args):
    i, out = args
    p = os.path.join(out, f'{i:05d}.png')
    if not os.path.exists(p): frame(i).save(p)

if __name__ == '__main__':
    out = sys.argv[1]; os.makedirs(out, exist_ok=True)
    if '--sheet' in sys.argv:
        ts = [1.5, 4.2, 5.8, 6.8, 9.0, 11.8, 13.2, 15.8, 17.5, 20.0, 21.5, 24.0, 26.2]
        ims = [frame(int(t * FPS)).resize((270, 480)) for t in ts]
        sheet = Image.new('RGB', (270 * 7, 480 * 2), 'black')
        for k, s_ in enumerate(ims): sheet.paste(s_, ((k % 7) * 270, (k // 7) * 480))
        sheet.save(os.path.join(out, 'sheet.jpg')); print('sheet'); sys.exit()
    n = int(DUR * FPS)
    with Pool(4) as p: p.map(render, [(i, out) for i in range(n)], chunksize=8)
    print('frames', n)
