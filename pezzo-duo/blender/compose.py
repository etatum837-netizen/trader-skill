"""Put captions on rendered frames and make the final 1080x1920 mp4 with the audio track.

python3 compose.py <frames_dir> <audio.wav> <out.mp4>
Captions: white serif with a dark soft shadow; the stressed word is big on its own line.
"""
import subprocess, sys, tempfile
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageFont

FR, AUDIO, OUT = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
FPS, W, H = 24, 1080, 1920
SERIF = '/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf'
# (start, end, [(text, size), ...]) lines stack downward from y
CAPS = [
    (0.3, 2.6, 330, [('In this town,', 70), ('you KNEEL.', 104)]),
    (2.8, 3.7, 1180, [('PEZZO!', 150)]),
    (3.7, 4.6, 1180, [('KNEEL.', 150)]),
    (4.8, 5.6, 1260, [('Bro.', 96)]),
    (5.6, 6.6, 1260, [('keep', 70), ('WALKING.', 112)]),
    (6.9, 8.4, 1260, [('Already', 70), ('AM.', 130)]),
    (8.7, 10.6, 1180, [('GUARDS!', 160)]),
    (11.0, 14.0, 1220, [("Tell 'em to bring a", 64), ('BIGGER', 128), ('crown.', 72)]),
    (13.1, 14.0, 230, [('PART 1', 60)]),
]
fonts = {}
font = lambda s: fonts.setdefault(s, ImageFont.truetype(SERIF, s))


def draw_caps(im, t):
    over = Image.new('RGBA', im.size, (0, 0, 0, 0)); sh = Image.new('RGBA', im.size, (0, 0, 0, 0))
    do, ds = ImageDraw.Draw(over), ImageDraw.Draw(sh)
    for t0, t1, y, lines in CAPS:
        if not t0 <= t < t1: continue
        a = t - t0; pop = 1.18 - .18 * min(1, a / .12)  # quick pop-in
        yy = y
        for text, size in lines:
            f = font(int(size * pop)); w = do.textlength(text, font=f)
            x = (W - w) / 2
            ds.text((x + 4, yy + 8), text, font=f, fill=(0, 0, 0, 210))
            do.text((x, yy), text, font=f, fill=(255, 255, 255, 255), stroke_width=max(2, size // 22), stroke_fill=(20, 14, 18, 255))
            yy += int(size * 1.08)
    sh = sh.filter(ImageFilter.GaussianBlur(10))
    return Image.alpha_composite(Image.alpha_composite(im, sh), over)


frames = sorted(FR.glob('f*.png'))
tmp = Path(tempfile.mkdtemp())
for i, p in enumerate(frames):
    im = Image.open(p).convert('RGB').resize((W, H), Image.LANCZOS).convert('RGBA')
    draw_caps(im, i / FPS).convert('RGB').save(tmp / f'c{i:04d}.jpg', quality=95)
subprocess.run(['ffmpeg', '-v', 'error', '-y', '-framerate', str(FPS), '-i', str(tmp / 'c%04d.jpg'), '-i', AUDIO,
                '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', '18', '-preset', 'slow', '-c:a', 'aac', '-b:a', '160k',
                '-shortest', '-movflags', '+faststart', OUT], check=True)
print('done', OUT, len(frames), 'frames')
