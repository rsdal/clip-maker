import json
import os
import re
import threading
import webbrowser
from collections.abc import Callable
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

from .batch import ASPECT_NAMES, Batch, Clip
from .captions.preset import list_fonts, list_presets, save_preset
from .captions.sample import sample_png
from .captions.service import CaptionService
from .framing import zoom_to_fit_width
from .music import MUSIC_FOLDER, credit_text, list_tracks, resolve_track
from .picker import PickerSession
from .pipeline import is_current, render_one
from .planner import Moment, clip_for
from .profile import GameProfile

HOST = "127.0.0.1"
PORT = int(os.environ.get("CLIPMAKER_PORT", "8765"))
PAGE_FILE = Path(__file__).parent / "web" / "picker.html"
EDITABLE_FIELDS = ("start", "end", "pan", "tilt", "zoom", "hook", "selected", "muted_tracks",
                   "captions", "caption_source", "caption_preset", "caption_text", "caption_x",
                   "caption_y", "caption_edits", "caption_16x9", "music_track", "music_volume",
                   "music_offset", "music_fade_in", "music_fade_out", "music_duck", "music_loop")
CAPTION_PATH = re.compile(r"/api/caption/(c\d+)/(timeline|\d+\.png)")
RANGE_PATTERN = re.compile(r"bytes=(\d*)-(\d*)")
MUSIC_PATH = re.compile(r"/media/music/([^/]+)")
MUSIC_CONTENT_TYPES = {".mp3": "audio/mpeg", ".wav": "audio/wav", ".m4a": "audio/mp4",
                       ".ogg": "audio/ogg", ".flac": "audio/flac"}
MAX_MUSIC_SECONDS = 3600.0
MANUAL_KIND = "manual"
STREAM_CHUNK_BYTES = 1024 * 1024
PORTRAIT_SIZE = (1080, 1920)
MIN_ZOOM, MAX_ZOOM = 0.2, 4.0


def serve_picker(
    batch: Batch,
    profile: GameProfile,
    picker: PickerSession,
    captions: CaptionService,
    fresh_shots: Callable[[], list[Clip]],
    open_browser: bool = True,
) -> None:
    captions.transcripts.start(batch.speech_track)
    handler = _handler_for(batch, profile, picker, captions, fresh_shots)
    server = ThreadingHTTPServer((HOST, PORT), handler)
    url = f"http://{HOST}:{PORT}/"
    print(f"picker page: {url}  (Ctrl+C to stop)", flush=True)
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.shutdown()


class _RenderProgress:
    def __init__(self):
        self.running = False
        self.done = 0
        self.total = 0


