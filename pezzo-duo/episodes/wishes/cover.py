"""Cover image: Pezzo big, arms up, gold burst, hook text. Writes cover.png (1080x1920)."""
from PIL import ImageDraw
import render as r
im = r.bg('gold'); d = ImageDraw.Draw(im)
for i in range(14):
    import random; g = random.Random(i)
    r.poly(d, r.star(g.uniform(60, 1020), g.uniform(700, 1500), g.uniform(30, 60), 4, .3), r.hexc('fff27a'), 5)
r.pezzo(d, 540, 2150, 1.75, arms=(160, 160), eyes='open', brow='sly', mouth='grin')
r.text(d, (540, 300), 'I WISHED FOR', 120, stroke=14)
r.text(d, (540, 450), 'MORE WISHES', 140, fill=(255, 255, 255), stroke=16)
im.save('cover.png')
