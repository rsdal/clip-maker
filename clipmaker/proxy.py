from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Callable

import av

PROXY_WIDTH = 960
PROXY_FPS = 30
PROXY_CRF = "30"
PROXY_AUDIO_RATE = 48000
PLAYABLE_SUFFIXES = {".mp4", ".m4v"}
PLAYABLE_AUDIO = {"aac", "mp3"}


@dataclass
class ProxyState:
    state: str = "preparing"
    progress: float = 0.0
    error: str = ""


def proxy_path_for(source: Path, folder: Path) -> Path:
    return folder / f"{source.stem}_{source.stat().st_size}_proxy.mp4"


def needs_proxy(source: Path) -> bool:
    if source.suffix.lower() not in PLAYABLE_SUFFIXES:
        return True
    with av.open(str(source)) as container:
        audio_ok = all(s.codec_context.name in PLAYABLE_AUDIO for s in container.streams.audio)
        return not (container.streams.video[0].codec_context.name == "h264" and audio_ok)


def build_proxy(source: Path, destination: Path, on_progress: Callable[[float], None]) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    partial = destination.with_suffix(".partial.mp4")
    _ProxyBuilder(source, partial, on_progress).run()
    partial.replace(destination)


class _ProxyBuilder:
    def __init__(self, source: Path, output: Path, on_progress: Callable[[float], None]):
        self._source = source
        self._output_path = output
        self._on_progress = on_progress
        self._video_frames = 0
        self._audio_samples = 0

    def run(self) -> None:
        with av.open(str(self._source)) as source, av.open(str(self._output_path), "w") as output:
            self._output = output
            video = source.streams.video[0]
            video.thread_type = "AUTO"
            audio = source.streams.audio[0] if source.streams.audio else None
            self._duration = source.duration / av.time_base
            self._open_streams(video, audio)
            for packet in source.demux(*([video] + ([audio] if audio else []))):
                for frame in packet.decode():
                    self._handle(frame, packet.stream.type)
            self._flush()

    def _open_streams(self, video, audio) -> None:
        width = PROXY_WIDTH
        height = int(video.codec_context.height * width / video.codec_context.width) // 2 * 2
        self._size = (width, height)
        self._video_out = self._output.add_stream("libx264", rate=PROXY_FPS)
        self._video_out.width, self._video_out.height = self._size
        self._video_out.pix_fmt = "yuv420p"
        self._video_out.options = {"crf": PROXY_CRF, "preset": "ultrafast"}
        self._audio_out = self._resampler = None
        if audio is not None:
            self._audio_out = self._output.add_stream("aac", rate=PROXY_AUDIO_RATE, layout="stereo")
            self._resampler = av.AudioResampler(
                format="fltp", layout="stereo", rate=PROXY_AUDIO_RATE, frame_size=1024)

    def _handle(self, frame, kind: str) -> None:
        if kind == "video":
            self._handle_video(frame)
        else:
            self._handle_audio(frame)

    def _handle_video(self, frame) -> None:
        if frame.time is None or frame.time < self._video_frames / PROXY_FPS:
            return
        small = frame.reformat(width=self._size[0], height=self._size[1], format="yuv420p")
        small.pts = self._video_frames
        small.time_base = Fraction(1, PROXY_FPS)
        self._video_frames += 1
        self._mux(self._video_out.encode(small))
        self._on_progress(min(1.0, frame.time / max(self._duration, 0.001)))

    def _handle_audio(self, frame) -> None:
        for resampled in self._resampler.resample(frame):
            self._encode_audio(resampled)

    def _encode_audio(self, frame) -> None:
        frame.pts = self._audio_samples
        frame.time_base = Fraction(1, PROXY_AUDIO_RATE)
        self._audio_samples += frame.samples
        self._mux(self._audio_out.encode(frame))

    def _flush(self) -> None:
        if self._resampler is not None:
            for frame in self._resampler.resample(None):
                self._encode_audio(frame)
            self._mux(self._audio_out.encode(None))
        self._mux(self._video_out.encode(None))

    def _mux(self, packets) -> None:
        for packet in packets:
            self._output.mux(packet)
