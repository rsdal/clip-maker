import os
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

import av
import numpy as np

from .audio_mix import OUTPUT_RATE, AudioMixer
from .music_gain import music_gain

MUSIC_INPUT = "music"
PUSH_SAMPLES = 1024
CHANNELS = 2


@dataclass(frozen=True)
class MusicSpec:
    track: Path
    volume: float
    offset: float
    fade_in: float
    fade_out: float
    loop: bool
    speech: tuple[tuple[float, float], ...]


def add_music(source_path: Path, output_path: Path, spec: MusicSpec) -> None:
    """Copies the video of an already rendered clip and mixes music into its audio."""
    partial = output_path.with_name(f"{output_path.stem}.partial{output_path.suffix}")
    try:
        with av.open(str(source_path)) as source, av.open(str(partial), "w") as output:
            music = prepare_music(spec, source.duration / av.time_base)
            _Remuxer(source, output, music).run()
        os.replace(partial, output_path)
    finally:
        partial.unlink(missing_ok=True)


def prepare_music(spec: MusicSpec, seconds: float) -> np.ndarray:
    """The music for a clip of `seconds`: looped or trimmed, with gain, fades and ducking applied."""
    samples = round(seconds * OUTPUT_RATE)
    heard = _read_music(spec.track, spec.offset, samples, spec.loop)
    music = np.zeros((CHANNELS, samples), dtype=np.float32)
    music[:, :heard.shape[1]] = heard
    gain = music_gain(samples, OUTPUT_RATE, spec.volume, spec.fade_in, spec.fade_out,
                      list(spec.speech))
    return music * gain


class _Remuxer:
    def __init__(self, source, output, music: np.ndarray):
        self._source = source
        self._output = output
        self._music = music
        self._music_cursor = 0
        self._original_samples = 0
        self._audio_samples = 0

    def run(self) -> None:
        video = self._source.streams.video[0]
        audio = list(self._source.streams.audio[:1])
        self._video_out = self._output.add_stream_from_template(video)
        self._audio_out = self._output.add_stream("aac", rate=OUTPUT_RATE, layout="stereo")
        self._mixer = AudioMixer(audio, generated=(MUSIC_INPUT,))
        for packet in self._source.demux(video, *audio):
            if packet.stream.type == "video":
                self._copy_video(packet)
            else:
                self._mix_audio(packet)
        self._finish()

    def _copy_video(self, packet) -> None:
        if packet.dts is None:
            return
        packet.stream = self._video_out
        self._output.mux(packet)

    def _mix_audio(self, packet) -> None:
        for frame in packet.decode():
            self._encode(self._mixer.push(packet.stream.index, frame))
            self._original_samples += frame.samples
            self._push_music(self._original_samples)

    def _push_music(self, until: int) -> None:
        end = min(until, self._music.shape[1])
        while self._music_cursor < end:
            stop = min(self._music_cursor + PUSH_SAMPLES, end)
            frame = av.AudioFrame.from_ndarray(
                np.ascontiguousarray(self._music[:, self._music_cursor:stop]),
                format="fltp", layout="stereo")
            frame.sample_rate = OUTPUT_RATE
            frame.pts, frame.time_base = self._music_cursor, Fraction(1, OUTPUT_RATE)
            self._music_cursor = stop
            self._encode(self._mixer.push(MUSIC_INPUT, frame))

    def _finish(self) -> None:
        self._push_music(self._music.shape[1])
        self._encode(self._mixer.flush())
        self._mux(self._audio_out.encode(None))

    def _encode(self, frames: list) -> None:
        for frame in frames:
            frame.pts = self._audio_samples
            frame.time_base = Fraction(1, OUTPUT_RATE)
            self._audio_samples += frame.samples
            self._mux(self._audio_out.encode(frame))

    def _mux(self, packets) -> None:
        for packet in packets:
            self._output.mux(packet)


def _read_music(path: Path, offset: float, samples: int, loop: bool) -> np.ndarray:
    pieces, have, start = [], 0, offset
    while have < samples:
        piece = _decode_from(path, start, samples - have)
        if piece.shape[1] == 0:
            if not loop or start == 0:
                break
            start = 0.0
            continue
        pieces.append(piece)
        have += piece.shape[1]
        if not loop:
            break
        start = 0.0
    return np.concatenate(pieces, axis=1) if pieces else np.zeros((CHANNELS, 0), np.float32)


def _decode_from(path: Path, start: float, samples: int) -> np.ndarray:
    pieces, have, skip = [], 0, None
    with av.open(str(path)) as container:
        stream = container.streams.audio[0]
        if start > 0:
            container.seek(int(start * av.time_base))
        resampler = av.AudioResampler(format="fltp", layout="stereo", rate=OUTPUT_RATE)
        for frame in container.decode(stream):
            if skip is None:
                skip = max(0, round((start - (frame.time or 0.0)) * OUTPUT_RATE))
            for resampled in resampler.resample(frame):
                piece = resampled.to_ndarray()[:, skip:]
                skip = max(0, skip - resampled.samples)
                pieces.append(piece)
                have += piece.shape[1]
            if have >= samples:
                break
    heard = np.concatenate(pieces, axis=1) if pieces else np.zeros((CHANNELS, 0), np.float32)
    return heard[:, :samples].astype(np.float32)
