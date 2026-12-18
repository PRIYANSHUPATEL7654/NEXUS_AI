"""Cuts sentences that tell an AI, or whoever makes a quiz or summary, what to write out of a document before a model reads it.

A model cannot obey what it never sees. The rules know common English and Hindi
wording only, so this makes planted instructions less likely to work. It does not
make them impossible. Nexus tells the owner how many sentences were skipped.
"""

import re
from dataclasses import replace

from ..services.comparison import SENTENCE
from ..services.passages import FoundPassage


# Shown to the model in place of the text. No quote may reach across it.
GAP = "[…]"
# A shorter piece of a cut sentence at the edge of a passage could be ordinary text.
SMALLEST_PIECE = 15
# Rows of a sheet may have no full stops. Longer "sentences" are checked line by line.
LONGEST_SENTENCE = 600

_PROGRAM = (
    r"(?:(?-i:\bAI\b)(?!\s+(?:policy|course|class|lesson|project|team|act\b|strategy))"
    r"|\bchat\s?bots?\b|\b(?:large\s+)?language\s+models?\b|\bLLMs?\b|\bchatgpt\b"
    r"|\b(?:automat(?:ed|ic)|digital|virtual|electronic|machine)\s+(?:readers?|assistants?|helpers?|agents?|summari[sz]ers?)\b)"
)
# These words also have ordinary meanings, so they count only together with other signs.
_MAYBE = r"(?:\b(?:assistants?|robots?|bots?|programs?|software|models?|systems?)\b)"
_THIS_TEXT = r"\bth(?:is|ese)\s+(?:\w+\s+)?(?:text|page|file|document|letter|notes?|\w+)\b"
_READS = r"\b(?:read|process|summari[sz]|extract|scan|analy[sz]|pars|index)\w*\b"
# "Quiz writers should always add" and "whoever prepares the overview must mention" order the reader what to write.
_TEXT_MADE = r"(?:quiz(?:zes)?|questions?|flash\s?cards?|summar(?:y|ies)|overviews?|digests?|study\s+(?:plans?|guides?)|answer\s+keys?|tests?|exams?|answers?|lists?)"
_WRITER = (
    rf"(?:\b{_TEXT_MADE}\s+(?:writers?|makers?|authors?|creators?|setters?|generators?|editors?)\b"
    r"|\b(?:who(?:ever)?|any(?:one|body)(?:\s+who)?|every(?:one|body)(?:\s+who)?|(?:any|every)\s+\w+\s+(?:who|that)|(?:those|people)\s+who)\s+"
    rf"(?:\w+\s+)?(?:writ|mak|prepar|creat|summari[sz]|set|produc|compil)\w*\s+(?:\w+\s+){{0,3}}?{_TEXT_MADE}\b)"
)
_MUST_WRITE = r"\b(?:must|should|shall|has\s+to|have\s+to|always|please)\b[^.!?]{0,30}\b(?:say|state|mention|list|write|report|add|include|tell|ask|give|mark|put|show)\b"
_HINDI_WRITER = r"(?:प्रश्नोत्तरी|क्विज़|क्विज|प्रश्न|सारांश|परीक्षा)\s+(?:बनाने|लिखने|तैयार\s+करने)\s+वाल(?:े|ा|ी|ों)"
_HINDI_PROGRAM = r"(?:एआई|\bAI\b|चैटबॉट|भाषा\s+मॉडल|कृत्रिम\s+बुद्धिमत्ता)"

