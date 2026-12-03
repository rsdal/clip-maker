import re
from dataclasses import dataclass

PROFANITY = {"fuck", "fucking", "fucked", "shit", "shitty", "bitch", "asshole", "bastard",
             "dick", "pussy", "cunt", "damn", "bullshit", "motherfucker"}
TRAILING_PUNCTUATION = re.compile(r"[^\w]+$")
MIN_WORD_SECONDS = 0.12
TRANSCRIPT_SLACK_SECONDS = 0.05


@dataclass(frozen=True)
class Word:
    text: str
    start: float
    end: float


def typed_words(text: str, duration: float) -> list[Word]:
    """Spreads typed text across the clip, giving longer words a little more time."""
    tokens = text.split()
    if not tokens:
        return []
    weights = [len(token) + 2 for token in tokens]
    unit = duration / sum(weights)
    words, cursor = [], 0.0
    for token, weight in zip(tokens, weights):
        words.append(Word(token, cursor, cursor + weight * unit))
        cursor += weight * unit
    return words


def speech_words(transcript: list[dict], edits: dict[str, str], clip_start: float,
                 clip_end: float) -> list[Word]:
    """Clip-relative words from a recording transcript, with the user's text fixes applied."""
    words = []
    for index, item in enumerate(transcript):
        if item["end"] <= clip_start - TRANSCRIPT_SLACK_SECONDS or item["start"] >= clip_end:
            continue
        text = edits.get(str(index), item["text"]).strip()
        if not text:
            continue
        start = max(0.0, item["start"] - clip_start)
        end = max(start + MIN_WORD_SECONDS, min(item["end"], clip_end) - clip_start)
        words.append(Word(text, start, end))
    return words


def mask_profanity(text: str) -> str:
    bare = TRAILING_PUNCTUATION.sub("", text)
    if bare.lower() not in PROFANITY or len(bare) < 2:
        return text
    return bare[0] + "*" * (len(bare) - 1) + text[len(bare):]
