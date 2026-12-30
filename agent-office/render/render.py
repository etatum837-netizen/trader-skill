"""Draws a storyboard (JSON) as a flat 2D cartoon video. Needs Pillow and ffmpeg.

  python render.py sheet  story.json out.jpg        one frame per shot, for review
  python render.py still  scene.json out.png        a cover image
  python render.py video  story.json out.mp4        the finished short
"""
import array, json, math, os, random, shutil, subprocess, sys, tempfile, wave
from functools import lru_cache
from multiprocessing import Pool
from PIL import Image, ImageDraw, ImageFont

W, H = 1080, 1920          # drawing size
OW, OH = 720, 1280         # delivered size
FPS = 30
RATE = 22050
INK = (28, 24, 40)
GROUND = 1390
HERE = os.path.dirname(os.path.abspath(__file__))
FONT = os.path.join(HERE, "..", "node_modules", "@fontsource", "fredoka", "files", "fredoka-latin-700-normal.woff")

SETTINGS = ["town", "school", "castle", "forest", "beach", "cave", "bedroom", "arena", "sky", "shop"]
MOODS = ["day", "golden", "night", "storm", "magic", "danger"]
SKY = {
    "day": ((64, 170, 255), (190, 232, 255)), "golden": ((255, 150, 80), (255, 224, 150)),
    "night": ((18, 22, 66), (66, 74, 150)), "storm": ((62, 72, 98), (136, 148, 170)),
    "magic": ((92, 40, 170), (240, 140, 230)), "danger": ((96, 12, 30), (240, 96, 60)),
}
TINT = {"day": None, "golden": (255, 150, 60, 34), "night": (20, 24, 90, 96), "storm": (40, 50, 80, 80),
        "magic": (140, 50, 200, 52), "danger": (170, 10, 20, 58)}
COLORS = {"red": (232, 66, 66), "blue": (58, 120, 240), "green": (54, 178, 96), "yellow": (255, 204, 50),
          "purple": (150, 84, 220), "orange": (255, 140, 46), "pink": (255, 120, 180), "white": (244, 244, 250),
          "black": (44, 42, 56), "brown": (142, 92, 56), "teal": (36, 178, 178), "gray": (140, 146, 160)}


@lru_cache(None)
def font(size):
    try:
        return ImageFont.truetype(FONT, size)
    except OSError:
        return ImageFont.load_default(size)


def mix(a, b, k):
    return tuple(int(a[i] + (b[i] - a[i]) * k) for i in range(3))


def ease(k):
    k = max(0.0, min(1.0, k))
    return k * k * (3 - 2 * k)


# ---------- shape helpers ----------
def limb(d, pts, w, fill, ink=9):
    for width, col in ((w + ink * 2, INK), (w, fill)):
        d.line(pts, fill=col, width=int(width), joint="curve")
        r = width / 2
        for x, y in (pts[0], pts[-1]):
            d.ellipse((x - r, y - r, x + r, y + r), fill=col)


def ball(d, x, y, rx, ry, fill, ink=9):
    d.ellipse((x - rx, y - ry, x + rx, y + ry), fill=fill, outline=INK, width=ink)


def box(d, x0, y0, x1, y1, fill, r=0, ink=8):
    d.rounded_rectangle((min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)), r, fill=fill, outline=INK if ink else None, width=ink)


def poly(d, pts, fill, ink=8):
    d.polygon(pts, fill=fill)
    if ink:
        d.line(list(pts) + [pts[0], pts[1]], fill=INK, width=ink, joint="curve")


def star(d, x, y, r, fill, ink=0, rot=0.0, points=5, inner=0.45):
    pts = []
    for i in range(points * 2):
        a = rot - math.pi / 2 + i * math.pi / points
        q = r if i % 2 == 0 else r * inner
        pts.append((x + math.cos(a) * q, y + math.sin(a) * q))
    poly(d, pts, fill, ink)


def text(d, x, y, s, size, fill, stroke=0, anchor="mm", max_w=None):
    while max_w and size > 22 and font(size).getlength(s) > max_w:
        size -= 4
    d.text((x, y), s, font=font(size), fill=fill, anchor=anchor, stroke_width=stroke, stroke_fill=INK)


# ---------- backgrounds ----------
def house(d, x, w, h, wall, roof, rnd):
    y = GROUND - 60
    box(d, x, y - h, x + w, y, wall)
    poly(d, [(x - 26, y - h), (x + w / 2, y - h - 130), (x + w + 26, y - h)], roof)
    box(d, x + w / 2 - 34, y - 130, x + w / 2 + 34, y, mix(roof, INK, .35), 8)
    d.ellipse((x + w / 2 + 12, y - 70, x + w / 2 + 22, y - 60), fill=(255, 220, 90))
    for wx in (x + 26, x + w - 92):
        for wy in range(int(y - h + 30), int(y - 190), 120):
            box(d, wx, wy, wx + 66, wy + 72, (255, 238, 160) if rnd.random() > .4 else (170, 222, 255), 6, 7)
            d.line((wx + 33, wy, wx + 33, wy + 72), fill=INK, width=5)


def tree(d, x, y, s, leaf):
    limb(d, [(x, y), (x, y - 150 * s)], 32 * s, (134, 88, 54))
    for ox, oy, r in ((-60, -190, 78), (60, -190, 78), (0, -260, 96)):
        ball(d, x + ox * s, y + oy * s, r * s, r * s, leaf)
    for ox, oy, r in ((-60, -190, 68), (60, -190, 68), (0, -250, 86)):
        d.ellipse((x + (ox - r) * s, y + (oy - r) * s, x + (ox + r) * s, y + (oy + r) * s), fill=leaf)
    d.ellipse((x - 50 * s, y - 320 * s, x + 6 * s, y - 270 * s), fill=mix(leaf, (255, 255, 255), .3))


