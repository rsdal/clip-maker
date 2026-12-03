import json
import os
import re
import threading
import webbrowser
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

from .batch import APPROVED, PENDING, REJECTED, Batch
from .framing import zoom_to_fit_width
from .picker import PickerSession
from .pipeline import approve, render_one, unapprove
from .planner import Moment, clip_for
from .profile import GameProfile

HOST = "127.0.0.1"
PORT = int(os.environ.get("CLIPMAKER_PORT", "8765"))
PAGES_FOLDER = Path(__file__).parent / "review"
PAGE_FILES = {"review": "index.html", "pick": "picker.html"}
EDITABLE_FIELDS = ("start", "end", "pan", "tilt", "zoom", "hook", "selected")
RANGE_PATTERN = re.compile(r"bytes=(\d*)-(\d*)")
MANUAL_KIND = "manual"
STREAM_CHUNK_BYTES = 1024 * 1024
PORTRAIT_SIZE = (1080, 1920)
MIN_ZOOM, MAX_ZOOM = 0.2, 4.0


def serve_review(
    batch: Batch,
    profile: GameProfile,
    open_browser: bool = True,
    start_page: str = "review",
    picker: PickerSession | None = None,
) -> None:
    handler = _handler_for(batch, profile, start_page, picker)
    server = ThreadingHTTPServer((HOST, PORT), handler)
    url = f"http://{HOST}:{PORT}/"
    print(f"review page: {url}  (Ctrl+C to stop)", flush=True)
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


def _handler_for(batch: Batch, profile: GameProfile, start_page: str, picker: PickerSession | None):
    lock = threading.Lock()
    progress = _RenderProgress()

    class ReviewHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            path = urlparse(self.path).path
            if path == "/":
                self._send_page(start_page)
            elif path.strip("/") in PAGE_FILES:
                self._send_page(path.strip("/"))
            elif path == "/api/batch":
                self._send_json(_batch_payload(batch, profile, picker, progress))
            elif path == "/media/source" and picker is not None:
                self._send_media(picker.media_path)
            elif path.startswith("/media/"):
                self._send_media(batch.folder / "clips" / unquote(path[len("/media/"):]))
            else:
                self.send_error(404)

        def do_POST(self):
            parts = urlparse(self.path).path.strip("/").split("/")
            body = self._read_json()
            with lock:
                if not self._dispatch(parts, body):
                    self.send_error(404)
                    return
            self._send_json(_batch_payload(batch, profile, picker, progress))

        def _dispatch(self, parts, body) -> bool:
            if parts == ["api", "shot"]:
                self._add_shot(body["time"])
            elif parts == ["api", "render"]:
                self._render_selected()
            elif len(parts) == 3 and parts[:2] == ["api", "clip"]:
                self._edit(parts[2], body)
            elif len(parts) == 4 and parts[3] == "render":
                self._render_one(parts[2])
            elif len(parts) == 4 and parts[3] == "decision":
                self._decide(parts[2], body["status"])
            elif len(parts) == 4 and parts[3] == "delete":
                self._delete(parts[2])
            else:
                return False
            return True

        def _add_shot(self, time):
            moment = Moment(MANUAL_KIND, float(time), "")
            duration = picker.duration if picker else float(time) + profile.seconds_after_bookmark
            batch.clips.append(clip_for(int(batch.next_clip_id()[1:]), moment, duration, profile))
            batch.save()

        def _edit(self, clip_id, body):
            clip = batch.clip(clip_id)
            for name in EDITABLE_FIELDS:
                if name in body:
                    setattr(clip, name, body[name])
            _clamp_range(clip, picker.duration if picker else None)
            if clip.status == APPROVED:
                unapprove(batch, clip, PENDING)
            batch.save()

        def _delete(self, clip_id):
            batch.clips.remove(batch.clip(clip_id))
            batch.save()

        def _render_one(self, clip_id):
            clip = batch.clip(clip_id)
            clip.rendering = True
            threading.Thread(target=render_one, args=(batch, profile, clip), daemon=True).start()

        def _render_selected(self):
            if progress.running:
                return
            pending = [clip for clip in batch.clips if clip.selected and not clip.is_rendered()]
            progress.running, progress.done, progress.total = True, 0, len(pending)
            threading.Thread(target=_render_pending, args=(batch, profile, pending, progress),
                             daemon=True).start()

        def _decide(self, clip_id, status):
            clip = batch.clip(clip_id)
            if status == APPROVED and clip.is_rendered():
                approve(batch, clip)
            elif status in (PENDING, REJECTED):
                unapprove(batch, clip, status)

        def _read_json(self):
            length = int(self.headers.get("Content-Length", 0))
            return json.loads(self.rfile.read(length)) if length else {}

        def _send_page(self, name):
            self._send_bytes((PAGES_FOLDER / PAGE_FILES[name]).read_bytes(), "text/html; charset=utf-8")

        def _send_json(self, payload):
            self._send_bytes(json.dumps(payload).encode("utf-8"), "application/json")

        def _send_bytes(self, data, content_type):
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _send_media(self, path):
            if not path.is_file():
                self.send_error(404)
                return
            size = path.stat().st_size
            start, end = _requested_range(self.headers.get("Range"), size)
            self.send_response(206 if self.headers.get("Range") else 200)
            self.send_header("Content-Type", "video/mp4")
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


def _render_pending(batch: Batch, profile: GameProfile, pending: list, progress: _RenderProgress) -> None:
    for clip in pending:
        render_one(batch, profile, clip)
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


def _requested_range(header: str | None, size: int) -> tuple[int, int]:
    match = RANGE_PATTERN.match(header or "")
    if not match:
        return 0, size - 1
    start = int(match.group(1) or 0)
    end = int(match.group(2)) if match.group(2) else size - 1
    return start, min(end, size - 1)


def _batch_payload(batch: Batch, profile: GameProfile, picker, progress: _RenderProgress) -> dict:
    clips = []
    for clip in batch.clips:
        item = asdict(clip)
        item["rendered"] = clip.is_rendered()
        item["length"] = clip.end - clip.start
        clips.append(item)
    payload = {
        "game": batch.game,
        "source": str(batch.source),
        "minSeconds": profile.min_clip_seconds,
        "maxSeconds": profile.max_clip_seconds,
        "hookSeconds": profile.hook_seconds,
        "secondsBefore": profile.seconds_before_bookmark,
        "secondsAfter": profile.seconds_after_bookmark,
        "approved": sum(1 for clip in batch.clips if clip.status == APPROVED),
        "render": {"running": progress.running, "done": progress.done, "total": progress.total},
        "clips": clips,
    }
    if picker is not None:
        payload["session"] = {
            "duration": picker.duration, "width": picker.width, "height": picker.height,
            "zoomFit": zoom_to_fit_width((picker.width, picker.height), PORTRAIT_SIZE),
            "proxyState": picker.proxy.state, "proxyProgress": picker.proxy.progress,
            "proxyError": picker.proxy.error,
        }
    return payload
