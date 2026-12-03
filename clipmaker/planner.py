from dataclasses import dataclass

from .batch import Clip
from .bookmarks import Bookmark
from .profile import GameProfile


@dataclass(frozen=True)
class Moment:
    kind: str
    time: float
    label: str


def clips_from_bookmarks(bookmarks: list[Bookmark], duration: float, profile: GameProfile) -> list[Clip]:
    moments = [Moment(bookmark.source, bookmark.time, bookmark.label) for bookmark in bookmarks]
    return [clip_for(index, moment, duration, profile) for index, moment in enumerate(moments, 1)]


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
