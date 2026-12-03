from dataclasses import dataclass

from .words import Word

SENTENCE_END = ".?!"
GROUP_BREAK_GAP_SECONDS = 0.7
HOLD_AFTER_SPEECH_SECONDS = 0.35
JOIN_GAP_SECONDS = 0.5


@dataclass(frozen=True)
class State:
    """One caption picture: a group of words with one of them highlighted."""
    start: float
    end: float
    words: tuple[str, ...]
    active: int
    group_start: float


def build_states(words: list[Word], words_per_group: int) -> list[State]:
    groups = _group(words, max(1, words_per_group))
    states: list[State] = []
    for number, group in enumerate(groups):
        following = groups[number + 1][0].start if number + 1 < len(groups) else None
        group_end = _group_end(group, following)
        texts = tuple(word.text for word in group)
        for position, word in enumerate(group):
            end = group[position + 1].start if position + 1 < len(group) else group_end
            states.append(State(word.start, max(end, word.start + 0.01), texts, position,
                                group[0].start))
    return states


def state_at(states: list[State], seconds: float) -> State | None:
    low, high = 0, len(states) - 1
    while low <= high:
        middle = (low + high) // 2
        state = states[middle]
        if seconds < state.start:
            high = middle - 1
        elif seconds >= state.end:
            low = middle + 1
        else:
            return state
    return None


def _group(words: list[Word], size: int) -> list[list[Word]]:
    groups: list[list[Word]] = []
    current: list[Word] = []
    for word in words:
        if current and _should_break(current, word, size):
            groups.append(current)
            current = []
        current.append(word)
    return groups + ([current] if current else [])


def _should_break(current: list[Word], word: Word, size: int) -> bool:
    last = current[-1]
    return (len(current) >= size
            or last.text.rstrip("\"')]")[-1:] in SENTENCE_END
            or word.start - last.end > GROUP_BREAK_GAP_SECONDS)


def _group_end(group: list[Word], following_start: float | None) -> float:
    last_end = group[-1].end
    if following_start is not None and following_start - last_end <= JOIN_GAP_SECONDS:
        return following_start
    return last_end + HOLD_AFTER_SPEECH_SECONDS
