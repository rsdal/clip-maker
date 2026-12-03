from dataclasses import dataclass

import numpy as np

from .batch import Clip
from .bookmarks import Bookmark
from .profile import GameProfile

SPIKE_STANDARD_DEVIATIONS = 2.0
SPIKE_MIN_GAP_SECONDS = 60.0
MIN_AUDIBLE_RMS = 100.0


@dataclass(frozen=True)
class Moment:
    kind: str
    time: float
    label: str


def plan_clips(
    bookmarks: list[Bookmark],
    loudness: np.ndarray | None,
    duration: float,
    profile: GameProfile,
    count: int,
) -> list[Clip]:
    moments = [Moment(b.source, b.time, b.label) for b in bookmarks]
    if loudness is not None:
        moments += _loudness_moments(loudness, bookmarks, profile)
    chosen = moments[:count]
    return [clip_for(index, moment, duration, profile) for index, moment in enumerate(chosen, 1)]


def _loudness_moments(
    loudness: np.ndarray, bookmarks: list[Bookmark], profile: GameProfile
) -> list[Moment]:
    threshold = float(np.mean(loudness) + SPIKE_STANDARD_DEVIATIONS * np.std(loudness))
    threshold = max(threshold, MIN_AUDIBLE_RMS)
    taken = [bookmark.time for bookmark in bookmarks]
    moments: list[Moment] = []
    for second in np.argsort(loudness)[::-1]:
        if loudness[second] <= threshold:
            break
        if _is_far_from(float(second), taken):
            moments.append(Moment("loudness", float(second), ""))
            taken.append(float(second))
    return moments


def _is_far_from(time: float, taken: list[float]) -> bool:
    return all(abs(time - other) >= SPIKE_MIN_GAP_SECONDS for other in taken)


def clip_for(index: int, moment: Moment, duration: float, profile: GameProfile) -> Clip:
    start = max(0.0, moment.time - profile.seconds_before_bookmark)
    end = min(duration, moment.time + profile.seconds_after_bookmark)
    start, end = _fit_length(start, end, duration, profile)
    return Clip(
        id=f"c{index:03d}",
        kind=moment.kind,
        time=moment.time,
        label=moment.label,
        start=start,
        end=end,
        pan=profile.default_pan,
        hook=moment.label,
    )


def _fit_length(start: float, end: float, duration: float, profile: GameProfile) -> tuple[float, float]:
    length = end - start
    if length < profile.min_clip_seconds:
        end = min(duration, start + profile.min_clip_seconds)
        start = max(0.0, end - profile.min_clip_seconds)
    if end - start > profile.max_clip_seconds:
        start = end - profile.max_clip_seconds
    return start, end
