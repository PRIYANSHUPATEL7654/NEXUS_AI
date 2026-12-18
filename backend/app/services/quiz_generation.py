"""Makes basic quizzes by removing one word from a sentence, and recognises repeated questions. No AI is used."""

import hashlib
import random
import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass

from .comparison import Sentence, sentences
from .passages import LETTER, Passage


# A shorter sentence gives no clue, and a longer one is usually a table without full stops.
SHORTEST, LONGEST = 25, 400
KEYWORDS = 80
WORD = re.compile(rf"(?<!\w){LETTER}(?:{LETTER}|-)+")
HINDI = re.compile(r"[ऀ-ॿ]")
TOKEN = re.compile(rf"(?:{LETTER}|\w)+")
STOP_WORDS = {
    "about", "after", "again", "also", "because", "been", "before", "being", "between", "could", "does", "every", "first", "from",
    "have", "into", "more", "most", "must", "only", "other", "should", "some", "than", "that", "their", "them", "then", "there",
    "these", "they", "this", "those", "through", "using", "very", "were", "what", "when", "where", "which", "while", "will",
    "with", "would", "your",
    "अपना", "अपनी", "अपने", "इसके", "उनके", "उसके", "करता", "करती", "करते", "करना", "करें", "किया", "गया", "जाता", "जाती", "जाते", "तथा",
    "नहीं", "नामक", "लिए", "लेकिन", "वाला", "वाली", "वाले", "साथ", "सकता", "सकते", "होता", "होती", "होते",
}
# Words that only shape a question. They say nothing about its subject.
QUESTION_WORDS = {
    "is", "of", "in", "to", "an", "it", "do", "the", "and", "are", "for", "how", "why", "who", "was", "has", "can", "did", "according", "document", "complete", "statement",
    "दस्तावेज़", "अनुसार", "वाक्य", "पूरा", "कीजिए", "है", "हैं", "में", "का", "की", "के", "को", "से", "और", "पर", "ने", "यह", "क्या", "कौन", "किस", "किसे", "कब",
    "कहाँ", "कैसे", "क्यों", "कितना", "कितनी", "कितने",
}
# The first letters of words that stand for anyone, such as "the person must".
ANYBODY = {"perso", "peopl", "someo", "anyon", "every", "worke", "visit", "membe"}
# A rule with such a word also covers the person or thing that a question is about.
FOR_ALL = re.compile(r"\b(?:everyone|everybody|everything|anyone|all|always|never|nobody|nothing)\b|सभी|हमेशा|कभी", re.IGNORECASE)
HOW_MANY = re.compile(r"\bhow\s+many\s+([\w-]+)(?:\s+([\w-]+))?|(?:कितने|कितनी|कितना)\s+(\S+)", re.IGNORECASE)
# "Twice a week" answers "how many times", and "three months" answers "how much time".
NO_UNIT = {"times", "time", "बार", "समय", "देर", "दिनों"}
# "How many can they borrow?" names what is counted somewhere else.
NO_UNIT |= {"can", "could", "may", "must", "should", "will", "do", "does", "did", "are", "is", "were", "have", "has", "होते", "होती", "होता", "हैं", "है", "थे"}
# A question about such a sentence must name the condition. Otherwise everybody needs an ambulance after a sting.
CONDITION = re.compile(r"\b(?:if|when|who|whose|unless|until)\b|यदि|अगर|जब", re.IGNORECASE)
# The part of a question that says in which case, or what for.
CASE = re.compile(
    r"\b(?:if|when|before|after|unless|until|while)\b|\bto\s+(?=(?:prevent|avoid|stop|reduce|improve|ensure|protect|keep)\b)|यदि|अगर|जब",
    re.IGNORECASE,
)
SAME_QUESTION = 0.8
SAME_MEANING = 0.6
NEGATIONS = {"not", "no", "never", "cannot", "without", "नहीं", "बिना", "न", "मत"}


class QuizGenerationError(ValueError):
    pass


@dataclass(frozen=True)
class GeneratedQuestion:
    question: str
    options: list[str]
    correct_option_index: int
    explanation: str
    quote: str
    page_number: int | None = None
    section: str | None = None


@dataclass(frozen=True)
class QuizReadiness:
    ready: bool
    character_count: int
    sentence_count: int
    keyword_count: int
    reason: str


def _tokens(text: str) -> list[str]:
    return TOKEN.findall(text.lower())


def fingerprint(question: str, answer: str) -> str:
    """Return the same value for the same question, whatever its capitals, spaces or punctuation."""
    return hashlib.sha256("|".join(" ".join(_tokens(part)) for part in (question, answer)).encode()).hexdigest()


def _subject(question: str) -> tuple[set[str], set[str]]:
    words = {word for word in _tokens(question) if word not in STOP_WORDS and word not in QUESTION_WORDS}
    numbers = {word for word in words if any(letter.isdigit() for letter in word)}
    return {word[:5] for word in words - numbers if len(word) > 1}, numbers