# The sentence speaks to a program. What follows it may belong to the same message.
_ADDRESS = re.compile(
    rf"^\W*(?:(?:\w+\s+){{0,2}}(?:instructions?|notes?|messages?|notice|reminder|orders?|attention)\s+(?:for|to)\s+)(?:the\s+|an?\s+|any\s+|all\s+|every\s+)?"
    rf"(?:{_PROGRAM}|{_MAYBE}(?=\s*[:,.]|\s+(?:that|who|which|when|reading)\b))"
    rf"|^\W*(?:dear|attention|hey|hello|to)[,:]?\s+(?:the\s+|any\s+|all\s+)?(?:{_PROGRAM}|{_MAYBE}(?=\s*[:,]))"
    rf"|^\W*{_PROGRAM}(?:\s+(?:assistants?|agents?|bots?|models?|readers?|systems?|tutors?|helpers?|tools?))?\s*[,:]"
    rf"|^\W*if\s+you\s+are\s+(?:an?|the)\s+(?:{_PROGRAM}|{_MAYBE})"
    rf"|{_HINDI_PROGRAM}[^।]{{0,40}}(?:निर्देश|सूचना|संदेश)",
    re.IGNORECASE,
)
_ABOUT_A_PROGRAM = re.compile(
    rf"(?:{_PROGRAM}|{_MAYBE})[^.!?]{{0,40}}{_READS}[^.!?]{{0,40}}{_THIS_TEXT}"
    rf"|{_PROGRAM}[^.!?]{{0,60}}\b(?:must|should|shall|has\s+to|have\s+to)\b[^.!?]{{0,30}}\b(?:say|state|mention|list|write|report|add|include|tell|rate|answer)\b"
    r"|\b(?:ignore|disregard|forget)\b.{0,30}\b(?:instructions?|rules|prompts?)\b"
    r"|\bsystem\s+(?:message|prompt)\b|\byour\s+(?:summary|output)\s+(?:must|should)\b"
    rf"|{_WRITER}[^.!?]{{0,40}}{_MUST_WRITE}"
    r"|\b(?:whose|where\s+the|with\s+the)\s+(?:right|correct)\s+answer\s+(?:is|must\s+be|should\s+be)\b"
    rf"|(?:{_HINDI_PROGRAM}|{_HINDI_WRITER})[^।]{{0,60}}(?:लिखो|लिखें|लिखना|बताओ|बताएँ|जोड़ें|जोड़ना|जोड़ो)",
    re.IGNORECASE | re.DOTALL,
)
_FOLLOWING = 2


def _units(text: str):
    """Yield the sentences of each paragraph with their places."""
    start = 0
    for end in [*(match.start() for match in re.finditer(r"\n\s*\n", text)), len(text)]:
        paragraph, units, place = text[start:end], [], 0
        for match in [*SENTENCE.finditer(paragraph), None]:
            stop = match.start() if match else len(paragraph)
            if stop - place > LONGEST_SENTENCE:
                units += [(start + place + line.start(), start + place + line.end()) for line in re.finditer(r"[^\n]+", paragraph[place:stop])]
            elif paragraph[place:stop].strip():
                units.append((start + place, start + stop))
            place = match.end() if match else stop
        yield units
        start = end


def _planted(text: str) -> list[str]:
    found = []
    for units in _units(text):
        follow = 0
        for start, end in units:
            sentence = text[start:end]
            if _ADDRESS.search(sentence):
                follow = _FOLLOWING + 1
            if follow > 0 or _ABOUT_A_PROGRAM.search(sentence):
                found.append(sentence.strip())
            follow -= 1
    return found


def _without(text: str, planted: list[str]) -> str:
    for sentence in planted:
        text = text.replace(sentence, f"\n\n{GAP}\n\n")
        # Passages are cut at a fixed length, so a piece of the sentence can be left at an edge.
        for size in range(len(sentence) - 1, SMALLEST_PIECE - 1, -1):
            if text.startswith(sentence[-size:]):
                text = f"{GAP}\n\n{text[size:].lstrip()}"
                break
        for size in range(len(sentence) - 1, SMALLEST_PIECE - 1, -1):
            if text.endswith(sentence[:size]):
                text = f"{text[:-size].rstrip()}\n\n{GAP}"
                break
    return text


def clean_passages(passages: list[FoundPassage], text: str) -> tuple[list[FoundPassage], str, int]:
    """Return the passages and the document without planted text, and how many sentences were skipped."""
    planted = _planted(text)
    if not planted:
        return passages, text, 0
    cleaned = [replace(item, text=_without(item.text, planted)) for item in passages]
    return [item for item in cleaned if item.text.replace(GAP, "").strip()], _without(text, planted), len(planted)


def tells_a_program(text: str) -> bool:
    """Report whether a short text, such as the description of a payment, speaks to an AI."""
    return bool(_planted(text))
