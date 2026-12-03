import shutil
from datetime import datetime
from pathlib import Path

import av

from .batch import ASPECT_NAMES, APPROVED, PORTRAIT_ASPECT, Batch, Clip, load_batch, new_batch
from .bookmarks import find_sidecar, load_bookmarks
from .loudness import loudness_per_second
from .paths import PROXY_FOLDER
from .picker import PickerSession
from .planner import plan_clips
from .profile import GameProfile
from .render import RenderJob, render_clip


def plan_batch(
    source: Path,
    profile: GameProfile,
    bookmarks_path: Path | None,
    count: int,
    batch_folder: Path | None,
) -> Batch:
    duration = _duration_seconds(source)
    bookmarks = _bookmarks_for(source, duration, profile, bookmarks_path)
    loudness = None
    if len(bookmarks) < count:
        loudness = loudness_per_second(source, profile.game_audio_stream)
    clips = plan_clips(bookmarks, loudness, duration, profile, count)
    folder = batch_folder or profile.output_folder / _batch_name(source)
    batch = new_batch(folder, profile.name, source, clips)
    _report(batch, bookmarks, count)
    if clips:
        batch.save()
    return batch


def _report(batch: Batch, bookmarks: list, count: int) -> None:
    found = len(batch.clips)
    print(f"{len(bookmarks)} bookmarks found; {found} of {count} requested clips planned.", flush=True)
    if found == 0:
        print("Nothing to cut: no bookmarks, and no loud audio moments to fall back on. "
              "Record with Record Mode and press F10 at good moments.", flush=True)


def start_picking(
    source: Path, profile: GameProfile, bookmarks_path: Path | None
) -> tuple[Batch, PickerSession]:
    duration = _duration_seconds(source)
    bookmarks = _bookmarks_for(source, duration, profile, bookmarks_path)
    clips = plan_clips(bookmarks, None, duration, profile, len(bookmarks))
    batch = new_batch(profile.output_folder / _batch_name(source), profile.name, source, clips)
    batch.save()
    print(f"{len(bookmarks)} bookmarks loaded as shots.", flush=True)
    return batch, PickerSession(source, PROXY_FOLDER)


def render_batch(batch: Batch, profile: GameProfile) -> None:
    pending = [clip for clip in batch.clips if clip.selected and not clip.is_rendered()]
    for number, clip in enumerate(pending, 1):
        print(f"Rendering clip {number} of {len(pending)} ({clip.id}, "
              f"{clip.end - clip.start:.0f} s, both aspects)...", flush=True)
        render_one(batch, profile, clip)
        print(f"  {clip.id}: {'failed: ' + clip.error if clip.error else 'done'}", flush=True)


def render_one(batch: Batch, profile: GameProfile, clip: Clip) -> None:
    clip.rendering, clip.error = True, ""
    batch.save()
    try:
        for aspect in ASPECT_NAMES:
            render_clip(_job_for(batch, profile, clip, aspect))
        clip.rendered_with = clip.signature()
    except Exception as error:
        clip.error = str(error)
    clip.rendering = False
    batch.save()


def approve(batch: Batch, clip: Clip) -> None:
    ready = batch.ready_folder()
    ready.mkdir(parents=True, exist_ok=True)
    for aspect in ASPECT_NAMES:
        shutil.copy2(batch.clip_path(clip.id, aspect), ready / _ready_name(batch, clip, aspect))
    clip.status = APPROVED
    batch.save()


def unapprove(batch: Batch, clip: Clip, status: str) -> None:
    for aspect in ASPECT_NAMES:
        (batch.ready_folder() / _ready_name(batch, clip, aspect)).unlink(missing_ok=True)
    clip.status = status
    batch.save()


def open_batch(folder: Path) -> Batch:
    return load_batch(folder)


def _job_for(batch: Batch, profile: GameProfile, clip: Clip, aspect: str) -> RenderJob:
    portrait = aspect == PORTRAIT_ASPECT
    return RenderJob(
        source=batch.source, start=clip.start, end=clip.end, aspect=aspect,
        pan=clip.pan, tilt=clip.tilt if portrait else 0.0, zoom=clip.zoom if portrait else 1.0,
        hook=clip.hook, profile=profile, output=batch.clip_path(clip.id, aspect))


def _ready_name(batch: Batch, clip: Clip, aspect: str) -> str:
    return f"{batch.folder.name}_{clip.id}_{aspect}.mp4"


def _bookmarks_for(source: Path, duration: float, profile: GameProfile, explicit: Path | None):
    path = explicit
    if path is None and profile.bookmarks_folder is not None:
        path = find_sidecar(source, duration, profile.bookmarks_folder)
    return load_bookmarks(path) if path else []


def _duration_seconds(source: Path) -> float:
    with av.open(str(source)) as container:
        return container.duration / av.time_base


def _batch_name(source: Path) -> str:
    return f"{source.stem}_{datetime.now():%Y%m%d_%H%M%S}"
