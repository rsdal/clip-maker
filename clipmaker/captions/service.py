import hashlib
import json
from pathlib import Path

from ..batch import Clip
from ..profile import GameProfile
from .preset import Preset, font_path_for, list_presets
from .track import CaptionTrack
from .transcribe import TranscriptStore
from .words import Word, speech_words, typed_words

PORTRAIT = "9x16"
SIGNATURE_LENGTH = 12


class CaptionService:
    def __init__(self, profile: GameProfile, transcripts: TranscriptStore):
        self._profile = profile
        self.transcripts = transcripts

    def preset_for(self, clip: Clip) -> tuple[str, Preset] | None:
        presets = list_presets()
        for slug in (clip.caption_preset, self._profile.caption_preset):
            if slug in presets:
                return slug, presets[slug]
        return next(iter(presets.items()), None)

    def words_for(self, clip: Clip) -> list[Word]:
        if clip.caption_source == "typed":
            return typed_words(clip.caption_text, clip.end - clip.start)
        return speech_words(self.transcripts.words, clip.caption_edits, clip.start, clip.end)

    def speech_spans(self, clip: Clip) -> list[tuple[float, float]]:
        """Clip-relative start and end of every spoken word, whatever the captions show."""
        return [(word.start, word.end)
                for word in speech_words(self.transcripts.words, {}, clip.start, clip.end)]

    def track_for(self, clip: Clip, aspect: str, size: tuple[int, int]) -> CaptionTrack | None:
        if not clip.captions or (aspect != PORTRAIT and not clip.caption_16x9):
            return None
        chosen = self.preset_for(clip)
        words = self.words_for(clip)
        if chosen is None or not words:
            return None
        preset = chosen[1]
        position = (clip.caption_x if clip.caption_x is not None else preset.x,
                    clip.caption_y if clip.caption_y is not None else preset.y)
        return CaptionTrack(words, preset, font_path_for(preset), size, position)

    def preview_version(self, clip: Clip) -> str:
        """Changes whenever the caption pictures a shot shows in the picker would change."""
        raw = json.dumps([clip.captions, clip.caption_source, clip.caption_preset, clip.caption_text,
                          clip.caption_x, clip.caption_y, clip.caption_edits, clip.start, clip.end,
                          self.signature(clip)], sort_keys=True)
        return hashlib.sha1(raw.encode()).hexdigest()[:SIGNATURE_LENGTH]

    def signature(self, clip: Clip) -> str:
        """Everything outside the clip itself that changes what its captions look like."""
        if not clip.captions:
            return ""
        chosen = self.preset_for(clip)
        preset_part = json.dumps(chosen[1].to_json(), sort_keys=True) if chosen else ""
        font_part = _font_stamp(font_path_for(chosen[1])) if chosen else ""
        speech_part = self.transcripts.digest() if clip.caption_source == "speech" else ""
        raw = "|".join([preset_part, font_part, speech_part])
        return hashlib.sha1(raw.encode()).hexdigest()[:SIGNATURE_LENGTH]


def _font_stamp(path: Path) -> str:
    try:
        return f"{path.name}:{path.stat().st_mtime_ns}"
    except OSError:
        return path.name