def _handler_for(batch: Batch, profile: GameProfile, picker: PickerSession,
                 captions: CaptionService, fresh_shots: Callable[[], list[Clip]]):
    lock = threading.Lock()
    progress = _RenderProgress()

    class ReviewHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            path = urlparse(self.path).path
            if path == "/":
                self._send_bytes(PAGE_FILE.read_bytes(), "text/html; charset=utf-8")
            elif path == "/api/batch":
                self._send_json(_batch_payload(batch, profile, picker, progress, captions))
            elif path == "/api/presets":
                self._send_json({"presets": _preset_list(), "fonts": list_fonts()})
            elif path == "/api/music":
                self._send_json(_music_library())
            elif path.startswith("/api/transcript/"):
                self._send_json(_transcript_words(batch, captions, path.rsplit("/", 1)[1]))
            elif CAPTION_PATH.fullmatch(path):
                self._send_caption(*CAPTION_PATH.fullmatch(path).groups())
            elif path == "/media/source":
                self._send_media(picker.media_path)
            elif MUSIC_PATH.fullmatch(path):
                self._send_music(unquote(MUSIC_PATH.fullmatch(path).group(1)))
            elif path.startswith("/media/clip/") and path.endswith(".mp4"):
                self._send_media(batch.folder / Path(unquote(path[len("/media/clip/"):])).name)
            else:
                self.send_error(404)

        def do_POST(self):
            parts = urlparse(self.path).path.strip("/").split("/")
            body = self._read_json()
            if parts == ["api", "preset-preview"]:
                self._send_preset_preview(body)
                return
            with lock:
                if not self._dispatch(parts, body):
                    self.send_error(404)
                    return
            self._send_json(_batch_payload(batch, profile, picker, progress, captions))

        def _dispatch(self, parts, body) -> bool:
            if parts == ["api", "shot"]:
                self._add_shot(body["time"])
            elif parts == ["api", "render"]:
                self._render_selected()
            elif len(parts) == 3 and parts[:2] == ["api", "clip"]:
                self._edit(parts[2], body)
            elif len(parts) == 4 and parts[3] == "render":
                self._render_one(parts[2])
            elif parts == ["api", "fresh"]:
                self._start_fresh()
            elif parts == ["api", "preset"]:
                save_preset(body, body.get("slug"))
            elif parts == ["api", "speech-track"]:
                batch.speech_track = int(body["track"])
                batch.save()
                captions.transcripts.start(batch.speech_track)
            elif parts == ["api", "open-folder"]:
                os.startfile(batch.folder)
            elif parts == ["api", "open-music-folder"]:
                MUSIC_FOLDER.mkdir(exist_ok=True)
                os.startfile(MUSIC_FOLDER)
            elif len(parts) == 4 and parts[3] == "delete":
                self._delete(parts[2])
            else:
                return False
            return True

        def _add_shot(self, time):
            moment = Moment(MANUAL_KIND, float(time), "")
            batch.clips.append(clip_for(int(batch.next_clip_id()[1:]), moment, picker.duration, profile))
            batch.save()

        def _start_fresh(self):
            if progress.running or any(clip.rendering for clip in batch.clips):
                return
            batch.clips[:] = fresh_shots()
            batch.save()

        def _edit(self, clip_id, body):
            clip = batch.clip(clip_id)
            for name in EDITABLE_FIELDS:
                if name in body:
                    setattr(clip, name, body[name])
            _clamp_range(clip, picker.duration)
            _clamp_music(clip)
            batch.save()

        def _delete(self, clip_id):
            batch.clips.remove(batch.clip(clip_id))
            batch.save()

        def _render_one(self, clip_id):
            clip = batch.clip(clip_id)
            clip.rendering = True
            threading.Thread(target=render_one, args=(batch, profile, clip, captions),
                             daemon=True).start()

        def _render_selected(self):
            if progress.running:
                return
            pending = [clip for clip in batch.clips
                       if clip.selected and not is_current(batch, clip, captions)]
            progress.running, progress.done, progress.total = True, 0, len(pending)
            threading.Thread(target=_render_pending,
                             args=(batch, profile, pending, progress, captions), daemon=True).start()

        def _send_music(self, name):
            track = resolve_track(name)
            if track is None:
                self.send_error(404)
                return
            self._send_media(track, MUSIC_CONTENT_TYPES[track.suffix.lower()])

        def _send_caption(self, clip_id, what):
            clip = next((item for item in batch.clips if item.id == clip_id), None)
            track = captions.track_for(clip, "9x16", PORTRAIT_SIZE) if clip else None
            if track is None:
                self._send_json({"version": "", "states": []} if what == "timeline" else None)
                return
            if what == "timeline":
                self._send_json(_timeline(clip, track, captions))
                return
            picture = track.preview_png(int(what.split(".")[0]))
            if picture is None:
                self.send_error(404)
                return
            self._send_png(*picture)

        def _read_json(self):
            length = int(self.headers.get("Content-Length", 0))
            return json.loads(self.rfile.read(length)) if length else {}

        def _send_preset_preview(self, body):
            try:
                data = sample_png(body)
            except (TypeError, ValueError, OSError):
                self.send_error(400)
                return
            self._send_bytes(data, "image/png")

        def _send_png(self, data, box):
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("X-Box", ",".join(str(value) for value in box))
            self.send_header("Access-Control-Expose-Headers", "X-Box")
            self.send_header("Cache-Control", "max-age=3600")
            self.end_headers()
            self.wfile.write(data)

        def _send_json(self, payload):
            self._send_bytes(json.dumps(payload).encode("utf-8"), "application/json")

        def _send_bytes(self, data, content_type):
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _send_media(self, path, content_type="video/mp4"):
            if not path.is_file():
                self.send_error(404)
                return
            size = path.stat().st_size
            start, end = _requested_range(self.headers.get("Range"), size)
            self.send_response(206 if self.headers.get("Range") else 200)
            self.send_header("Content-Type", content_type)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(end - start + 1))
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.end_headers()
            try:
                self._stream_file(path, start, end - start + 1)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                return

        def _stream_file(self, path, start, length):
            with path.open("rb") as file:
                file.seek(start)
                while length > 0:
                    chunk = file.read(min(STREAM_CHUNK_BYTES, length))
                    if not chunk:
                        return
                    self.wfile.write(chunk)
                    length -= len(chunk)

        def log_message(self, format, *args):
            return

    return ReviewHandler


