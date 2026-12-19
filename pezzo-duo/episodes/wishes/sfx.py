"""Quiet SFX (about a third of the voice level) under voice.wav -> audio.wav."""
import json, numpy as np, soundfile as sf
v, sr = sf.read('voice.wav'); TM = json.load(open('timing.json')); L = TM['lines']
n = len(v) + int(.2 * sr); v = np.pad(v, (0, n - len(v))); t = np.arange(n) / sr; fx = np.zeros(n); rng = np.random.default_rng(1)
def wt(li, w): x = L[li]; return x['start'] + (x['end'] - x['start']) * x['text'].find(w) / len(x['text'])
def seg(t0, d): m = (t >= t0) & (t < t0 + d); return m, t[m] - t0
def whoosh(t0, d=.3):
    m, a = seg(t0 - d, d); w = np.convolve(rng.standard_normal(m.sum()), np.ones(25) / 25, 'same'); fx[m] += w * np.sin(np.pi * a / d) * 2.5
def thud(t0, f=55, d=.6): m, a = seg(t0, d); fx[m] += np.sin(2 * np.pi * f * a * (1 - .4 * a)) * np.exp(-6 * a)
def ding(t0, f=1320, d=.8): m, a = seg(t0, d); fx[m] += (np.sin(2 * np.pi * f * a) + .5 * np.sin(2 * np.pi * f * 1.5 * a)) * np.exp(-5 * a) * .5
def pop(t0): m, a = seg(t0, .12); fx[m] += np.sin(2 * np.pi * (300 + 1800 * a) * a) * np.exp(-30 * a) * .8
def siren(t0, d):
    m, a = seg(t0, d); f = 700 + 250 * np.sin(2 * np.pi * 1.5 * a); fx[m] += np.sin(2 * np.pi * np.cumsum(f) / sr) * .35 * np.minimum(1, a * 4)
def crowd(t0, d):
    m, a = seg(t0, d); w = np.convolve(rng.standard_normal(m.sum()), np.ones(12) / 12, 'same'); fx[m] += w * .9 * np.minimum(1, a * 2) * (.6 + .4 * np.sin(2 * np.pi * 3 * a))
for l in L[1:]: whoosh(l['start'] - .15)
for k in range(3): ding(wt(2, 'and wished') + k * .12, 1320 + k * 220)
siren(L[3]['start'] + .3, 2.6); thud(L[3]['start'] - .15 + 1.0 + .2 * (L[4]['start'] - L[3]['start'] - 1.0), 45, .9)
thud(wt(5, 'legal'), 70, .5); pop(wt(5, 'legal'))
crowd(L[6]['start'] - .1, n / sr - L[6]['start']); pop(wt(6, 'Part two'))
fx *= .33 * np.abs(v).max() / np.abs(fx).max()
out = v + fx; out /= max(1, np.abs(out).max() / .95); sf.write('audio.wav', out, sr)
