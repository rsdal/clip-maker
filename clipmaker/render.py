from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

import av
import numpy as np

from .audio_mix import OUTPUT_RATE, AudioMixer
from .framing import (BACKGROUND_BLUR_SIGMA, BACKGROUND_DIM, BACKGROUND_DOWNSCALE, Framing,
                      compute_framing)
from .captions.track import CaptionTrack
from .hook_overlay import HookOverlay
from .profile import GameProfile

VIDEO_CRF = "18"
VIDEO_PRESET = "veryfast"
ASPECT_SIZES = {"9x16": (1080, 1920), "16x9": (1920, 1080)}


@dataclass(frozen=True)
class RenderJob:
    source: Path
    start: float
    end: float
    aspect: str
    pan: float
    tilt: float
    zoom: float
    hook: str
    muted_tracks: tuple[int, ...]
    captions: CaptionTrack | None
    profile: GameProfile
    output: Path


def render_clip(job: RenderJob) -> None:
    job.output.parent.mkdir(parents=True, exist_ok=True)
    _ClipRenderer(job).run()


class _ClipRenderer:
    def __init__(self, job: RenderJob):
        self._job = job
        self._size = ASPECT_SIZES[job.aspect]
        self._overlay = HookOverlay(job.hook, self._size, str(job.profile.font_path),
                                    job.profile.hook_seconds)
        self._graph = None
        self._video_frames = 0
        self._audio_samples = 0
        self._mixer = None

    def run(self) -> None:
        with av.open(str(self._job.source)) as source:
            video = source.streams.video[0]
            video.thread_type = "AUTO"
            audio = self._enabled_audio(source)
            with av.open(str(self._job.output), "w") as output:
                self._open_streams(output, video, audio)
                self._copy_range(source, video, audio)
                self._flush()

    def _enabled_audio(self, source) -> list:
        return [stream for number, stream in enumerate(source.streams.audio)
                if number not in self._job.muted_tracks]

    def _open_streams(self, output, video, audio: list) -> None:
        self._output = output
        self._frame_rate = _output_rate(video, self._job.profile.max_fps)
        self._video_out = output.add_stream("libx264", rate=self._frame_rate)
        self._video_out.width, self._video_out.height = self._size
        self._video_out.pix_fmt = "yuv420p"
        self._video_out.options = {"crf": VIDEO_CRF, "preset": VIDEO_PRESET}
        self._audio_out = None
        if audio:
            self._audio_out = output.add_stream("aac", rate=OUTPUT_RATE, layout="stereo")
            self._mixer = AudioMixer(audio)

    def _copy_range(self, source, video, audio: list) -> None:
        source.seek(int(self._job.start * av.time_base), backward=True)
        streams = [video, *audio]
        video_done, audio_done = False, not audio
        audio_finished: set[int] = set()
        for packet in source.demux(*streams):
            for frame in packet.decode():
                if packet.stream.type == "video":
                    video_done = video_done or self._handle_video(frame, packet.stream)
                elif self._handle_audio(frame, packet.stream.index):
                    audio_finished.add(packet.stream.index)
            audio_done = audio_done or len(audio_finished) == len(audio)
            if video_done and audio_done:
                return

    def _handle_video(self, frame, stream) -> bool:
        if frame.time < self._job.start:
            return False
        if frame.time >= self._job.end:
            return True
        if self._graph is None:
            self._graph = self._build_graph(stream)
        self._graph.push(frame)
        self._drain_graph(self._graph)
        return False

    def _build_graph(self, stream):
        codec = stream.codec_context
        framing = compute_framing((codec.width, codec.height), self._size,
                                  self._job.pan, self._job.tilt, self._job.zoom)
        graph = av.filter.Graph()
        source = graph.add_buffer(template=stream)
        picture = self._link_picture(graph, source, framing)
        rgb = graph.add("format", "rgb24")
        sink = graph.add("buffersink")
        picture.link_to(rgb)
        rgb.link_to(sink)
        graph.configure()
        return graph

    def _link_picture(self, graph, source, framing: Framing):
        if not framing.needs_background:
            return _chain(graph, source, self._foreground_filters(framing))
        split = graph.add("split", "2")
        source.link_to(split)
        background = _chain(graph, split, self._background_filters(), output_index=0)
        foreground = _chain(graph, split, self._foreground_filters(framing), output_index=1)
        overlay = graph.add("overlay", f"{framing.paste_x}:{framing.paste_y}")
        background.link_to(overlay, 0, 0)
        foreground.link_to(overlay, 0, 1)
        return overlay

    def _foreground_filters(self, framing: Framing) -> list[tuple[str, str]]:
        return [
            ("scale", f"{framing.scaled_width}:{framing.scaled_height}:flags=lanczos"),
            ("crop", f"{framing.visible_width}:{framing.visible_height}"
                     f":{framing.offset_x}:{framing.offset_y}"),
        ]

    def _background_filters(self) -> list[tuple[str, str]]:
        width, height = self._size
        small_width = width // BACKGROUND_DOWNSCALE
        small_height = height // BACKGROUND_DOWNSCALE
        return [
            ("scale", f"{small_width}:{small_height}:force_original_aspect_ratio=increase"),
            ("crop", f"{small_width}:{small_height}"),
            ("gblur", f"sigma={BACKGROUND_BLUR_SIGMA}"),
            ("colorchannelmixer", f"rr={BACKGROUND_DIM}:gg={BACKGROUND_DIM}:bb={BACKGROUND_DIM}"),
            ("scale", f"{width}:{height}"),
        ]

    def _drain_graph(self, graph) -> None:
        while True:
            try:
                filtered = graph.pull()
            except (av.error.BlockingIOError, av.error.EOFError):
                return
            self._encode_video(filtered)

    def _encode_video(self, filtered) -> None:
        rgb = filtered.to_ndarray()
        seconds = self._video_frames / float(self._frame_rate)
        self._overlay.apply(rgb, seconds)
        if self._job.captions is not None:
            self._job.captions.apply(rgb, seconds)
        frame = av.VideoFrame.from_ndarray(rgb, format="rgb24").reformat(format="yuv420p")
        frame.pts = self._video_frames
        frame.time_base = 1 / self._frame_rate
        self._video_frames += 1
        self._mux(self._video_out.encode(frame))

    def _handle_audio(self, frame, stream_index: int) -> bool:
        if frame.time >= self._job.end:
            return True
        if frame.time + frame.samples / frame.sample_rate <= self._job.start:
            return False
        for mixed in self._mixer.push(stream_index, frame):
            self._encode_audio(mixed)
        return False

    def _encode_audio(self, frame) -> None:
        frame.pts = self._audio_samples
        frame.time_base = Fraction(1, OUTPUT_RATE)
        self._audio_samples += frame.samples
        self._mux(self._audio_out.encode(frame))

    def _flush(self) -> None:
        if self._mixer is not None:
            for frame in self._mixer.flush():
                self._encode_audio(frame)
            self._mux(self._audio_out.encode(None))
        self._mux(self._video_out.encode(None))

    def _mux(self, packets) -> None:
        for packet in packets:
            self._output.mux(packet)


def _chain(graph, start, filters: list[tuple[str, str]], output_index: int = 0):
    current = start
    for index, (name, arguments) in enumerate(filters):
        node = graph.add(name, arguments)
        current.link_to(node, output_index if index == 0 else 0, 0)
        current = node
    return current


def _output_rate(video, max_fps: float) -> Fraction:
    cap = Fraction(max_fps).limit_denominator(1000)
    return min(video.average_rate or Fraction(30), cap)