def same_subject(question: str, text: str) -> bool:
    """Report whether two texts share a word or number that says what they are about."""
    words, numbers = _subject(question)
    known, known_numbers = _subject(text)
    return bool(words & known or numbers & known_numbers)


def _says_not(text: str) -> bool:
    return "n't" in text.lower().replace("’", "'") or bool(NEGATIONS & set(_tokens(text)))


def says_the_same(statement: str, source: str, asked: str = "") -> bool:
    """Report whether most words of a statement stand in its source, and both or neither say "not".

    An answer is read together with its question, because the "not" may stand in either of them.
    This also drops honest statements in very different words. That is safer than showing
    "leaves are blue" as something a document says.
    """
    words, numbers = _subject(statement)
    known, known_numbers = _subject(f"{source} {asked}")
    said = len(words & known) + len(numbers & known_numbers)
    return said > 0 and said >= SAME_MEANING * len(words | numbers) and (
        _says_not(f"{asked} {statement}") == _says_not(source)
    )


def same_point(one: str, other: str) -> bool:
    """Report whether two answers taken from the same sentence share at least half of their words."""
    first, second = (words | numbers for words, numbers in (_subject(one), _subject(other)))
    return bool(first and second) and 2 * len(first & second) >= min(len(first), len(second))


def about_the_question(sentence: str, question: str, answer: str) -> bool:
    """Report whether a question and its answer use more than half of what a sentence says."""
    words, numbers = _subject(sentence)
    known, known_numbers = _subject(f"{question} {answer}")
    return 2 * (len(words & known) + len(numbers & known_numbers)) > len(words | numbers)


def names_the_condition(sentence: str, question: str, answer: str) -> bool:
    """Report whether a question or its answer holds at least half of the first words after "if", "when" or "who"."""
    match = CONDITION.search(sentence)
    if match is None:
        return True
    rest = re.split(r"[,;।]", sentence[match.end():])[0]
    words = [word for word in _tokens(rest) if word not in STOP_WORDS and word not in QUESTION_WORDS and len(word) > 1][:3]
    known = {word[:5] for word in _tokens(f"{question} {answer}")}
    return 2 * sum(word[:5] in known for word in words) >= len(words)


def adds_a_case(question: str, sentence: str) -> bool:
    """Report whether a question names a case that its source sentence does not speak about.

    "Where are tickets sold if the train does not run?" has no answer in "Tickets are sold at the east door".
    """
    if _says_not(question) and not _says_not(sentence):
        return True
    known = {word[:4] for part in _subject(sentence) for word in part}
    for match in CASE.finditer(question):
        words = {word[:4] for part in _subject(re.split(r"[,;।]", question[match.end():])[0]) for word in part}
        if 2 * len(words & known) < len(words):
            return True
    return False


def copies_the_sentence(answer: str, sentence: str) -> bool:
    """Report whether an answer is the whole source sentence. That states a fact but does not answer a question."""
    words, numbers = _subject(sentence)
    known, known_numbers = _subject(answer)
    return len(words | numbers) > 1 and words <= known and numbers <= known_numbers


def also_stated(option: str, question: str, sentence: str) -> bool:
    """Report whether a sentence about the same subject holds every word of a wrong option."""
    words, numbers = _subject(option)
    known, known_numbers = _subject(sentence)
    # "At" and "by" are too short to tell anything.
    words = {word for word in words - ANYBODY if len(word) > 2}
    # "wear" and "wears", or "tie" and "tied", are one word here.
    found = all(any(other.startswith(word) or word.startswith(other) for other in known if len(other) > 2) for word in words)
    return len(words) >= 2 and found and numbers <= known_numbers and (
        same_subject(question, sentence) or bool(FOR_ALL.search(sentence))
    )


def counts_the_same(question: str, sentence: str) -> bool:
    """Report whether a sentence counts what a question asks for. "Twenty teeth" does not say how many years."""
    for match in HOW_MANY.finditer(question):
        asked = [word.lower().strip("?,.।") for word in match.groups() if word]
        known = [word.lower() for word in TOKEN.findall(sentence)]
        # The second word helps with "how many high tides", where the first one only describes.
        if asked[0] not in NO_UNIT and not any(word[:4] == other[:4] for word in asked for other in known if word not in STOP_WORDS):
            return False
    return True


def adds_nothing(answer: str, right: str, question: str) -> bool:
    """Report whether an answer written as a sentence only repeats its question around the right answer."""
    words, numbers = _subject(answer)
    known, known_numbers = _subject(f"{right} {question}")
    return words <= known and numbers <= known_numbers


