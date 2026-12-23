"""Sound effects synthesized from scratch (so they're royalty-free) and the final audio mix."""
from __future__ import annotations

import random
from pathlib import Path

import numpy as np
from scipy import signal

SR = 44100
_rng = np.random.default_rng(7)


def _env(n, attack, release_curve=4.0):
    a = max(1, int(attack * SR))
    e = np.ones(n, np.float32)
    e[:a] = np.linspace(0, 1, a)
    e[a:] = np.exp(-release_curve * np.linspace(0, 1, n - a))
    return e


def whoosh(dur=0.42, up=True):
    n = int(dur * SR)
    noise = _rng.standard_normal(n).astype(np.float32)
    out = np.zeros(n, np.float32)
    steps = 24
    seg = n // steps
    for i in range(steps):                       # sweeping band-pass
        f = 300 + 3200 * ((i / steps) if up else 1 - i / steps)
        b, a = signal.butter(2, [max(40, f * 0.6), min(SR / 2 - 100, f * 1.6)], btype="band", fs=SR)
        lo, hi = max(0, i * seg - seg), min(n, (i + 2) * seg)
        chunk = signal.lfilter(b, a, noise[lo:hi])
        w = np.hanning(len(chunk)).astype(np.float32)
        out[lo:hi] += chunk * w
    t = np.linspace(0, 1, n)
    shape = np.sin(np.pi * t) ** 1.5
    return (out * shape / (np.abs(out).max() + 1e-6) * 0.55).astype(np.float32)


def impact(dur=0.9):
    n = int(dur * SR)
    t = np.arange(n) / SR
    freq = 40 + 110 * np.exp(-t * 9)
    boom = np.sin(2 * np.pi * np.cumsum(freq) / SR) * np.exp(-t * 4.5)
    hit = _rng.standard_normal(n) * np.exp(-t * 40) * 0.5
    b, a = signal.butter(2, 2500, fs=SR)
    hit = signal.lfilter(b, a, hit)
    x = np.tanh((boom + hit) * 1.8)
    return (x / np.abs(x).max() * 0.8).astype(np.float32)


def pop(dur=0.09, f0=950, f1=520):
    n = int(dur * SR)
    t = np.arange(n) / SR
    f = np.linspace(f0, f1, n)
    x = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 45)
    return (x * 0.45).astype(np.float32)


def click():
    n = int(0.012 * SR)
    x = _rng.standard_normal(n) * np.exp(-np.arange(n) / SR * 600)
    b, a = signal.butter(2, 1800, btype="high", fs=SR)
    return (signal.lfilter(b, a, x) * 0.22 * random.uniform(0.6, 1.0)).astype(np.float32)


def ding(dur=0.6):
    n = int(dur * SR)
    t = np.arange(n) / SR
    x = (np.sin(2 * np.pi * 1320 * t) + 0.5 * np.sin(2 * np.pi * 1980 * t)) * np.exp(-t * 7)
    return (x * 0.22 * _env(n, 0.004, 0.5)).astype(np.float32)


def glitch(dur=0.28):
    n = int(dur * SR)
    out = np.zeros(n, np.float32)
    pos = 0
    while pos < n:
        ln = random.randint(int(0.01 * SR), int(0.04 * SR))
        f = random.choice([180, 360, 720, 1440, 95])
        t = np.arange(min(ln, n - pos)) / SR
        out[pos:pos + len(t)] = np.sign(np.sin(2 * np.pi * f * t)) * random.uniform(0.05, 0.22)
        pos += ln
    return out


def riser(dur=0.9):
    n = int(dur * SR)
    t = np.arange(n) / SR
    f = 200 * (8 ** (t / dur))
    x = np.sin(2 * np.pi * np.cumsum(f) / SR) * (t / dur) ** 2 * 0.18
    x += _rng.standard_normal(n) * (t / dur) ** 3 * 0.06
    return x.astype(np.float32)


def alarm(dur=1.6):
    n = int(dur * SR)
    t = np.arange(n) / SR
    f = np.where((t * 2.5) % 1 < .5, 880, 660)
    x = np.sign(np.sin(2 * np.pi * np.cumsum(f) / SR)) * 0.10
    b, a = signal.butter(2, 2400, fs=SR)
    return (signal.lfilter(b, a, x) * np.minimum(1, (dur - t) * 4)).astype(np.float32)


def powerdown(dur=1.4):
    n = int(dur * SR)
    t = np.arange(n) / SR
    f = 420 * np.exp(-t * 2.2) + 30
    x = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 1.5) * 0.5
    x += _rng.standard_normal(n) * np.exp(-t * 3) * 0.05
    return x.astype(np.float32)


SOUNDS = {"whoosh": lambda: whoosh(), "whoosh_soft": lambda: whoosh(0.32) * 0.55, "impact": impact,
          "pop": pop, "pop_hi": lambda: pop(0.07, 1400, 900), "click": click, "ding": ding,
          "glitch": glitch, "riser": riser,
          "alarm": alarm, "powerdown": powerdown}


def mix(voice: np.ndarray, voice_offset: float, total: float, events: list[tuple[float, str, float]],
        music: np.ndarray | None, music_gain: float, out_wav: Path) -> None:
    n = int(total * SR) + SR
    mixbuf = np.zeros(n, np.float32)
    v0 = int(voice_offset * SR)
    vseg = voice[: n - v0]
    mixbuf[v0:v0 + len(vseg)] += vseg

    if music is not None and len(music):
        reps = int(np.ceil(n / len(music)))
        m = np.tile(music, reps)[:n] * music_gain
        # duck the music under the voice
        env = np.zeros(n, np.float32)
        env[v0:v0 + len(vseg)] = np.abs(vseg)
        win = int(0.25 * SR)
        env = np.convolve(env, np.ones(win) / win, mode="same")
        env = env / (env.max() + 1e-6)
        m *= (1 - 0.65 * np.clip(env * 3, 0, 1))
        fade = int(1.5 * SR)
        m[:int(0.8 * SR)] *= np.linspace(0, 1, int(0.8 * SR))
        end = int(total * SR)
        m[end - fade:end] *= np.linspace(1, 0, fade)
        m[end:] = 0
        mixbuf += m

    for t, name, gain in events:
        s = SOUNDS[name]() * gain
        i = int(max(0, t) * SR)
        j = min(n, i + len(s))
        mixbuf[i:j] += s[: j - i]

    mixbuf = np.tanh(mixbuf * 1.1) * 0.92          # gentle limiter
    pcm = (mixbuf[: int(total * SR)] * 32767).astype(np.int16)
    import wave
    with wave.open(str(out_wav), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