@lru_cache(8)
def background(setting, mood):
    rnd = random.Random(setting)
    im = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(im)
    top, low = SKY[mood]
    for y in range(0, GROUND, 4):
        d.rectangle((0, y, W, y + 4), fill=mix(top, low, y / GROUND))
    if mood == "night":
        for _ in range(90):
            x, y, r = rnd.randrange(W), rnd.randrange(900), rnd.choice((2, 3, 5))
            d.ellipse((x - r, y - r, x + r, y + r), fill=(255, 250, 210))
        ball(d, 860, 260, 96, 96, (255, 246, 200), 0)
        ball(d, 826, 240, 80, 80, mix(top, low, .18), 0)
    elif mood in ("day", "golden"):
        d.ellipse((770, 130, 970, 330), fill=(255, 240, 150))
        d.ellipse((790, 150, 950, 310), fill=(255, 216, 70))
    grass = (104, 200, 92)
    if setting in ("town", "school", "shop", "castle", "arena"):
        d.ellipse((-300, 1020, 700, 1700), fill=mix(grass, low, .5))
        d.ellipse((400, 980, 1500, 1700), fill=mix(grass, low, .4))
    if setting == "town":
        walls = [(255, 170, 130), (140, 210, 255), (255, 226, 130), (200, 170, 255), (160, 230, 180)]
        roofs = [(210, 70, 70), (70, 90, 190), (170, 90, 50), (110, 60, 160), (40, 130, 110)]
        for i, x in enumerate((-60, 190, 610, 850)):
            house(d, x, 230, rnd.choice((330, 420, 500)), walls[i], roofs[i], rnd)
    elif setting == "school":
        box(d, 90, 760, 990, GROUND - 60, (240, 130, 96))
        poly(d, [(350, 760), (540, 600), (730, 760)], (190, 70, 60))
        ball(d, 540, 700, 42, 42, (255, 255, 240))
        d.line((540, 700, 540, 672), fill=INK, width=6); d.line((540, 700, 562, 708), fill=INK, width=6)
        box(d, 390, 790, 690, 870, (255, 246, 210), 10); text(d, 540, 830, "SCHOOL", 60, INK)
        for r in (900, 1090):
            for x in (130, 260, 720, 850):
                box(d, x, r, x + 100, r + 120, (170, 222, 255), 6)
        box(d, 450, 1090, 630, GROUND - 60, (90, 110, 180), 10)
    elif setting == "shop":
        box(d, 110, 700, 970, GROUND - 60, (255, 226, 170))
        box(d, 160, 740, 920, 850, (120, 60, 160), 16); text(d, 540, 795, "MAGIC SHOP", 82, (255, 220, 80))
        for i in range(8):
            x = 110 + i * 107.5
            box(d, x, 880, x + 107.5, 990, (236, 74, 74) if i % 2 else (255, 250, 240), 0, 6)
        box(d, 160, 1040, 600, 1260, (170, 222, 255), 8)
        for i, c in enumerate(("red", "green", "purple", "yellow")):
            ball(d, 220 + i * 105, 1215, 34, 38, COLORS[c], 6)
        box(d, 680, 1030, 880, GROUND - 60, (142, 92, 56), 10)
    elif setting == "castle":
        stone = (176, 180, 200)
        for x in (60, 800):
            box(d, x, 560, x + 220, GROUND - 60, stone)
            poly(d, [(x - 24, 560), (x + 110, 350), (x + 244, 560)], (90, 80, 190))
            box(d, x + 78, 660, x + 142, 790, (255, 226, 120), 30)
        box(d, 270, 780, 810, GROUND - 60, mix(stone, (255, 255, 255), .15))
        for x in range(270, 810, 108):
            box(d, x, 720, x + 62, 790, stone)
        box(d, 430, 1000, 650, GROUND - 60, (110, 70, 44), 100)
        for x in (330, 690):
            box(d, x, 860, x + 60, 1010, (220, 60, 70)); star(d, x + 30, 920, 22, (255, 216, 70))
    elif setting == "arena":
        for r in range(6):
            y = 700 + r * 92
            box(d, -20, y, W + 20, y + 100, (190 - r * 9, 150 - r * 7, 120 - r * 6), 0, 5)
            for x in range(20 + (r % 2) * 40, W, 80):
                d.ellipse((x, y + 18, x + 52, y + 74), fill=rnd.choice(list(COLORS.values())))
                d.ellipse((x + 9, y, x + 43, y + 36), fill=rnd.choice(((255, 214, 178), (200, 140, 100), (120, 78, 54))))
        for x in (110, 850):
            limb(d, [(x + 60, 700), (x + 60, 500)], 14, (120, 90, 60)); poly(d, [(x + 60, 500), (x + 200, 545), (x + 60, 600)], (232, 66, 66))
    elif setting == "forest":
        for x, s in ((80, 2.0), (420, 1.7), (760, 2.1), (1030, 1.8)):
            tree(d, x, 1240, s, mix((40, 130, 80), low, .22))
        for x, s in ((-10, 1.6), (240, 1.25), (870, 1.35), (1090, 1.6)):
            tree(d, x, GROUND - 30, s, (52, 158, 88))
    elif setting == "beach":
        d.rectangle((0, 1080, W, GROUND), fill=(44, 160, 220))
        for y in range(1110, 1330, 46):
            for x in range(-40 + (y % 3) * 50, W, 210):
                d.arc((x, y, x + 120, y + 34), 190, 350, fill=(210, 244, 255), width=7)
        for x, lean in ((130, 60), (950, -70)):
            limb(d, [(x, GROUND), (x + lean * .4, 1080), (x + lean, 830)], 34, (170, 120, 74))
            for a in range(0, 360, 60):
                q = math.radians(a)
                limb(d, [(x + lean, 830), (x + lean + math.cos(q) * 100, 790 + math.sin(q) * 50), (x + lean + math.cos(q) * 180, 860 + math.sin(q) * 60)], 26, (50, 170, 90), 6)
        grass = (246, 218, 150)
    elif setting == "cave":
        d.rectangle((0, 0, W, H), fill=mix((58, 50, 82), top, .22))
        d.ellipse((160, 480, 920, 1560), fill=mix((96, 84, 130), low, .35))
        for x in range(-20, W, 120):
            poly(d, [(x, -10), (x + 130, -10), (x + 60, rnd.randrange(220, 470))], (44, 38, 64))
        for x, c in ((110, "teal"), (240, "purple"), (860, "pink"), (980, "teal")):
            for ox, h in ((-40, 110), (0, 190), (42, 130)):
                poly(d, [(x + ox - 26, GROUND), (x + ox, GROUND - h), (x + ox + 26, GROUND)], mix(COLORS[c], (255, 255, 255), .2), 6)
        grass = (92, 80, 116)
    elif setting == "bedroom":
        d.rectangle((0, 0, W, H), fill=(120, 170, 220))
        for x in range(0, W, 120):
            d.rectangle((x, 0, x + 60, GROUND), fill=(132, 182, 230))
        box(d, 640, 500, 960, 850, mix(top, low, .5), 10, 16)
        d.line((800, 500, 800, 850), fill=INK, width=12); d.line((640, 675, 960, 675), fill=INK, width=12)
        box(d, 90, 560, 330, 800, (255, 216, 90), 6); star(d, 210, 680, 86, (232, 66, 66), 6)
        box(d, 20, 1130, 620, 1340, (232, 80, 90), 40); box(d, 20, 1000, 90, GROUND, (142, 92, 56), 16)
        box(d, 80, 1080, 270, 1180, (250, 250, 255), 40)
        grass = (190, 136, 92)
    elif setting == "sky":
        for i in range(11):
            x, y, s = rnd.randrange(-60, W), 380 + i * 135, rnd.uniform(.9, 1.7)
            cloud(d, x, y, s, mix(low, (255, 255, 255), .6))
        grass = None
    if grass:
        d.rectangle((0, GROUND - 60, W, H), fill=grass)
        d.line((0, GROUND - 60, W, GROUND - 60), fill=INK, width=8)
        if setting in ("town", "school", "shop", "castle"):
            poly(d, [(0, 1470), (W, 1470), (W, H), (0, H)], (232, 206, 160), 0)
            d.line((0, 1470, W, 1470), fill=mix(grass, INK, .4), width=8)
        dark = mix(grass, INK, .22)
        for _ in range(60):
            x, y = rnd.randrange(W), rnd.randrange(GROUND - 30, H if setting not in ("town", "school", "shop", "castle") else 1450)
            if setting in ("cave", "bedroom", "beach", "arena"):
                d.ellipse((x, y, x + 22, y + 8), fill=dark)
            else:
                d.line((x, y, x + 8, y - 24), fill=dark, width=6); d.line((x + 14, y, x + 12, y - 20), fill=dark, width=6)
    if TINT[mood]:
        im = Image.alpha_composite(im.convert("RGBA"), Image.new("RGBA", im.size, TINT[mood])).convert("RGB")
    return im


