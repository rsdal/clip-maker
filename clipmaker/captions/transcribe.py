import hashlib
import json
import os
import site
import sys
import threading
from pathlib import Path

import av
import numpy as np

MODEL_NAME = "distil-large-v3"
SPEECH_RATE = 16000
LANGUAGE = "en"
CACHE_VERSION = 1


class TranscriptStore:
    """Transcribes one recording's speech once, in the background, and caches the words."""

    def __init__(self, source: Path, cache_folder: Path, vocabulary: list[str]):
        self._source = source
        self._cache_folder = cache_folder
        self._prompt = ", ".join(vocabulary)
        self._lock = threading.Lock()
        self.state = "idle"
        self.progress = 0.0
        self.error = ""
        self.words: list[dict] = []
        self.track = -1

    def start(self, track: int) -> None:
        with self._lock:
            if self.state == "transcribing" or (self.state == "ready" and self.track == track):
                return
            self.state, self.progress, self.error, self.words, self.track = (
                "transcribing", 0.0, "", [], track)
        threading.Thread(target=self._work, args=(track,), daemon=True).start()

    def digest(self) -> str:
        return f"{self.track}:{len(self.words)}" if self.state == "ready" else "none"

    def _work(self, track: int) -> None:
        try:
            cached = self._read_cache(track)
            words = cached if cached is not None else self._transcribe(track)
            if cached is None:
                self._write_cache(track, words)
            self.words, self.progress, self.state = words, 1.0, "ready"
        except ImportError:
            self.state = "unavailable"
            self.error = ("Speech captions need the faster-whisper package: "
                          f'"{sys.executable}" -m pip install faster-whisper')
        except Exception as error:
            self.state, self.error = "error", str(error)

    def _transcribe(self, track: int) -> list[dict]:
        from faster_whisper import WhisperModel
        _register_cuda_libraries()
        audio = _load_speech_audio(self._source, track)
        model = _load_model(WhisperModel)
        segments, info = model.transcribe(
            audio, language=LANGUAGE, word_timestamps=True, vad_filter=True,
            initial_prompt=self._prompt or None)
        words: list[dict] = []
        for segment in segments:
            words += [{"text": word.word.strip(), "start": float(word.start), "end": float(word.end)}
                      for word in segment.words or [] if _is_spoken(word.word)]
            self.progress = min(1.0, segment.end / max(info.duration, 1.0))
        return words

    def _cache_path(self, track: int) -> Path:
        stat = self._source.stat()
        key = f"{self._source}|{stat.st_size}|{stat.st_mtime_ns}|{track}|{MODEL_NAME}|{CACHE_VERSION}"
        return self._cache_folder / f"{hashlib.sha1(key.encode()).hexdigest()}.json"

    def _read_cache(self, track: int) -> list[dict] | None:
        path = self._cache_path(track)
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None

    def _write_cache(self, track: int, words: list[dict]) -> None:
        self._cache_folder.mkdir(parents=True, exist_ok=True)
        self._cache_path(track).write_text(json.dumps(words), encoding="utf-8")


def _is_spoken(text: str) -> bool:
    return any(character.isalnum() for character in text)


def _load_speech_audio(source: Path, track: int) -> np.ndarray:
    chunks = []
    with av.open(str(source)) as container:
        if track >= len(container.streams.audio):
            raise ValueError("This recording has no audio track to transcribe.")
        resampler = av.AudioResampler(format="flt", layout="mono", rate=SPEECH_RATE)
        for frame in container.decode(container.streams.audio[track]):
            chunks += [piece.to_ndarray().reshape(-1) for piece in resampler.resample(frame)]
    return np.concatenate(chunks).astype(np.float32) if chunks else np.zeros(0, np.float32)


def _load_model(model_class):
    try:
        return model_class(MODEL_NAME, device="cuda", compute_type="float16")
    except Exception:
        return model_class(MODEL_NAME, device="cpu", compute_type="int8")


def _register_cuda_libraries() -> None:
    """Lets ctranslate2 find the cuBLAS/cuDNN DLLs that pip installs under site-packages/nvidia."""
    if not hasattr(os, "add_dll_directory"):
        return
    roots = [Path(folder) for folder in sys.path + [site.getusersitepackages()]]
    for root in roots:
        for folder in (root / "nvidia").glob("*/bin"):
            os.add_dll_directory(str(folder))
            os.environ["PATH"] = f"{folder}{os.pathsep}{os.environ['PATH']}"
