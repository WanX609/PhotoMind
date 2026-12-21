"""Original 120 BPM cue and synchronized sound design for the 36 second spot."""

import wave
from pathlib import Path

import numpy as np

SR = 48000
N = 36 * SR
TAU = 2 * np.pi
rng = np.random.default_rng(609)
music = np.zeros((N, 2))
fx = np.zeros_like(music)
drums = np.zeros_like(music)


def time(seconds):
    return np.arange(round(SR * seconds)) / SR


def put(track, start, signal, pan=0):
    i = round(start * SR)
    x = signal[: N - i]
    track[i : i + len(x)] += x[:, None] * np.sqrt([1 - pan, 1 + pan])


def air(t, low, high):
    # Band-limited noise, with shoulders soft enough for short mechanical sounds.
    f = np.fft.rfftfreq(len(t), 1 / SR)
    band = np.minimum(1, (f / low) ** 2) / (1 + (f / high) ** 4)
    x = np.fft.irfft(np.fft.rfft(rng.normal(size=len(t))) * band, len(t))
    return x / x.std()


def note(at, midi, gain, length, pan=0, voice="felt", track=music):
    t = time(length)
    p = TAU * 440 * 2 ** ((midi - 69) / 12) * t
    fade = np.minimum(1, (length - t) / min(0.24, length * 0.32))
    if voice == "glass":
        x = np.sin(p + 1.15 * np.exp(-12 * t) * np.sin(2.002 * p)) + 0.17 * np.sin(
            3.996 * p
        ) * np.exp(-6 * t)
        env = (1 - np.exp(-510 * t)) * np.exp(-3.4 * t)
    elif voice == "pad":
        x = (
            0.53 * np.sin(p * 0.997)
            + 0.47 * np.sin(p * 1.003)
            + 0.21 * np.sin(2 * p)
            + 0.07 * np.sin(3 * p)
        )
        env = (1 - np.exp(-4 * t)) * np.exp(-0.52 * t)
    elif voice == "bass":
        x = np.tanh(1.5 * np.sin(p) + 0.35 * np.sin(2 * p) + 0.19 * np.sin(3 * p))
        env = (1 - np.exp(-80 * t)) * np.exp(-1.2 * t)
    else:
        x = (
            np.sin(p)
            + 0.38 * np.sin(2.001 * p) * np.exp(-2 * t)
            + 0.21 * np.sin(3.004 * p) * np.exp(-4 * t)
        )
        x += 0.14 * np.sin(5.02 * p) * np.exp(-12 * t) + 0.04 * air(t, 450, 1600) * np.exp(-42 * t)
        env = (1 - np.exp(-190 * t)) * np.exp(-1.9 * t)
    put(track, at, gain * x * env * fade, pan)


def swish(end, length, level, pitch, direction=1):
    t = time(length)
    r = t / length
    for side in (-1, 1):
        x = air(t, pitch * 0.35, pitch) * 0.65 + 0.26 * air(t, pitch, pitch * 4)
        env = np.sin(np.pi * r) ** 3 * (1 + side * direction * (2 * r - 1))
        put(fx, end - length * 0.59, x * level * env, side)


def kick(at, gain):
    t = time(0.54)
    x = np.sin(TAU * (49 * t + 2.9 * (1 - np.exp(-42 * t))))
    put(drums, at, gain * x * np.exp(-9.8 * t) * (1 - np.exp(-1800 * t)))


# Each bar carries a bass note and an open voicing. The last three resolve to D.
chords = [
    (35, [54, 57, 62, 64]),
    (33, [52, 57, 61, 64]),
    (31, [50, 54, 57, 59]),
    (33, [52, 57, 59, 61]),
    (35, [54, 57, 62, 64]),
    (30, [49, 54, 57, 61]),
    (31, [50, 54, 57, 59]),
    (33, [52, 55, 59, 62]),
    (35, [50, 54, 57, 61]),
    (33, [52, 57, 59, 61]),
    (31, [50, 54, 57, 59]),
    (33, [52, 57, 59, 61]),
    (35, [54, 57, 62, 64]),
    (38, [54, 57, 61, 64]),
    (31, [50, 54, 57, 59]),
    (33, [52, 57, 59, 62]),
    (38, [50, 54, 57, 64]),
    (38, [50, 54, 57, 62]),
]
for i, (root, chord) in enumerate(chords):
    a = i * 2
    for j, n in enumerate(chord):
        note(a + j * 0.019, n, 0.038 if i < 2 else 0.065, 2.85, -0.68 + 0.45 * j, "pad")
    if i in (0, 1, 8, 16, 17):
        continue
    note(a, root, 0.235, 1.72, voice="bass")
    for j, k in enumerate([0, 2, 3, 1, 2, 3, 2, 1]):
        if i < 4 and j % 2 or i == 15 and j >= 4:
            continue
        note(
            a + 0.25 * j,
            chord[k] + 12,
            [0.082, 0.035, 0.062, 0.04][j % 4],
            0.72,
            0.55 * (-1) ** j,
            "glass",
        )
    if i in (2, 3, 6, 7, 9):
        kick(a, 0.31)
        continue
    for offset in [0, 0.75, 1, 1.5] if i >= 10 else [0, 1.25]:
        if a + offset < 31:
            kick(a + offset, 0.41)
    for j in range(8):
        if a + 0.25 * j >= 31:
            break
        t = time(0.18)
        put(
            drums,
            a + 0.25 * j + 0.011,
            air(t, 5500, 9400) * np.exp(-t * (42 if j % 2 else 90)) * (0.031 if j % 2 else 0.014),
            0.38 * (-1) ** j,
        )
        if j in (2, 6):
            for d in [0, 0.009, 0.022]:
                put(
                    drums,
                    a + 0.25 * j + d,
                    air(t, 900, 3900) * 0.039 * np.exp(-28 * t),
                    rng.uniform(-0.5, 0.5),
                )
            put(drums, a + 0.25 * j, 0.112 * np.sin(TAU * 191 * t) * np.exp(-28 * t))

