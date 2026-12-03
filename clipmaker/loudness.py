from pathlib import Path

import av
import numpy as np

ANALYSIS_RATE = 8000


def loudness_per_second(source: Path, audio_stream: int) -> np.ndarray | None:
    sums: list[float] = []
    counts: list[int] = []
    with av.open(str(source)) as container:
        if len(container.streams.audio) <= audio_stream:
            return None
        stream = container.streams.audio[audio_stream]
        resampler = av.AudioResampler(format="s16", layout="mono", rate=ANALYSIS_RATE)
        for frame in container.decode(stream):
            for mono in resampler.resample(frame):
                _accumulate(mono, sums, counts)
    return _root_mean_square(sums, counts)


def _accumulate(frame, sums: list[float], counts: list[int]) -> None:
    samples = frame.to_ndarray().astype(np.float64).ravel()
    first_index = int(round(frame.pts * frame.time_base * ANALYSIS_RATE))
    positions = (first_index + np.arange(len(samples))) // ANALYSIS_RATE
    for second in np.unique(positions):
        _grow(sums, counts, int(second))
        chunk = samples[positions == second]
        sums[int(second)] += float(np.sum(chunk * chunk))
        counts[int(second)] += len(chunk)


def _grow(sums: list[float], counts: list[int], index: int) -> None:
    while len(sums) <= index:
        sums.append(0.0)
        counts.append(0)


def _root_mean_square(sums: list[float], counts: list[int]) -> np.ndarray:
    totals = np.array(sums)
    samples = np.maximum(np.array(counts), 1)
    return np.sqrt(totals / samples)