def cloud(d, x, y, s, col):
    for ox, oy, r in ((0, 0, 50), (55, -26, 62), (118, -6, 54), (60, 14, 52)):
        d.ellipse((x + (ox - r) * s, y + (oy - r) * s, x + (ox + r) * s, y + (oy + r) * s), fill=col)


# ---------- characters ----------
KINDS = ["pezzo", "boy", "girl", "man", "woman", "king", "wizard", "robot", "dragon", "dog", "monster"]
ACTIONS = ["idle", "talk", "walk", "run", "jump", "cheer", "point", "hold", "scared", "fall", "fly", "grow"]
EMOTIONS = ["happy", "shocked", "sad", "angry", "scared", "smug"]
SKIN = {"boy": (150, 98, 66), "girl": (255, 214, 178), "man": (224, 172, 128), "woman": (120, 78, 54),
        "king": (244, 200, 160), "wizard": (240, 206, 178), "pezzo": (232, 188, 148)}
HAIR = {"boy": (40, 30, 30), "girl": (220, 110, 50), "man": (90, 58, 36), "woman": (36, 26, 30)}


def face(d, x, y, s, emo, t, talking, brow_slits=False, beastly=False):
    blink = (t * 1.0 + x * .001) % 2.7 < .11
    big = 1.25 if emo in ("shocked", "scared") else 1.0
    look = math.sin(t * 1.3 + x) * 5 * s
    for side in (-1, 1):
        ex, ey = x + side * 42 * s, y
        if blink:
            d.line((ex - 20 * s, ey, ex + 20 * s, ey), fill=INK, width=int(8 * s))
        else:
            ball(d, ex, ey, 24 * s * big, 30 * s * big, (255, 255, 255), max(3, int(5 * s)))
            r = 11 * s if emo in ("shocked", "scared") else 14 * s
            d.ellipse((ex + look - r, ey - r, ex + look + r, ey + r), fill=(200, 30, 30) if beastly else INK)
        tilt = {"angry": 16, "smug": 7, "sad": -14, "scared": -12}.get(emo, 0) * s * side
        lift = (56 if emo == "shocked" else 46) * s
        a, b = (ex - 28 * s, ey - lift - tilt), (ex + 28 * s, ey - lift + tilt)
        if side < 0:
            a, b = (ex - 28 * s, ey - lift + tilt * 1), (ex + 28 * s, ey - lift - tilt * 1)
            a, b = (a[0], ey - lift - abs(tilt) if tilt < 0 else ey - lift + abs(tilt)), (b[0], ey - lift + abs(tilt) if tilt < 0 else ey - lift - abs(tilt))
        d.line((*a, *b), fill=INK, width=int(12 * s))
        if brow_slits:
            for k in ((.3, .6) if side < 0 else (.6,)):
                sx, sy = a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k
                d.line((sx - 3 * s, sy - 9 * s, sx + 3 * s, sy + 9 * s), fill=SKIN["pezzo"], width=max(3, int(5 * s)))
    mx, my = x, y + 58 * s
    if talking:
        o = (0.25 + 0.75 * abs(math.sin(t * 11))) * 26 * s
        d.ellipse((mx - 24 * s, my - o * .5, mx + 24 * s, my + o), fill=(120, 26, 40), outline=INK, width=max(3, int(5 * s)))
    elif emo in ("shocked", "scared"):
        d.ellipse((mx - 18 * s, my - 12 * s, mx + 18 * s, my + 26 * s), fill=(120, 26, 40), outline=INK, width=max(3, int(5 * s)))
    elif emo in ("sad", "angry"):
        d.arc((mx - 30 * s, my, mx + 30 * s, my + 36 * s), 200, 340, fill=INK, width=int(8 * s))
    elif emo == "smug":
        d.arc((mx - 20 * s, my - 26 * s, mx + 40 * s, my + 14 * s), 20, 150, fill=INK, width=int(8 * s))
    else:
        d.chord((mx - 34 * s, my - 30 * s, mx + 34 * s, my + 28 * s), 5, 175, fill=(255, 255, 255), outline=INK, width=max(3, int(5 * s)))