for a, n in [
    (0, 74),
    (1.5, 69),
    (2, 71),
    (3.48, 76),
    (4, 78),
    (4.75, 76),
    (5.5, 74),
    (6.5, 69),
    (7.25, 71),
    (8, 74),
    (8.75, 76),
    (9.5, 78),
    (10, 81),
    (11.25, 76),
    (12, 74),
    (13, 71),
    (13.75, 69),
    (14.5, 64),
    (15, 69),
    (16, 66),
    (17, 62),
    (18, 64),
    (18.75, 69),
    (20, 83),
    (20.75, 81),
    (21.5, 78),
    (22, 76),
    (22.75, 74),
    (23.5, 69),
    (24, 71),
    (25, 74),
    (25.5, 78),
    (26, 81),
    (27.25, 76),
    (28, 74),
    (29, 71),
    (29.75, 74),
    (30.5, 76),
    (31, 69),
    (31.5, 73),
    (32, 74),
    (33.25, 69),
    (33.5, 76),
    (33.75, 78),
]:
    note(a, n, 0.125 if a >= 4 else 0.078, 2.1, rng.uniform(-0.24, 0.24))
    if a >= 4:
        note(a + 0.013, n - 12, 0.08, 1.7, 0.12)
for a in (4, 12, 20, 25.5, 31, 33.25):
    kick(a, 0.38)
    note(a, 38 if a > 31 else 31, 0.12, 1.55, voice="bass", track=fx)
    swish(a, 0.96, 0.029, 1250)
for a in (11.8, 12.27, 12.59, 14.95, 15.45, 17.95, 19.99, 25.49, 31.42, 32.93, 33.12):
    swish(a, 0.67, 0.036, 570, -1)
for a in [
    0.51,
    0.64,
    0.73,
    0.88,
    1.04,
    1.16,
    1.29,
    1.42,
    1.79,
    1.91,
    2.06,
    2.17,
    2.28,
    2.44,
    2.58,
    2.74,
    *np.arange(15.798, 16.75, 0.098),
    3.43,
    17.0,
]:
    t = time(0.085)
    hit = a in (3.43, 17.0)
    p = TAU * t * rng.uniform(320, 520)
    x = 0.52 * air(t, 1500, 4800) * np.exp(-230 * t) + np.sin(p) * np.exp(-110 * t)
    x += 0.23 * np.sin(p * 2.7) * np.exp(-55 * t)
    put(fx, a, x * (0.22 if hit else 0.093), rng.uniform(-0.28, 0.28))
    if hit:
        note(a, 74, 0.13, 0.4, voice="glass", track=fx)
        note(a + 0.087, 81, 0.11, 0.55, voice="glass", track=fx)
for a in (5.13, 6.84, 8.1, 9.4, 10.1, 18.41, 21.47, 22.67, 24.6, 27.54, 29.45):
    swish(a, 0.48, 0.014, 3600)
# Stereo reflections and a diffuse reverb tail, leaving the clicks and bass dry.
for side in range(2):
    t = time(2.6)
    ir = air(t, 170, 3900) * np.exp(-3 * t) * (t > 0.024)
    ir *= 0.19 / np.linalg.norm(ir)
    for delay, amp in [(0.375, 0.17), (0.75, 0.095), (0.054, 0.08)]:
        ir[round(SR * delay)] += amp
    wet = np.fft.irfft(np.fft.rfft(music[:, 1 - side], 2**21) * np.fft.rfft(ir, 2**21))[:N]
    music[:, side] += wet
t = time(36)
music *= (1 - 0.28 * np.exp(-13 * (t % 0.5)) * (t >= 4) * (t < 31))[:, None]
music += drums
end = np.clip((36 - t) / 1.65, 0, 1) ** 2
for name, bus in [("score", music), ("foley", fx)]:
    with wave.open(str(Path(__file__).parent / "assets" / (name + ".wav")), "wb") as w:
        w.setparams((2, 2, SR, 0, "NONE", "NONE"))
        w.writeframes((np.tanh(bus * 1.24) * end[:, None] * 28800).astype("<i2").tobytes())
