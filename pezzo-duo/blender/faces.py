"""Draw face decals (transparent PNGs) for Pezzo, Carlton and the King.

python3 faces.py <out_dir>
Each face is 512x512: eyes, brows and a mouth, drawn flat like a game avatar face.
"""
import sys
from pathlib import Path
from PIL import Image, ImageDraw

OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
S = 4  # supersample
INK = (34, 24, 26, 255)


def eye(d, cx, cy, look=(0, 0), wide=False, lid=0.0, glow=None):
    rx, ry = 46, 60 if wide else 54
    d.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=(255, 255, 255, 255), outline=INK, width=7)
    ix, iy = cx + look[0], cy + 6 + look[1]
    col = glow or (52, 38, 30, 255)
    d.ellipse([ix - 28, iy - 34, ix + 28, iy + 34], fill=col)
    d.ellipse([ix - 15, iy - 18, ix + 15, iy + 18], fill=INK if not glow else (255, 255, 255, 255))
    d.ellipse([ix - 22, iy - 28, ix - 6, iy - 10], fill=(255, 255, 255, 255))
    if lid > 0:  # top lid for a calm / half-closed look
        d.rectangle([cx - rx - 4, cy - ry - 4, cx + rx + 4, cy - ry + lid * 2 * ry], fill=(0, 0, 0, 0))
        d.line([cx - rx, cy - ry + lid * 2 * ry, cx + rx, cy - ry + lid * 2 * ry], fill=INK, width=9)


def brow(d, cx, cy, tilt, side, slits=0, thick=16):
    # tilt > 0: angry (inner end lower)
    x0, x1 = cx - 52, cx + 52
    y_in, y_out = cy + tilt * .6, cy - tilt * .6
    a, b = ((x1, y_in), (x0, y_out)) if side < 0 else ((x0, y_in), (x1, y_out))
    d.line([a, b], fill=INK, width=thick)
    for k in range(slits):
        t = .55 + k * .16 if side < 0 else .3
        px, py = b[0] + (a[0] - b[0]) * t, b[1] + (a[1] - b[1]) * t
        d.line([(px - 4, py - 14), (px + 4, py + 14)], fill=(0, 0, 0, 0), width=11)


def mouth(d, kind, cx=256, cy=372):
    if kind == 'flat':
        d.line([(cx - 40, cy), (cx + 40, cy)], fill=INK, width=10)
    elif kind == 'smirk':
        d.arc([cx - 60, cy - 50, cx + 60, cy + 22], 20, 110, fill=INK, width=10)
        d.line([(cx - 30, cy + 8), (cx + 8, cy + 18)], fill=INK, width=10)
    elif kind == 'smile':
        d.arc([cx - 62, cy - 60, cx + 62, cy + 26], 25, 155, fill=INK, width=10)
    elif kind == 'grin':
        d.chord([cx - 76, cy - 46, cx + 76, cy + 50], 0, 180, fill=INK)
        d.chord([cx - 62, cy - 30, cx + 62, cy + 16], 0, 180, fill=(255, 255, 255, 255))
    elif kind == 'talk':
        d.ellipse([cx - 34, cy - 22, cx + 34, cy + 30], fill=INK)
        d.ellipse([cx - 22, cy + 8, cx + 22, cy + 28], fill=(190, 70, 80, 255))
    elif kind == 'talk2':
        d.ellipse([cx - 28, cy - 8, cx + 28, cy + 16], fill=INK)
    elif kind == 'yell':
        d.rounded_rectangle([cx - 66, cy - 40, cx + 66, cy + 58], 30, fill=INK)
        d.rectangle([cx - 52, cy - 34, cx + 52, cy - 18], fill=(255, 255, 255, 255))
        d.ellipse([cx - 34, cy + 14, cx + 34, cy + 52], fill=(190, 70, 80, 255))
    elif kind == 'o':
        d.ellipse([cx - 26, cy - 30, cx + 26, cy + 36], fill=INK)


def face(name, eyes='calm', brows=0, mouth_kind='flat', look=(0, 0), slits=(0, 0), glow=None):
    im = Image.new('RGBA', (512 * S // S, 512), (0, 0, 0, 0))
    big = Image.new('RGBA', (512 * S, 512 * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    # draw on a scaled canvas
    class Sc:  # scale coordinates for the supersampled canvas
        def __init__(s, d): s.d = d
        def _p(s, xy): return [v * S for v in (xy if not isinstance(xy[0], tuple) else [c for p in xy for c in p])]
        def ellipse(s, xy, **k): s.d.ellipse(s._p(xy), **s._k(k))
        def rectangle(s, xy, **k): s.d.rectangle(s._p(xy), **s._k(k))
        def rounded_rectangle(s, xy, r, **k): s.d.rounded_rectangle(s._p(xy), r * S, **s._k(k))
        def chord(s, xy, a, b, **k): s.d.chord(s._p(xy), a, b, **s._k(k))
        def arc(s, xy, a, b, **k): s.d.arc(s._p(xy), a, b, **s._k(k))
        def line(s, xy, **k): s.d.line(s._p(xy), **s._k(k))
        def _k(s, k):
            if 'width' in k: k = dict(k, width=k['width'] * S)
            return k
    d = Sc(d)
    lid = {'calm': .28, 'open': 0, 'wide': 0, 'narrow': .38}[eyes]
    for side, cx in ((-1, 176), (1, 336)):
        eye(d, cx, 236, look, wide=eyes == 'wide', lid=lid, glow=glow)
        brow(d, cx, 150 if eyes != 'wide' else 132, brows, side, slits=slits[0] if side < 0 else slits[1])
    mouth(d, mouth_kind)
    big.resize((512, 512), Image.LANCZOS).save(OUT / f'{name}.png')


# Pezzo: calm, half-lidded, brow slits (two on the left brow, one on the right)
for m in ('flat', 'smirk', 'talk', 'talk2'):
    face(f'pezzo_{m}', eyes='calm', brows=6, mouth_kind=m, slits=(2, 1))
# Carlton: expressive, big grin
for m, e, b in (('grin', 'open', -6), ('smirk', 'open', -10), ('talk', 'open', -8), ('talk2', 'open', -8), ('smile', 'open', -4)):
    face(f'carlton_{m}', eyes=e, brows=b, mouth_kind=m, look=(-8, 0))
# King: angry yelling, then shocked
for m, e, b in (('flat', 'narrow', 18), ('yell', 'narrow', 30), ('talk', 'narrow', 26), ('o', 'wide', -20)):
    face(f'king_{m}', eyes=e, brows=b, mouth_kind=m)
print('faces:', sorted(p.name for p in OUT.glob('*.png')))
