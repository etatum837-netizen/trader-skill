"""Add quiet sound effects under the voice track (about a third of the voice level)."""
import sys
import numpy as np
import soundfile as sf
v, sr = sf.read(sys.argv[1])
n = len(v); t = np.arange(n) / sr; fx = np.zeros(n)
def boom(t0, f=48, d=1.2):
    a = np.clip(t - t0, 0, None); m = (t >= t0) & (t < t0 + d)
    fx[m] += (np.sin(2 * np.pi * f * a * (1 - .3 * a)) * np.exp(-3.5 * a))[m]
def whoosh(t0, d=.35):
    r = np.random.default_rng(int(t0 * 100)); m = (t >= t0 - d) & (t < t0 + .05)
    w = r.standard_normal(m.sum()); w = np.convolve(w, np.ones(30) / 30, 'same')
    fx[m] += w * np.sin(np.linspace(0, np.pi, m.sum())) * 3
for c in [2.6, 4.6, 6.6, 8.4, 10.6]: whoosh(c)
boom(2.75); boom(8.6, 40, 1.6)
fx *= (.33 * np.abs(v).max()) / max(1e-9, np.abs(fx).max())
out = v + fx; out /= max(1, np.abs(out).max() / .95)
sf.write(sys.argv[2], out, sr)
