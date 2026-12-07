"""Noise-tolerant, local ISL gloss composition using reviewed phrase rules.

This module does not call an online language model or invent meanings. It
extracts the longest supported phrase spans and returns every unparsed gloss
for correction. The existing exact composer remains authoritative whenever it
can translate the complete sequence.
"""
from dataclasses import dataclass
from typing import Sequence

from .sentences import compose_english


# This sequence was explicitly identified as ambiguous in the product
# requirements. Do not salvage a coincidental phrase from inside it.
AMBIGUOUS_SEQUENCE = ("GO", "HELLO", "NO", "YOU", "EAT", "FOOD")

# Standalone words allowed as complete short utterances when a long draft is
# being segmented. Nouns and verbs such as FOOD, EAT, MEDICINE, and PAIN are
# excluded because a lone sign does not establish the speaker's intent.
STANDALONE_UTTERANCES = {"HELLO", "THANK_YOU", "HELP", "YES", "NO",
                         "PLEASE", "STOP", "WAIT", "EMERGENCY"}
MAX_PHRASE_TOKENS = 6


@dataclass(frozen=True)
class Composition:
    sentence: str
    clauses: tuple[str, ...]
    recognized: tuple[tuple[str, ...], ...]
    unmatched: tuple[str, ...]
    partial: bool
    ambiguous: bool = False


def _contains_ambiguous_sequence(tokens: tuple[str, ...]) -> bool:
    width = len(AMBIGUOUS_SEQUENCE)
    return any(tokens[i:i + width] == AMBIGUOUS_SEQUENCE
               for i in range(max(0, len(tokens) - width + 1)))


def compose_sequence(glosses: Sequence[str]) -> Composition | None:
    """Build a safe sentence draft from one or more contiguous known phrases.

    Returns ``None`` if no phrase is recognized, or if an explicitly
    ambiguous sequence is present. Original labels are managed by the caller;
    this result only reports which contiguous spans contributed to the draft.
    """
    tokens = tuple("I" if gloss == "ME" else gloss for gloss in glosses)
    if not tokens or _contains_ambiguous_sequence(tokens):
        return None

    clauses: list[str] = []
    recognized: list[tuple[str, ...]] = []
    unmatched: list[str] = []
    index = 0
    while index < len(tokens):
        match = None
        match_width = 0
        upper = min(MAX_PHRASE_TOKENS, len(tokens) - index)
        for width in range(upper, 0, -1):
            phrase = tokens[index:index + width]
            sentence = compose_english(phrase)
            if sentence is not None and (width > 1 or phrase[0] in STANDALONE_UTTERANCES):
                match, match_width = (phrase, sentence), width
                break

        if match is None:
            unmatched.append(tokens[index])
            index += 1
            continue

        phrase, sentence = match
        # Collapse only immediately repeated, identical phrase captures.
        if not clauses or clauses[-1] != sentence:
            clauses.append(sentence)
            recognized.append(phrase)
        index += match_width

    if not clauses:
        return None
    # Preserve unmatched labels in order but avoid a wall of duplicate noise.
    remainder = tuple(dict.fromkeys(unmatched))
    return Composition(
        sentence=" ".join(clauses),
        clauses=tuple(clauses),
        recognized=tuple(recognized),
        unmatched=remainder,
        partial=bool(remainder),
    )
