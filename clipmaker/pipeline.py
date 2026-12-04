from pathlib import Path

import av

from .batch import ASPECT_NAMES, PORTRAIT_ASPECT, Batch, Clip, load_batch, new_batch
from .bookmarks import find_sidecar, load_bookmarks
from .captions.service import CaptionService
from .music import resolve_track, track_stamp
from .music_mix import MusicSpec, add_music
from .paths import PROXY_FOLDER
from .picker import PickerSession
from .planner import clips_from_bookmarks
from .profile import GameProfile
from .render import ASPECT_SIZES, RenderJob, render_clip


def open_session(
    source: Path, profile: GameProfile, bookmarks_path: Path | None
) -> tuple[Batch, PickerSession]:
    folder = profile.output_folder / source.stem
    batch = load_batch(folder)
    if batch is not None and batch.source == source:
        print(f"Resumed {len(batch.clips)} saved shots from {folder}.", flush=True)
    else:
        clips = fresh_shots(source, profile, bookmarks_path)
        batch = new_batch(folder, profile.name, source, clips)
        batch.save()
        print(f"{len(clips)} bookmarks loaded as shots.", flush=True)
    return batch, PickerSession(source, PROXY_FOLDER)


def fresh_shots(source: Path, profile: GameProfile, bookmarks_path: Path | None) -> list[Clip]:
    duration = _duration_seconds(source)
    bookmarks = _bookmarks_for(source, duration, profile, bookmarks_path)
    return clips_from_bookmarks(bookmarks, duration, profile)


def current_signature(clip: Clip, captions: CaptionService) -> str:
    return clip.signature(captions.signature(clip), _music_signature(clip, captions))


def is_current(batch: Batch, clip: Clip, captions: CaptionService) -> bool:
    music_ready = not clip.music_track or batch.music_path(clip.id).is_file()
    return music_ready and clip.rendered_with == current_signature(clip, captions)


def render_one(batch: Batch, profile: GameProfile, clip: Clip, captions: CaptionService) -> None:
    clip.rendering, clip.error = True, ""
    batch.save()
    try:
        signature = current_signature(clip, captions)
        spec = _music_spec(clip, captions)
        for aspect in ASPECT_NAMES:
            render_clip(_job_for(batch, profile, clip, aspect, captions))
        _render_music_version(batch, clip, spec)
        clip.rendered_with = signature
    except Exception as error:
        clip.error = str(error)
    clip.rendering = False
    batch.save()


def _music_signature(clip: Clip, captions: CaptionService) -> str:
    if not clip.music_track:
        return ""
    speech = captions.transcripts.digest() if clip.music_duck else ""
    return f"{track_stamp(clip.music_track)}|{speech}"


def _music_spec(clip: Clip, captions: CaptionService) -> MusicSpec | None:
    if not clip.music_track:
        return None
    track = resolve_track(clip.music_track)
    if track is None:
        raise FileNotFoundError(f"Music track not found in the music folder: {clip.music_track}")
    speech = captions.speech_spans(clip) if clip.music_duck else []
    return MusicSpec(track, clip.music_volume, clip.music_offset, clip.music_fade_in,
                     clip.music_fade_out, clip.music_loop, tuple(speech))


def _render_music_version(batch: Batch, clip: Clip, spec: MusicSpec | None) -> None:
    output = batch.music_path(clip.id)
    if spec is None:
        output.unlink(missing_ok=True)
        return
    add_music(batch.clip_path(clip.id, PORTRAIT_ASPECT), output, spec)


def _job_for(batch: Batch, profile: GameProfile, clip: Clip, aspect: str,
             captions: CaptionService) -> RenderJob:
    portrait = aspect == PORTRAIT_ASPECT
    return RenderJob(
        source=batch.source, start=clip.start, end=clip.end, aspect=aspect,
        pan=clip.pan, tilt=clip.tilt if portrait else 0.0, zoom=clip.zoom if portrait else 1.0,
        hook=clip.hook, muted_tracks=tuple(clip.muted_tracks),
        captions=captions.track_for(clip, aspect, ASPECT_SIZES[aspect]),
        profile=profile, output=batch.clip_path(clip.id, aspect))


def _bookmarks_for(source: Path, duration: float, profile: GameProfile, explicit: Path | None):
    path = explicit
    if path is None and profile.bookmarks_folder is not None:
        path = find_sidecar(source, duration, profile.bookmarks_folder)
    return load_bookmarks(path) if path else []


def _duration_seconds(source: Path) -> float:
    with av.open(str(source)) as container:
        return container.duration / av.time_base