def _render_pending(batch: Batch, profile: GameProfile, pending: list, progress: _RenderProgress,
                    captions: CaptionService) -> None:
    for clip in pending:
        render_one(batch, profile, clip, captions)
        progress.done += 1
    progress.running = False


def _clamp_range(clip, duration: float | None) -> None:
    clip.zoom = max(MIN_ZOOM, min(MAX_ZOOM, float(clip.zoom)))
    clip.pan = max(-1.0, min(1.0, float(clip.pan)))
    clip.tilt = max(-1.0, min(1.0, float(clip.tilt)))
    clip.start = max(0.0, float(clip.start))
    clip.end = max(clip.start + 1.0, float(clip.end))
    if duration is not None:
        clip.end = min(clip.end, duration)
        clip.start = min(clip.start, clip.end - 1.0)


def _clamp_music(clip) -> None:
    clip.music_track = Path(str(clip.music_track)).name if clip.music_track else ""
    clip.music_volume = max(0.0, min(1.0, float(clip.music_volume)))
    clip.music_offset = max(0.0, min(MAX_MUSIC_SECONDS, float(clip.music_offset)))
    clip.music_fade_in = max(0.0, min(MAX_MUSIC_SECONDS, float(clip.music_fade_in)))
    clip.music_fade_out = max(0.0, min(MAX_MUSIC_SECONDS, float(clip.music_fade_out)))
    clip.music_duck, clip.music_loop = bool(clip.music_duck), bool(clip.music_loop)


def _music_library() -> dict:
    return {"folder": str(MUSIC_FOLDER),
            "tracks": [{"name": track.name, "seconds": track.seconds, "credit": track.credit}
                       for track in list_tracks()]}


def _requested_range(header: str | None, size: int) -> tuple[int, int]:
    match = RANGE_PATTERN.match(header or "")
    if not match:
        return 0, size - 1
    start = int(match.group(1) or 0)
    end = int(match.group(2)) if match.group(2) else size - 1
    return start, min(end, size - 1)


def _preset_list() -> list[dict]:
    return [{"slug": slug, **preset.to_json()} for slug, preset in list_presets().items()]


def _timeline(clip: Clip, track, captions: CaptionService) -> dict:
    return {"version": captions.preview_version(clip),
            "size": list(PORTRAIT_SIZE),
            "states": [{"start": state.start, "end": state.end} for state in track.states]}


def _transcript_words(batch: Batch, captions: CaptionService, clip_id: str) -> list[dict]:
    clip = batch.clip(clip_id)
    return [{"index": index, "text": clip.caption_edits.get(str(index), word["text"]),
             "original": word["text"], "start": word["start"], "end": word["end"]}
            for index, word in enumerate(captions.transcripts.words)
            if word["end"] > clip.start and word["start"] < clip.end]


def _batch_payload(batch: Batch, profile: GameProfile, picker, progress: _RenderProgress,
                   captions: CaptionService) -> dict:
    clips = []
    for clip in batch.clips:
        item = asdict(clip)
        item["rendered"] = is_current(batch, clip, captions)
        item["captionVersion"] = captions.preview_version(clip)
        item["captionWords"] = len(captions.words_for(clip)) if clip.captions else 0
        item["length"] = clip.end - clip.start
        item["files"] = [batch.clip_path(clip.id, aspect).name for aspect in ASPECT_NAMES]
        item["musicFile"] = batch.music_path(clip.id).name if clip.music_track else ""
        item["musicCredit"] = credit_text(clip.music_track)
        clips.append(item)
    payload = {
        "game": batch.game,
        "source": str(batch.source),
        "minSeconds": profile.min_clip_seconds,
        "maxSeconds": profile.max_clip_seconds,
        "hookSeconds": profile.hook_seconds,
        "secondsBefore": profile.seconds_before_bookmark,
        "secondsAfter": profile.seconds_after_bookmark,
        "folder": str(batch.folder),
        "speechTrack": batch.speech_track,
        "transcript": {"state": captions.transcripts.state, "progress": captions.transcripts.progress,
                       "error": captions.transcripts.error, "words": len(captions.transcripts.words)},
        "defaultPreset": profile.caption_preset,
        "render": {"running": progress.running, "done": progress.done, "total": progress.total},
        "clips": clips,
    }
    payload["session"] = {
        "duration": picker.duration, "width": picker.width, "height": picker.height,
        "audioTracks": picker.audio_tracks,
        "zoomFit": zoom_to_fit_width((picker.width, picker.height), PORTRAIT_SIZE),
        "proxyState": picker.proxy.state, "proxyProgress": picker.proxy.progress,
        "proxyError": picker.proxy.error,
    }
    return payload
