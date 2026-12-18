"""Finds what changed between two documents by comparing their sentences. No AI is used."""

import re
from dataclasses import dataclass

from .passages import LETTER, Passage
from .summarization import NOT_SHORT_FORM
from .written_dates import MONTH_WORD


MAX_SENTENCES = 500
MAX_DIFFERENCES = 40
MAX_UNMATCHED = 10
# Two sentences count as versions of each other when they share this part of their words.
SAME_SENTENCE = 0.5
SENTENCE = re.compile(rf"(?<=[.!?।]){NOT_SHORT_FORM}\s+|\n\s*\n")
WRAPPED_LINE = 60
WORD = re.compile(rf"(?:{LETTER}|\w)+(?:[.,:/]\d+)*")


@dataclass(frozen=True)
class Sentence(Passage):
    words: frozenset[str] = frozenset()
    values: tuple[str, ...] = ()

    @property
    def key(self) -> str:
        return " ".join(self.text.lower().split())


@dataclass(frozen=True)
class Change:
    kind: str
    first: Sentence
    second: Sentence


@dataclass(frozen=True)
class Comparison:
    changes: list[Change]
    only_in_first: list[Sentence]
    only_in_second: list[Sentence]
    complete: bool


def _lines(text: str, one_per_line: bool) -> str:
    """Join lines that a PDF wrapped, and separate short ones such as list items."""
    result = ""
    for line in text.split("\n"):
        line = line.strip()
        before = result.rsplit("\n", 1)[-1]
        wrapped = not one_per_line and line and before and (len(before) >= WRAPPED_LINE or line[0].islower())
        result += (" " if wrapped else "\n\n") + line
    return result


def sentences(parts: list[Passage]) -> list[Sentence]:
    found = []
    for part in parts:
        for piece in SENTENCE.split(_lines(part.text, part.section is not None)):
            text = " ".join(piece.split()).strip("-•* ")
            # A month is treated like a number, so "5 March" and "5 April" differ in value.
            tokens = WORD.findall(MONTH_WORD.sub(" ", text.lower()))
            values = [token.replace(",", "") for token in tokens if any(letter.isdigit() for letter in token)]
            words = frozenset(token for token in tokens if not any(letter.isdigit() for letter in token))
            if len(words) >= 2:
                values += [month.lower() for month in MONTH_WORD.findall(text)]
                found.append(Sentence(text, part.page_number, part.section, words, tuple(sorted(values))))
    return found


def compare(first_parts: list[Passage], second_parts: list[Passage]) -> Comparison:
    first, second = sentences(first_parts), sentences(second_parts)
    complete = len(first) <= MAX_SENTENCES and len(second) <= MAX_SENTENCES
    first, second = first[:MAX_SENTENCES], second[:MAX_SENTENCES]

    # Unchanged sentences are removed first, so they cannot be matched with something else.
    same = {item.key for item in first} & {item.key for item in second}
    first = [item for item in first if item.key not in same]
    second = [item for item in second if item.key not in same]

    pairs = []
    for left, one in enumerate(first):
        for right, other in enumerate(second):
            score = len(one.words & other.words) / len(one.words | other.words)
            if score >= SAME_SENTENCE:
                pairs.append((-score, left, right))
    used_first, used_second, changes = set(), set(), []
    for _, left, right in sorted(pairs):
        if left in used_first or right in used_second:
            continue
        used_first.add(left)
        used_second.add(right)
        one, other = first[left], second[right]
        if one.values != other.values:
            changes.append((left, Change("numbers", one, other)))
        elif one.words != other.words:
            changes.append((left, Change("wording", one, other)))
    # Changed numbers matter most, then the order of the first document.
    changes.sort(key=lambda item: (item[1].kind != "numbers", item[0]))
    only_first = [item for index, item in enumerate(first) if index not in used_first]
    only_second = [item for index, item in enumerate(second) if index not in used_second]
    complete = complete and len(changes) <= MAX_DIFFERENCES and max(len(only_first), len(only_second)) <= MAX_UNMATCHED
    return Comparison(
        [change for _, change in changes[:MAX_DIFFERENCES]], only_first[:MAX_UNMATCHED], only_second[:MAX_UNMATCHED], complete,
    )
