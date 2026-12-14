"""Generate an original, understated soundtrack for the Halfspace demo."""

from pathlib import Path
import wave

import numpy as np


SAMPLE_RATE = 44100
DURATION = 53.0
COUNT = int(SAMPLE_RATE * DURATION)
audio = np.zeros(COUNT, dtype=np.float32)
rng = np.random.default_rng(12)
chords = [
    (220.00, 261.63, 329.63),  # A minor
    (174.61, 220.00, 261.63),  # F
    (196.00, 261.63, 329.63),  # C
    (196.00, 246.94, 293.66),  # G
]


def add(start: float, sound: np.ndarray) -> None:
    index = int(start * SAMPLE_RATE)
    if index >= COUNT:
        return
    end = min(COUNT, index + len(sound))
    audio[index:end] += sound[: end - index].astype(np.float32)


for block in range(7):
    chord = chords[block % len(chords)]
    length = min(8.2, DURATION - block * 8)
    if length <= 0:
        break
    t = np.arange(int(length * SAMPLE_RATE), dtype=np.float32) / SAMPLE_RATE
    envelope = np.minimum(1.0, t / 1.4) * np.minimum(1.0, (length - t) / 1.6)
    pad = sum(
        np.sin(2 * np.pi * frequency * t) + 0.18 * np.sin(2 * np.pi * frequency * 1.003 * t)
        for frequency in chord
    )
    add(block * 8, 0.018 * pad * envelope)

beat = 60 / 104
for number in range(int(DURATION / beat) + 1):
    start = number * beat
    chord = chords[int(start // 8) % len(chords)]
    t = np.arange(int(0.48 * SAMPLE_RATE), dtype=np.float32) / SAMPLE_RATE
    note = chord[number % 3] * (2 if number % 4 == 2 else 1)
    pluck = (np.sin(2 * np.pi * note * t) + 0.12 * np.sin(4 * np.pi * note * t)) * np.exp(-9 * t)
    add(start, 0.045 * pluck)
    if number % 4 in (0, 2):
        kt = np.arange(int(0.26 * SAMPLE_RATE), dtype=np.float32) / SAMPLE_RATE
        kick = np.sin(2 * np.pi * (52 * kt - 20 * kt * kt)) * np.exp(-20 * kt)
        add(start, 0.09 * kick)
    if number % 4 in (1, 3):
        st = np.arange(int(0.13 * SAMPLE_RATE), dtype=np.float32) / SAMPLE_RATE
        noise = rng.standard_normal(len(st)).astype(np.float32)
        snare = (noise - np.convolve(noise, np.ones(23) / 23, mode="same")) * np.exp(-40 * st)
        add(start, 0.017 * snare)

fade = np.minimum(1.0, np.arange(COUNT) / (SAMPLE_RATE * 1.8))
fade *= np.minimum(1.0, np.arange(COUNT)[::-1] / (SAMPLE_RATE * 2.2))
audio *= fade
peak = max(float(np.max(np.abs(audio))), 1e-6)
audio = np.clip(audio / peak * 0.36, -1, 1)
target = Path(__file__).resolve().parent / "soundtrack.wav"
with wave.open(str(target), "wb") as output:
    output.setnchannels(1)
    output.setsampwidth(2)
    output.setframerate(SAMPLE_RATE)
    output.writeframes((audio * 32767).astype("<i2").tobytes())
print(target)