def person(d, kind, x, y, s, col, action, emo, t, facing, talking, prop):
    skin = SKIN[kind]
    bob = math.sin(t * 3 + x) * 5 * s
    step = math.sin(t * (15 if action == "run" else 8))
    lean = facing * (26 if action == "run" else 0) * s
    if action in ("jump", "cheer"):
        y -= abs(math.sin(t * 5.5)) * (150 if action == "jump" else 60) * s
    if action == "scared":
        x += math.sin(t * 46) * 6 * s
    hip, sh, hd = y - 150 * s, y - 300 * s + bob, y - 425 * s + bob
    pants = {"pezzo": (52, 60, 96), "king": (120, 40, 60), "wizard": mix(col, INK, .3)}.get(kind, (64, 74, 110))
    robe = kind in ("king", "wizard")
    # legs
    for side in (-1, 1):
        k = side * step * 52 * s if action in ("walk", "run") else 0
        if action in ("jump", "fly", "fall"):
            k = side * 26 * s
        foot = (x + side * 36 * s + k, y - 12 * s - max(0, k * side * .4))
        limb(d, [(x + side * 32 * s, hip), foot], 44 * s, pants, 7 * s)
        ball(d, foot[0] + facing * 12 * s, y - 10 * s, 38 * s, 20 * s, (245, 245, 250) if kind == "pezzo" else (90, 60, 50), int(7 * s))
    # arms: hand targets relative to the shoulder
    idle = (78, 130)
    left, right = (-idle[0], idle[1]), idle
    wave = math.sin(t * 9) * 16
    if action in ("cheer", "jump"):
        left, right = (-112, -130 + wave), (112, -130 - wave)
    elif action == "point":
        right = (170, -20 + wave * .3)
    elif action == "hold" or prop:
        right = (112, -66 + wave * .3)
    elif action in ("walk", "run"):
        left, right = (-60 - step * 60, 96), (60 - step * 60, 96)
    elif action == "scared":
        left, right = (-58, -96), (58, -96)
    elif action == "talk":
        right = (108, 26 + wave * 1.6)
    elif action in ("fly", "fall"):
        left, right = (-150, -40 + wave), (150, -40 - wave)
    if facing < 0:
        left, right = (-right[0], right[1]), (-left[0], left[1])
    sleeve = (246, 236, 208) if kind == "pezzo" else mix(col, (255, 255, 255), .12)
    hands = []
    for (hx, hy), side in ((left, -1), (right, 1)):
        sx = x + side * 66 * s + lean
        h = (x + (hx + side * 6) * s + lean, sh + (hy + 20) * s)
        elbow = ((sx + h[0]) / 2 + side * 16 * s, (sh + 26 * s + h[1]) / 2 + 10 * s)
        limb(d, [(sx, sh + 26 * s), elbow, h], 42 * s, sleeve, 7 * s)
        ball(d, *h, 25 * s, 25 * s, skin, int(7 * s))
        hands.append(h)
    # body
    body = (34, 32, 44) if kind == "pezzo" else col
    if robe:
        poly(d, [(x - 74 * s + lean, sh), (x + 74 * s + lean, sh), (x + 118 * s, y - 26 * s), (x - 118 * s, y - 26 * s)], body, int(8 * s))
    else:
        box(d, x - 82 * s + lean, sh - 4 * s, x + 82 * s + lean, hip + 26 * s, body, 34 * s, int(8 * s))
    if kind == "pezzo":
        d.line((x + lean, sh + 30 * s, x + lean, hip + 14 * s), fill=(246, 236, 208), width=int(7 * s))
        for k in range(3):
            d.ellipse((x + lean + 12 * s, sh + (60 + k * 34) * s, x + lean + 22 * s, sh + (70 + k * 34) * s), fill=(246, 236, 208))
        d.rectangle((x - 74 * s + lean, hip + 4 * s, x + 74 * s + lean, hip + 14 * s), fill=(246, 236, 208))
        d.arc((x - 46 * s + lean, sh - 50 * s, x + 46 * s + lean, sh + 62 * s), 10, 170, fill=(255, 206, 60), width=int(9 * s))
        ball(d, x + lean, sh + 74 * s, 25 * s, 25 * s, (255, 206, 60), int(5 * s))
        text(d, x + lean, sh + 75 * s, "P", int(36 * s), INK)
        poly(d, [(x + lean - 18 * s, sh + 50 * s), (x + lean - 20 * s, sh + 32 * s), (x + lean - 8 * s, sh + 42 * s), (x + lean, sh + 28 * s), (x + lean + 8 * s, sh + 42 * s), (x + lean + 20 * s, sh + 32 * s), (x + lean + 18 * s, sh + 50 * s)], (255, 206, 60), max(2, int(4 * s)))
    elif kind == "king":
        box(d, x - 26 * s, sh, x + 26 * s, y - 30 * s, (250, 248, 240), 0, int(6 * s))
    elif kind == "wizard":
        star(d, x - 34 * s, sh + 120 * s, 20 * s, (255, 220, 80)); star(d, x + 40 * s, sh + 190 * s, 16 * s, (255, 220, 80))
    # head
    hx = x + lean * 1.3
    hair = HAIR.get(kind)
    if kind == "pezzo":
        for i in range(8):
            q = hx + (-98 + i * 28) * s
            if 2 <= i <= 5:
                continue
            limb(d, [(q, hd - 20 * s), (q + math.sin(t * 4 + i) * 6 * s, hd + 78 * s)], 22 * s, (46, 32, 28), 5 * s)
    if kind in ("girl", "woman"):
        ball(d, hx, hd + 16 * s, 118 * s, 122 * s, hair, int(8 * s))
    ball(d, hx, hd, 100 * s, 98 * s, skin, int(9 * s))
    if kind == "pezzo":
        d.pieslice((hx - 108 * s, hd - 128 * s, hx + 108 * s, hd + 60 * s), 180, 360, fill=(26, 24, 34), outline=INK, width=int(8 * s))
        box(d, hx - 112 * s, hd - 64 * s, hx + 112 * s, hd - 26 * s, (46, 44, 58), 16 * s, int(7 * s))
        for i in (0, 1, 6, 7):
            q = hx + (-98 + i * 28) * s
            limb(d, [(q, hd - 14 * s), (q + math.sin(t * 4 + i) * 6 * s, hd + (52 if i in (1, 6) else 84) * s)], 18 * s, (46, 32, 28), 5 * s)
    elif kind in ("boy", "man"):
        d.pieslice((hx - 106 * s, hd - 112 * s, hx + 106 * s, hd + 50 * s), 180, 360, fill=hair, outline=INK, width=int(8 * s))
        for q in range(-80, 90, 40):
            poly(d, [(hx + (q - 24) * s, hd - 32 * s), (hx + q * s, hd - 6 * s if kind == "boy" else hd - 20 * s), (hx + (q + 24) * s, hd - 32 * s)], hair, 0)
    elif kind in ("girl", "woman"):
        d.pieslice((hx - 106 * s, hd - 112 * s, hx + 106 * s, hd + 40 * s), 180, 360, fill=hair, outline=INK, width=int(8 * s))
    elif kind == "king":
        poly(d, [(hx - 84 * s, hd - 62 * s), (hx - 96 * s, hd - 160 * s), (hx - 44 * s, hd - 112 * s), (hx, hd - 176 * s), (hx + 44 * s, hd - 112 * s), (hx + 96 * s, hd - 160 * s), (hx + 84 * s, hd - 62 * s)], (255, 206, 60), int(8 * s))
        ball(d, hx, hd - 92 * s, 14 * s, 14 * s, (232, 66, 66), int(5 * s))
    elif kind == "wizard":
        poly(d, [(hx - 80 * s, hd + 44 * s), (hx + 80 * s, hd + 44 * s), (hx, hd + 230 * s)], (240, 240, 250), int(8 * s))
        poly(d, [(hx - 130 * s, hd - 50 * s), (hx + 130 * s, hd - 50 * s), (hx + 30 * s, hd - 270 * s)], col, int(8 * s))
    face(d, hx + facing * 8 * s, hd + 6 * s, s, emo, t, talking, kind == "pezzo")
    if prop:
        draw_prop(d, prop, *(hands[1] if facing > 0 else hands[0]), s, t)


