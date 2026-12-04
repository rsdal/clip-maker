import math

import numpy as np

CONTROL_RATE = 100
DUCK_GAIN = 0.3
ATTACK_SECONDS = 0.06
RELEASE_SECONDS = 0.5
SPEECH_LEAD_SECONDS = 0.05
SPEECH_GAP_SECONDS = 0.4


def music_gain(samples: int, rate: int, volume: float, fade_in: float, fade_out: float,
               speech: list[tuple[float, float]]) -> np.ndarray:
    """Per-sample music gain: volume, fade in and out, and a dip while someone speaks."""
    seconds = np.arange(samples) / rate
    total = samples / rate
    gain = np.full(samples, volume, dtype=np.float64)
    if fade_in > 0:
        gain *= np.clip(seconds / fade_in, 0.0, 1.0)
    if fade_out > 0:
        gain *= np.clip((total - seconds) / fade_out, 0.0, 1.0)
    if speech:
        gain *= _duck_curve(seconds, total, speech)
    return gain.astype(np.float32)


def _duck_curve(seconds: np.ndarray, total: float, speech: list[tuple[float, float]]) -> np.ndarray:
    steps = int(math.ceil(total * CONTROL_RATE)) + 1
    target = _speech_mask(steps, speech)
    attack = 1 - math.exp(-1 / (CONTROL_RATE * ATTACK_SECONDS))
    release = 1 - math.exp(-1 / (CONTROL_RATE * RELEASE_SECONDS))
    curve, level = np.ones(steps), 1.0
    for step in range(steps):
        goal = DUCK_GAIN if target[step] else 1.0
        level += (goal - level) * (attack if goal < level else release)
        curve[step] = level
    return np.interp(seconds, np.arange(steps) / CONTROL_RATE, curve)


def _speech_mask(steps: int, speech: list[tuple[float, float]]) -> np.ndarray:
    mask = np.zeros(steps, dtype=bool)
    for start, end in _merged(speech):
        first = max(0, int((start - SPEECH_LEAD_SECONDS) * CONTROL_RATE))
        mask[first:max(first, int(math.ceil(end * CONTROL_RATE)))] = True
    return mask


def _merged(speech: list[tuple[float, float]]) -> list[tuple[float, float]]:
    merged: list[tuple[float, float]] = []
    for start, end in sorted(speech):
        if merged and start - merged[-1][1] <= SPEECH_GAP_SECONDS:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged
