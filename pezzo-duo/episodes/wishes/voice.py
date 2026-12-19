"""Free Kokoro narration for 'In this town... one wish'. Lines play back to back; writes voice.wav and timing.json."""
import json, numpy as np, soundfile as sf
from kokoro_onnx import Kokoro
M = '/root/.claude/anim-skills/kit/models/'
k = Kokoro(M + 'kokoro-v1.0.onnx', M + 'voices-v1.0.bin')
V = {'pezzo': ('am_michael', 1.05), 'cop': ('bm_george', .95)}
LINES = [  # shot, who, text, pause after
    (0, 'pezzo', 'In this town, when you turn ten, you get one wish.', .35),
    (1, 'pezzo', 'Everybody wishes for money. Toys. A dog that talks.', .35),
    (2, 'pezzo', 'Today was my birthday. I closed my eyes... and wished for more wishes.', .45),
    (3, 'pezzo', 'The sky turned red. And the Wish Police landed on my lawn.', .3),
    (4, 'cop', 'Kid. That is illegal.', .45),
    (5, 'pezzo', 'So I used wish number two... to make it legal.', .45),
    (6, 'pezzo', 'Now every kid in town is outside my house. Part two?', .6),
]
SR = 24000; out = []; t = .25; tim = []
out.append(np.zeros(int(t * SR), np.float32))
for shot, who, text, gap in LINES:
    v, s = V[who]
    a, _ = k.create(text, voice=v, speed=s, lang='en-us')
    tim.append({'shot': shot, 'who': who, 'text': text, 'start': t, 'end': t + len(a) / SR})
    out += [a.astype(np.float32), np.zeros(int(gap * SR), np.float32)]
    t += len(a) / SR + gap
mix = np.concatenate(out); mix /= np.abs(mix).max() / .95
sf.write('voice.wav', mix, SR)
json.dump({'dur': len(mix) / SR, 'lines': tim}, open('timing.json', 'w'), indent=1)
for x in tim: print(f"{x['start']:5.2f}-{x['end']:5.2f} {x['text']}")
print('total', len(mix) / SR)