def creature(d, kind, x, y, s, col, action, emo, t, facing, talking):
    hop = abs(math.sin(t * 6)) * 60 * s if action in ("jump", "cheer", "run", "walk") else math.sin(t * 3) * 6 * s
    y0, y = y, y - max(0, hop)
    f = facing
    if kind == "robot":
        for q in (-50, 50):
            limb(d, [(x + q * s, y - 130 * s), (x + q * s, y - 16 * s)], 40 * s, (120, 128, 146), 7 * s)
        for q in (-1, 1):
            limb(d, [(x + q * 110 * s, y - 280 * s), (x + q * 165 * s, y - (200 + math.sin(t * 6) * 60) * s)], 34 * s, (120, 128, 146), 7 * s)
        box(d, x - 115 * s, y - 330 * s, x + 115 * s, y - 120 * s, col, 26 * s)
        ball(d, x, y - 225 * s, 34 * s, 34 * s, (120, 255, 220) if int(t * 4) % 2 else (40, 150, 140), int(7 * s))
        limb(d, [(x, y - 520 * s), (x, y - 580 * s)], 10 * s, (120, 128, 146), 5 * s); ball(d, x, y - 592 * s, 20 * s, 20 * s, (255, 90, 90), int(6 * s))
        box(d, x - 120 * s, y - 530 * s, x + 120 * s, y - 345 * s, mix(col, (255, 255, 255), .35), 30 * s)
        face(d, x, y - 450 * s, s, emo, t, talking)
    elif kind == "dog":
        limb(d, [(x - f * 110 * s, y - 130 * s), (x - f * 170 * s, y - (210 + math.sin(t * 14) * 30) * s)], 26 * s, col, 6 * s)
        for q in (-80, -30, 40, 85):
            limb(d, [(x + q * s, y - 90 * s), (x + q * s, y - 10 * s)], 32 * s, col, 6 * s)
        ball(d, x, y - 130 * s, 128 * s, 74 * s, col)
        hx, hy = x + f * 110 * s, y - 230 * s
        ball(d, hx, hy, 92 * s, 86 * s, col)
        for q in (-1, 1):
            ball(d, hx + q * 84 * s, hy + 6 * s, 26 * s, 58 * s, mix(col, INK, .35), int(6 * s))
        face(d, hx, hy - 6 * s, s * .85, emo, t, talking); ball(d, hx, hy + 24 * s, 16 * s, 12 * s, INK, 1)
    elif kind == "dragon":
        flap = math.sin(t * 6) * 80 * s
        for q in (-1, 1):
            poly(d, [(x + q * 70 * s, y - 330 * s), (x + q * 380 * s, y - 520 * s - flap), (x + q * 330 * s, y - 300 * s - flap * .4), (x + q * 210 * s, y - 220 * s)], mix(col, (255, 200, 80), .45))
        limb(d, [(x - f * 90 * s, y - 80 * s), (x - f * 260 * s, y - 60 * s), (x - f * 330 * s, y - 150 * s)], 50 * s, col, 7 * s)
        ball(d, x, y - 190 * s, 160 * s, 185 * s, col); ball(d, x, y - 170 * s, 98 * s, 140 * s, mix(col, (255, 246, 190), .65), int(6 * s))
        for q in (-1, 1):
            ball(d, x + q * 90 * s, y - 24 * s, 62 * s, 34 * s, col)
        hx, hy = x + f * 30 * s, y - 440 * s
        for q in (-1, 1):
            poly(d, [(hx + q * 50 * s, hy - 90 * s), (hx + q * 110 * s, hy - 190 * s), (hx + q * 104 * s, hy - 60 * s)], (255, 240, 200))
        ball(d, hx, hy, 134 * s, 116 * s, col); ball(d, hx, hy + 60 * s, 92 * s, 50 * s, mix(col, (255, 255, 255), .2), int(6 * s))
        face(d, hx, hy - 16 * s, s * 1.15, emo, t, talking, beastly=emo == "angry")
    else:
        pts = []
        for i in range(26):
            a = i / 26 * math.tau
            r = (205 if i % 2 else 178) + math.sin(t * 7 + i) * 6
            pts.append((x + math.cos(a) * r * s, y - 210 * s + math.sin(a) * r * 1.1 * s))
        for q in (-80, 80):
            ball(d, x + q * s, y0 - 14 * s, 58 * s, 28 * s, mix(col, INK, .3))
        for q in (-1, 1):
            limb(d, [(x + q * 170 * s, y - 220 * s), (x + q * 270 * s, y - (300 + math.sin(t * 5 + q) * 60) * s)], 50 * s, col, 7 * s)
            poly(d, [(x + q * 70 * s, y - 390 * s), (x + q * 130 * s, y - 500 * s), (x + q * 140 * s, y - 350 * s)], (255, 240, 200))
        poly(d, pts, col)
        face(d, x, y - 250 * s, s * 1.5, emo, t, talking, beastly=emo == "angry")


# ---------- props ----------
PROPS = ["none", "sword", "ring", "crown", "coin", "book", "key", "potion", "chest", "trophy", "phone", "burger", "gem", "hammer", "bomb", "egg", "hat", "sign"]


def draw_prop(d, name, x, y, s, t=0.0):
    gold = (255, 206, 60)
    if name == "sword":
        limb(d, [(x, y), (x + 30 * s, y - 30 * s)], 20 * s, (142, 92, 56), 6 * s)
        limb(d, [(x + 2 * s, y - 66 * s), (x + 66 * s, y - 2 * s)], 18 * s, gold, 6 * s)
        poly(d, [(x + 26 * s, y - 60 * s), (x + 190 * s, y - 250 * s), (x + 230 * s, y - 262 * s), (x + 222 * s, y - 222 * s), (x + 60 * s, y - 26 * s)], (214, 236, 255), int(7 * s))
        d.line((x + 48 * s, y - 48 * s, x + 206 * s, y - 238 * s), fill=(255, 255, 255), width=int(8 * s))
    elif name == "ring":
        ball(d, x, y - 50 * s, 48 * s, 48 * s, gold, int(7 * s)); ball(d, x, y - 50 * s, 26 * s, 26 * s, (120, 90, 40), int(5 * s))
        poly(d, [(x - 28 * s, y - 116 * s), (x, y - 146 * s), (x + 28 * s, y - 116 * s), (x, y - 84 * s)], (232, 50, 80), int(6 * s))
    elif name == "crown":
        poly(d, [(x - 70 * s, y - 10 * s), (x - 80 * s, y - 100 * s), (x - 36 * s, y - 56 * s), (x, y - 120 * s), (x + 36 * s, y - 56 * s), (x + 80 * s, y - 100 * s), (x + 70 * s, y - 10 * s)], gold)
    elif name == "coin":
        w = abs(math.cos(t * 4)) * 54 + 8
        ball(d, x, y - 60 * s, w * s, 56 * s, gold, int(7 * s)); text(d, x, y - 60 * s, "$", int(60 * s), (190, 130, 20))
    elif name == "book":
        box(d, x - 66 * s, y - 120 * s, x + 66 * s, y + 20 * s, (120, 60, 180), 8 * s); star(d, x, y - 50 * s, 38 * s, gold, int(5 * s))
    elif name == "key":
        ball(d, x, y - 120 * s, 36 * s, 36 * s, gold); limb(d, [(x, y - 84 * s), (x, y)], 14 * s, gold, 6 * s); limb(d, [(x, y - 8 * s), (x + 34 * s, y - 8 * s)], 12 * s, gold, 6 * s)
    elif name == "potion":
        box(d, x - 18 * s, y - 130 * s, x + 18 * s, y - 70 * s, (210, 240, 255), 6 * s, int(6 * s)); ball(d, x, y - 36 * s, 56 * s, 54 * s, (120, 240, 140)); d.ellipse((x - 30 * s, y - 62 * s, x - 8 * s, y - 40 * s), fill=(240, 255, 240))
    elif name == "chest":
        box(d, x - 110 * s, y - 90 * s, x + 110 * s, y + 30 * s, (160, 98, 54), 10 * s); box(d, x - 116 * s, y - 160 * s, x + 116 * s, y - 80 * s, (190, 120, 66), 34 * s); box(d, x - 22 * s, y - 104 * s, x + 22 * s, y - 50 * s, gold, 6 * s)
    elif name == "trophy":
        for q in (-1, 1):
            d.arc((x + q * 50 * s - 34 * s, y - 150 * s, x + q * 50 * s + 34 * s, y - 80 * s), 0, 360, fill=gold, width=int(14 * s))
        poly(d, [(x - 58 * s, y - 160 * s), (x + 58 * s, y - 160 * s), (x + 30 * s, y - 60 * s), (x - 30 * s, y - 60 * s)], gold); box(d, x - 46 * s, y - 40 * s, x + 46 * s, y, (120, 74, 44), 6 * s)
    elif name == "phone":
        box(d, x - 40 * s, y - 130 * s, x + 40 * s, y + 10 * s, (40, 44, 60), 14 * s); d.rounded_rectangle((x - 30 * s, y - 116 * s, x + 30 * s, y - 8 * s), 6 * s, fill=(120, 220, 255))
    elif name == "burger":
        d.pieslice((x - 74 * s, y - 130 * s, x + 74 * s, y - 10 * s), 180, 360, fill=(236, 164, 80), outline=INK, width=int(7 * s)); box(d, x - 80 * s, y - 74 * s, x + 80 * s, y - 50 * s, (90, 200, 90), 10 * s, int(5 * s)); box(d, x - 72 * s, y - 52 * s, x + 72 * s, y - 24 * s, (120, 66, 44), 10 * s, int(5 * s)); box(d, x - 74 * s, y - 26 * s, x + 74 * s, y + 8 * s, (236, 164, 80), 14 * s, int(6 * s))
    elif name == "gem":
        poly(d, [(x - 60 * s, y - 90 * s), (x - 30 * s, y - 130 * s), (x + 30 * s, y - 130 * s), (x + 60 * s, y - 90 * s), (x, y - 10 * s)], (90, 230, 255)); d.line((x - 56 * s, y - 90 * s, x + 56 * s, y - 90 * s), fill=(230, 255, 255), width=int(7 * s))
    elif name == "hammer":
        limb(d, [(x, y + 20 * s), (x, y - 130 * s)], 22 * s, (142, 92, 56), 6 * s); box(d, x - 80 * s, y - 210 * s, x + 80 * s, y - 120 * s, (150, 156, 176), 14 * s)
    elif name == "bomb":
        limb(d, [(x + 20 * s, y - 100 * s), (x + 50 * s, y - 140 * s)], 10 * s, (200, 170, 120), 5 * s); star(d, x + 54 * s, y - 146 * s, 28 * s, (255, 170, 40), 0, t * 5, 7); ball(d, x, y - 46 * s, 62 * s, 62 * s, (46, 46, 62))
    elif name == "hat":
        ball(d, x, y - 14 * s, 118 * s, 26 * s, (52, 46, 74)); box(d, x - 70 * s, y - 190 * s, x + 70 * s, y - 14 * s, (52, 46, 74), 12 * s); box(d, x - 66 * s, y - 66 * s, x + 66 * s, y - 28 * s, (232, 66, 66), 0, 0)
    elif name == "egg":
        ball(d, x, y - 60 * s, 58 * s, 76 * s, (250, 240, 214)); [d.ellipse((x + a * s, y + b * s, x + (a + 26) * s, y + (b + 26) * s), fill=(120, 200, 140)) for a, b in ((-36, -90), (8, -110), (6, -46))]