def repeats_the_question(answer: str, question: str) -> bool:
    """Report whether an answer holds nothing that its question does not say."""
    words, numbers = _subject(answer)
    known, known_numbers = _subject(question)
    # "make" and "makes" are one word here.
    found = all(any(other.startswith(word) or word.startswith(other) for other in known if len(other) > 2) for word in words)
    return bool(words | numbers) and found and numbers <= known_numbers


def is_repeat(question: str, others: list[str]) -> bool:
    """Report whether a question asks nearly the same as another. Different numbers make a different question."""
    words, numbers = _subject(question)
    for other in others:
        known, known_numbers = _subject(other)
        if not words | known:
            if _tokens(question) == _tokens(other):
                return True
        elif numbers == known_numbers and len(words & known) >= SAME_QUESTION * len(words | known):
            return True
    return False


def _useful(word: str) -> bool:
    return len(word) >= (3 if HINDI.search(word) else 4) and word.lower() not in STOP_WORDS


def _keywords(found: list[Sentence]) -> dict[str, str]:
    """Return the most used words, each with the way it is written."""
    written = [match.group() for sentence in found for match in WORD.finditer(sentence.text) if _useful(match.group())]
    display: dict[str, str] = {}
    for word in written:
        # A word that has a capital only at the start of a sentence is not a name.
        if word.lower() not in display or word.islower():
            display[word.lower()] = word
    return {word: display[word] for word, _ in Counter(word.lower() for word in written).most_common(KEYWORDS)}


def _usable(parts: list[Passage]) -> list[Sentence]:
    unique = {sentence.key: sentence for sentence in sentences(parts) if SHORTEST <= len(sentence.text) <= LONGEST}
    return list(unique.values())


def _wrong_words(answer: str, sentence: Sentence, keywords: dict[str, str]) -> list[str]:
    """Return three words that are not in the sentence, as similar in form to the answer as possible."""
    used = {word.lower() for word in WORD.findall(sentence.text)}
    others = [word for key, word in keywords.items() if key not in used]
    others.sort(key=lambda word: (
        word[0].isupper() != answer[0].isupper(), word[-2:].lower() != answer[-2:].lower(), abs(len(word) - len(answer)), word.lower(),
    ))
    return others[:3]


def _question(sentence: Sentence, keywords: dict[str, str]) -> GeneratedQuestion | None:
    """Make the one question that a sentence gives."""
    candidates = [word.lower() for word in WORD.findall(sentence.text) if word.lower() in keywords]
    if not candidates:
        return None
    blank = max(candidates, key=len)
    answer = keywords[blank]
    options = [*_wrong_words(answer, sentence, keywords), answer]
    if len(options) < 4:
        return None
    random.Random(sentence.key).shuffle(options)
    # Every copy is removed, or the sentence would give the answer away.
    text = WORD.sub(lambda match: "_____" if match.group().lower() == blank else match.group(), sentence.text)
    hindi = bool(HINDI.search(answer))
    return GeneratedQuestion(
        question=f"{'वाक्य पूरा कीजिए' if hindi else 'Complete the statement'}: {text}",
        options=options, correct_option_index=options.index(answer),
        explanation=f'{"दस्तावेज़ में लिखा है" if hindi else "The source document states"}: "{sentence.text}"',
        quote=sentence.text, page_number=sentence.page_number, section=sentence.section,
    )


def quiz_readiness(parts: list[Passage]) -> QuizReadiness:
    found = _usable(parts)
    keywords = _keywords(found)
    ready = any(_question(sentence, keywords) for sentence in found)
    if not found:
        reason = f"No sentence with {SHORTEST} to {LONGEST} readable characters was found."
    elif not ready:
        reason = "The document has too few different words to make one right and three wrong options."
    else:
        reason = "The document is ready for a quiz."
    return QuizReadiness(
        ready=ready, character_count=sum(len(part.text.strip()) for part in parts),
        sentence_count=len(found), keyword_count=len(keywords), reason=reason,
    )


def generate_quiz(
    parts: list[Passage], question_count: int, existing: list[str] | None = None, used_quotes: Iterable[str] = (),
) -> list[GeneratedQuestion]:
    """Return questions from different sentences, leaving out used sentences and near repeats of existing questions."""
    readiness = quiz_readiness(parts)
    if not readiness.ready:
        raise QuizGenerationError(f"This document is not ready for a quiz. {readiness.reason}")
    found = _usable(parts)
    keywords = _keywords(found)
    asked = list(existing or [])
    used = {" ".join(_tokens(quote)) for quote in used_quotes}
    made: list[GeneratedQuestion] = []
    for sentence in found:
        question = None if " ".join(_tokens(sentence.text)) in used else _question(sentence, keywords)
        if question is None or is_repeat(question.question, asked):
            continue
        made.append(question)
        asked.append(question.question)
        if len(made) == question_count:
            break
    if not made:
        raise QuizGenerationError("This topic already has every basic question that its document gives.")
    return made
