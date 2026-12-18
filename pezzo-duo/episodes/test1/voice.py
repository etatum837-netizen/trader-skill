"""Make the voice track for test1 with the free Kokoro voice, placed at each caption's time."""
import sys
import numpy as np
import soundfile as sf
from kokoro_onnx import Kokoro

M = '/root/.claude/anim-skills/kit/models/'
k = Kokoro(M + 'kokoro-v1.0.onnx', M + 'voices-v1.0.bin')
VOICE = {'pezzo': ('am_michael', 1.0), 'carlton': ('am_puck', 1.08), 'king': ('bm_george', .9)}
LINES = [  # start second, who, text
    (0.3, 'pezzo', 'In this town, you kneel.'),
    (2.8, 'king', 'Pezzo! Kneel!'),
    (4.8, 'carlton', 'Bro. Keep walking.'),
    (6.9, 'pezzo', 'Already am.'),
    (8.7, 'king', 'Guards!'),
    (11.0, 'carlton', "Tell 'em to bring a bigger crown."),
]
DUR, SR = 14.0, 24000
mix = np.zeros(int(DUR * SR), dtype=np.float32)
for t0, who, text in LINES:
    v, speed = VOICE[who]
    a, sr = k.create(text, voice=v, speed=speed, lang='en-us')
    i = int(t0 * sr)
    a = a[: len(mix) - i]
    mix[i:i + len(a)] += a * (1.25 if who == 'king' else 1.0)
    print(f'{t0:5.1f}s {who:8s} {len(a) / sr:.2f}s  {text}')
mix /= max(1.0, float(np.abs(mix).max()) / .95)
sf.write(sys.argv[1], mix, SR)