def sign(d, label, x, y, s):
    limb(d, [(x, y), (x, y - 130 * s)], 26 * s, (142, 92, 56), 7 * s)
    box(d, x - 190 * s, y - 290 * s, x + 190 * s, y - 120 * s, (240, 206, 150), 18 * s)
    text(d, x, y - 205 * s, label.upper(), int(84 * s), INK, max_w=340 * s)


# ---------- effects ----------
EFFECTS = ["none", "sparkles", "rays", "lightning", "smoke", "fire", "confetti", "speed", "coins", "hearts", "explosion", "portal"]


def fx_back(d, name, t, k):
    if name == "rays":
        for i in range(14):
            a = i / 14 * math.tau + t * .5
            d.polygon([(540, 1050), (540 + math.cos(a) * 1500, 1050 + math.sin(a) * 1500), (540 + math.cos(a + .2) * 1500, 1050 + math.sin(a + .2) * 1500)], fill=(255, 226, 110))
    elif name == "portal":
        for i in range(6):
            r = 420 - i * 62 + math.sin(t * 5 + i) * 12
            d.ellipse((540 - r * .8, 1000 - r, 540 + r * .8, 1000 + r), fill=((130, 60, 230), (190, 90, 255))[i % 2], outline=(240, 200, 255), width=6)
    elif name == "explosion":
        r = 200 + ease(k * 4) * 520 + math.sin(t * 20) * 16
        star(d, 540, 1030, r, (255, 120, 40), 10, t * .4, 14, .72); star(d, 540, 1030, r * .72, (255, 220, 80), 0, -t * .5, 12, .7); star(d, 540, 1030, r * .4, (255, 255, 235), 0, t, 10, .7)
    elif name == "speed":
        rnd = random.Random(int(t * 15))
        for _ in range(26):
            y, x, l = rnd.randrange(300, 1700), rnd.randrange(-200, W), rnd.randrange(200, 560)
            d.line((x, y, x + l, y), fill=(255, 255, 255), width=rnd.choice((6, 9, 14)))
    elif name == "lightning" and (t * 2.2) % 1 < .4:
        rnd = random.Random(int(t * 2.2))
        for _ in range(2):
            x, y, pts = rnd.randrange(150, 930), 0, []
            while y < 1250:
                pts.append((x, y)); x += rnd.randrange(-110, 111); y += rnd.randrange(90, 190)
            d.line(pts, fill=(140, 200, 255), width=34, joint="curve"); d.line(pts, fill=(255, 255, 255), width=15, joint="curve")


def fx_front(d, name, t):
    rnd = random.Random(7)
    if name in ("confetti", "coins", "hearts"):
        for i in range(46 if name == "confetti" else 22):
            x0, sp, ph = rnd.randrange(W), rnd.uniform(420, 820), rnd.uniform(0, 2100)
            up = name == "hearts"
            y = (ph + t * sp * (.45 if up else 1)) % 2100 - 90
            y = 1900 - y if up else y
            x = x0 + math.sin(t * 3 + i) * 34
            if name == "confetti":
                c = list(COLORS.values())[i % 7]; w = 12 + 12 * abs(math.sin(t * 7 + i))
                d.polygon([(x, y), (x + w, y + 8), (x + w - 4, y + 34), (x - 4, y + 26)], fill=c)
            elif name == "coins":
                draw_prop(d, "coin", x, y, .72, t + i)
            else:
                for q in (-1, 1):
                    d.ellipse((x + q * 16 - 20, y - 20, x + q * 16 + 20, y + 20), fill=(255, 80, 130))
                d.polygon([(x - 34, y + 8), (x + 34, y + 8), (x, y + 46)], fill=(255, 80, 130))
    elif name in ("sparkles", "rays", "portal"):
        for i in range(20):
            x, y, ph = rnd.randrange(80, 1000), rnd.randrange(420, 1450), rnd.random()
            r = max(0, math.sin((t * 1.1 + ph) * math.tau)) * rnd.randrange(22, 50)
            if r > 4:
                star(d, x, y, r, (255, 255, 220), 0, 0, 4, .24)
    elif name == "smoke":
        for i in range(13):
            ph = (t * .4 + i / 13) % 1
            r, x, c = 60 + ph * 130, (i * 211) % W + math.sin(t + i) * 40, int(170 + ph * 70)
            d.ellipse((x - r, 1480 - ph * 420 - r, x + r, 1480 - ph * 420 + r), fill=(c, c, c + 8))
    elif name == "fire":
        for i in range(12):
            x, h = i * 98, 190 + math.sin(t * 13 + i * 2.1) * 70
            for w, c in ((1.0, (240, 80, 30)), (.66, (255, 160, 40)), (.34, (255, 236, 130))):
                d.polygon([(x - 80 * w, 1560), (x + math.sin(t * 9 + i) * 24, 1560 - h * w * 1.5), (x + 80 * w, 1560)], fill=c)


# ---------- a shot ----------
ORDER = {"left": 0, "center": 1, "right": 2}


def spots(shot, cast):
    """Spread the cast out and leave a clear space for a loose prop or sign."""
    loose = shot.get("sign") or (shot.get("prop", "none") not in ("none", "sign") and not any(c["action"] == "hold" for c in cast))
    if len(cast) == 1:
        if not loose:
            return [540], None
        return ([700], 270) if cast[0]["position"] == "right" else ([380], 810)
    xs = {2: [290, 790] if not loose else [230, 850], 3: [205, 540, 875]}.get(len(cast), [])
    rank = sorted(range(len(cast)), key=lambda i: (ORDER[cast[i]["position"]], i))
    return [xs[rank.index(i)] for i in range(len(cast))], 540


def draw_scene(shot, t, dur, caption=True, seed=0):
    k = t / max(dur, .01)
    im = background(shot["setting"], shot["mood"]).copy()
    d = ImageDraw.Draw(im)
    if shot["setting"] not in ("cave", "bedroom"):
        low = SKY[shot["mood"]][1]
        for i in range(3):
            cloud(d, (i * 470 + t * 26 * (i + 1) + seed * 90) % 1500 - 260, 250 + i * 135, .95, mix(low, (255, 255, 255), .72))
    fx = shot.get("effect", "none")
    fx_back(d, fx, t, k)
    cast = shot.get("cast", [])[:3]
    xs, free = spots(shot, cast)
    low_by = 250 if shot.get("cover") else 0
    if free and shot.get("sign"):
        sign(d, shot["sign"], free, GROUND + 10 + low_by, 1.05)
    elif free and shot.get("prop", "none") not in ("none", "sign"):
        draw_prop(d, shot["prop"], free, GROUND + 20 + low_by + math.sin(t * 3) * 10, 2.0 if len(cast) < 2 else 1.4, t)
    scale = {0: 1, 1: 1.6 if free else 1.75, 2: 1.3, 3: 1.02}[len(cast)] * (.92 if low_by else 1)
    for i, c in enumerate(cast):
        s = scale * {"small": .62, "normal": 1.0, "giant": 1.5}[c.get("size", "normal")]
        x, y, a = xs[i], GROUND + 70 + (i % 2) * 24 + low_by, c["action"]
        if c["kind"] in ("dragon", "monster") and len(cast) > 1:
            s *= .82
        facing = 1 if x < 540 else -1
        if len(cast) == 1:
            facing = 1 if c["position"] != "right" else -1
        if a == "grow":
            s *= .45 + .75 * ease(k * 1.4)
        if a in ("walk", "run"):
            x += facing * (ease(k) - .5) * (180 if a == "walk" else 420)
        if a == "fly":
            y -= 270 + math.sin(t * 2.6) * 46
        if a == "fall":
            y += -620 * (1 - ease(k * 1.5)) + 20
        s = min(s, 1.95)  # keep every head inside the frame
        pop = 1 + .1 * math.exp(-t * 7) * math.cos(t * 26)
        s *= pop
        if a not in ("fly", "fall"):
            d.ellipse((x - 130 * s, GROUND + 50 + low_by - 16 * s, x + 130 * s, GROUND + 86 + low_by + 16 * s), fill=mix(SKY[shot["mood"]][0], (30, 60, 40), .72))
        col = COLORS[c.get("color", "blue")]
        speak = a == "talk"
        if c["kind"] in ("robot", "dragon", "dog", "monster"):
            creature(d, c["kind"], x, y, s, col, a, c["emotion"], t, facing, speak)
            if a == "hold" and shot.get("prop", "none") not in ("none", "sign"):
                draw_prop(d, shot["prop"], x + facing * 220 * s, y - 230 * s, s, t)
        else:
            held = shot["prop"] if a == "hold" and shot.get("prop", "none") not in ("none", "sign") else None
            person(d, c["kind"], x, y, s, col, a, c["emotion"], t, facing, speak, held)
    fx_front(d, fx, t)
    # camera
    cam = shot.get("camera", "push_in")
    z, cx, cy = 1.02 + .1 * ease(k), 540.0, 1000.0
    if cam == "pull_out":
        z = 1.16 - .13 * ease(k)
    elif cam == "pan":
        z, cx = 1.12, 540 + (ease(k) - .5) * 110
    elif cam == "crash_zoom":
        z = 1.0 + .3 * ease(k * 3.4)
    elif cam == "shake":
        q = math.exp(-t * 2.2) * 26
        z, cx, cy = 1.1, 540 + math.sin(t * 61) * q, 1000 + math.cos(t * 53) * q
    w, h = W / z, H / z
    x0, y0 = min(max(cx - w / 2, 0), W - w), min(max(cy - h / 2, 0), H - h)
    out = im.resize((OW, OH), Image.BICUBIC, (x0, y0, x0 + w, y0 + h))
    d = ImageDraw.Draw(out)
    if shot.get("badge"):
        s = shot["badge"].upper()[:26]
        wid = min(620, font(42).getlength(s) + 70)
        drop = -120 * (1 - ease(t * 5))
        d.rounded_rectangle((360 - wid / 2, 96 + drop, 360 + wid / 2, 172 + drop), 24, fill=(40, 24, 78), outline=(255, 206, 60), width=6)
        text(d, 360, 133 + drop, s, 42, (255, 226, 110), 0, max_w=560)
    if caption and shot.get("words"):
        w0 = next((w for w in reversed(shot["words"]) if t >= w[1]), shot["words"][0])
        age = t - w0[1]
        size = int(82 * (1 + .22 * math.exp(-age * 16)))
        hot = w0[0].strip(".,!?\"'\u201c\u201d").lower() in {q.lower().strip(".,!?") for q in shot.get("hot_words", [])}
        text(d, 360, 900, w0[0].lower().strip("\"\u201c\u201d"), size, (255, 214, 50) if hot else (255, 255, 255), 9, max_w=640)
    return out


def cover(shot):
    im = draw_scene({**shot, "badge": "", "camera": "push_in", "cover": True}, .35, 1.0, False)
    d = ImageDraw.Draw(im)
    words, lines = shot["text"].upper().split(), [""]
    for w in words:
        if lines[-1] and font(104).getlength(lines[-1] + " " + w) > 640:
            lines.append(w)
        else:
            lines[-1] = (lines[-1] + " " + w).strip()
    for i, l in enumerate(lines[:3]):
        text(d, 360, 150 + i * 116, l, 112, (255, 220, 40), 13, max_w=670)
    return im


# ---------- voice, timing, sound ----------
def ffmpeg():
    exe = os.environ.get("FFMPEG") or shutil.which("ffmpeg")
    if not exe:
        try:
            import imageio_ffmpeg
            exe = imageio_ffmpeg.get_ffmpeg_exe()
        except ImportError:
            sys.exit("ffmpeg not found. Run: pip install imageio-ffmpeg")
    return exe


def speak(line, path, tmp):
    """Free voices already on the computer. Returns True if a wav was written."""
    src = os.path.join(tmp, "line.txt")
    with open(src, "w", encoding="utf-8") as f:
        f.write(line)
    raw = os.path.join(tmp, "raw.wav")
    if os.path.exists(raw):
        os.remove(raw)
    if sys.platform == "win32":
        ps = ("Add-Type -AssemblyName System.Speech; $s=New-Object System.Speech.Synthesis.SpeechSynthesizer; $s.Rate=2;"
              "$s.SetOutputToWaveFile($env:AO_OUT); $s.Speak([IO.File]::ReadAllText($env:AO_IN)); $s.Dispose()")
        cmds = [["powershell", "-NoProfile", "-Command", ps]]
    elif sys.platform == "darwin":
        cmds = [["say", "-r", "200", "-o", raw, "--data-format=LEI16@22050", "-f", src]]
    else:
        cmds = [["espeak-ng", "-s", "175", "-w", raw, "-f", src], ["flite", "-voice", "rms", "-f", src, "-o", raw],
                [ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i", "flite=textfile=line.txt:voice=rms", raw]]
    for c in cmds:
        try:
            r = subprocess.run(c, cwd=tmp, env={**os.environ, "AO_IN": src, "AO_OUT": raw}, capture_output=True, timeout=60)
        except (OSError, subprocess.TimeoutExpired):
            continue
        if r.returncode == 0 and os.path.exists(raw) and os.path.getsize(raw) > 1000:
            q = subprocess.run([ffmpeg(), "-v", "error", "-y", "-i", raw, "-ac", "1", "-ar", str(RATE), "-af",
                                "silenceremove=start_periods=1:start_threshold=-45dB", "-c:a", "pcm_s16le", path], capture_output=True)
            return q.returncode == 0
    return False


def read_wav(path):
    with wave.open(path) as w:
        return array.array("h", w.readframes(w.getnframes()))


def words_for(line, dur):
    ws = line.split()
    weight = [len(w) + 2 + (3 if w[-1] in ".,!?" else 0) for w in ws]
    total, at, out = sum(weight) or 1, 0, []
    for w, q in zip(ws, weight):
        out.append((w, round(at, 3))); at += q / total * dur
    return out


def add(mix_, start, samples, gain):
    for i, v in enumerate(samples):
        j = start + i
        if j >= len(mix_):
            break
        mix_[j] = max(-32000, min(32000, int(mix_[j] + v * gain)))


def sfx(kind):
    rnd, n = random.Random(3), int(RATE * {"whoosh": .28, "pop": .09, "boom": .6, "ding": .5}[kind])
    out, low = [], 0.0
    for i in range(n):
        q, t = i / n, i / RATE
        if kind == "whoosh":
            low += (rnd.uniform(-1, 1) - low) * (.06 + .25 * math.sin(q * math.pi)); v = low * math.sin(q * math.pi)
        elif kind == "pop":
            v = math.sin(math.tau * (380 + 700 * q) * t) * (1 - q)
        elif kind == "boom":
            low += (rnd.uniform(-1, 1) - low) * .08; v = (math.sin(math.tau * (90 - 50 * q) * t) + low) * (1 - q) ** 2 * .7
        else:
            v = (math.sin(math.tau * 1318 * t) + .5 * math.sin(math.tau * 1976 * t)) * (1 - q) ** 3 * .6
        out.append(v * 32000)
    return out


def timeline(story, tmp, voice):
    shots, clips, spoken = [], [], 0
    for i, s in enumerate(story["shots"]):
        path = os.path.join(tmp, f"v{i}.wav")
        clip = read_wav(path) if voice and speak(s["line"], path, tmp) else None
        length = len(clip) / RATE if clip else max(.9, len(s["line"].split()) / 2.7)
        spoken += clip is not None
        frames = max(24, round((length + (.18 if i < len(story["shots"]) - 1 else .7)) * FPS))
        shots.append({**s, "frames": frames, "words": words_for(s["line"], length)}); clips.append(clip)
    return shots, clips, spoken


def soundtrack(shots, clips, path):
    total = sum(s["frames"] for s in shots) / FPS
    track, at = array.array("i", [0]) * int(total * RATE + 1), 0
    for i, (s, c) in enumerate(zip(shots, clips)):
        if c:
            add(track, at, c, .95)
        hit = {"explosion": "boom", "lightning": "boom", "sparkles": "ding", "coins": "ding", "rays": "ding"}.get(s.get("effect"))
        add(track, at, sfx("whoosh" if i else "pop"), .12)
        if hit:
            add(track, at + RATE // 8, sfx(hit), .16)
        at += int(s["frames"] / FPS * RATE)
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(RATE)
        w.writeframes(array.array("h", track).tobytes())


def frame_job(a):
    shot, f, seed = a
    return draw_scene(shot, f / FPS, shot["frames"] / FPS, True, seed).tobytes()


def video(story, out):
    with tempfile.TemporaryDirectory() as tmp:
        shots, clips, spoken = timeline(story, tmp, story.get("voice", True))
        audio = os.path.join(tmp, "a.wav")
        soundtrack(shots, clips, audio)
        jobs = [(s, f, i) for i, s in enumerate(shots) for f in range(s["frames"])]
        part = out + ".part.mp4"
        enc = subprocess.Popen([ffmpeg(), "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{OW}x{OH}", "-r", str(FPS), "-i", "-",
                                "-i", audio, "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k",
                                "-shortest", "-movflags", "+faststart", part], stdin=subprocess.PIPE)
        with Pool(max(1, min(8, (os.cpu_count() or 2) - 1))) as pool:
            for n, raw in enumerate(pool.imap(frame_job, jobs, 8)):
                enc.stdin.write(raw)
                if n % 30 == 0:
                    print(f"PROGRESS {n / len(jobs):.3f}", flush=True)
        enc.stdin.close()
        if enc.wait():
            sys.exit("ffmpeg could not write the video")
        os.replace(part, out)
        print(json.dumps({"seconds": round(len(jobs) / FPS, 1), "voiced": spoken, "shots": len(shots)}), flush=True)


def sheet(story, out):
    cells = []
    for i, s in enumerate(story["shots"]):
        dur = max(.9, len(s["line"].split()) / 2.7)
        im = draw_scene({**s, "words": words_for(s["line"], dur)}, dur * .55, dur, True, i).resize((300, 533))
        c = Image.new("RGB", (300, 565), (20, 20, 28)); c.paste(im, (0, 32))
        ImageDraw.Draw(c).text((8, 4), f"Shot {i + 1}", font=font(22), fill=(255, 255, 255)); cells.append(c)
    cols = min(5, len(cells)); rows = math.ceil(len(cells) / cols)
    im = Image.new("RGB", (cols * 308, rows * 573), (20, 20, 28))
    for i, c in enumerate(cells):
        im.paste(c, (i % cols * 308 + 4, i // cols * 573 + 4))
    im.save(out, quality=88)


if __name__ == "__main__":
    mode, src, dst = sys.argv[1:4]
    with open(src, encoding="utf-8") as fh:
        data = json.load(fh)
    if mode == "sheet":
        sheet(data, dst)
    elif mode == "still":
        cover(data).save(dst)
    else:
        video(data, dst)
