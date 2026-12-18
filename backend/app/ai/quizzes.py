"""Writes quiz questions from a topic's document with local AI.

The model only suggests. Code looks for the answer in the document and checks the
options. Then the model answers the question once more without being told the right
answer. A question that fails any step is dropped, because a quiz that marks a right
answer wrong does harm.
"""

import random
import re
import time
from dataclasses import dataclass, field, replace
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from ..database import SessionLocal
from ..models import BackgroundJob, KnowledgeDocument, LearningTopic, QuizQuestion
from ..services import jobs
from ..services.passages import FoundPassage
from ..services.quiz_generation import about_the_question, adds_a_case, adds_nothing, also_stated, copies_the_sentence, counts_the_same, names_the_condition, fingerprint, is_repeat, repeats_the_question, same_point, same_subject, says_the_same
from ..services.quiz_results import same_answer
from .config import AISettings
from .documents import contains, find_words, fitting, numbers, supported
from .planted import GAP
from .reading import ask_part, foreign, load_document, mostly_hindi, nearest_first, split_sentences, stems


PASSAGES_PER_ROUND = 2
SENTENCES_PER_ROUND = 3
# Two words are a heading, not a fact.
SHORTEST_FACT = 4
# No new request starts after this, so a hard quiz ends with what it has.
QUIZ_SECONDS = 120
# The first sentence of a page can be its title, such as "House rules of the hostel".
TITLE = re.compile(r"\b(?:notes|rules|guide|handbook|lesson|chapter|course|introduction|basics|beginners)\b", re.IGNORECASE)
HINDI_TITLE = re.compile(r"(?:नियम|नोट्स|पाठ|अध्याय|परिचय|गाइड|जानकारी|मार्गदर्शिका)\s*[.।:]?$")
HAS_VERB = re.compile(r"\b(?:is|are|was|were|be|has|have|had|can|may|must|should|will|do|does|did|not)\b", re.IGNORECASE)
# Only a reason or a rule can be applied. A question about any other sentence asks for a fact, whatever it is called.
REASON = re.compile(r"\b(?:because|so\s+that|therefore|causes?|since)\b|क्योंकि|ताकि|इसलिए|के\s+कारण", re.IGNORECASE)
RULE = re.compile(
    r"\b(?:if|when|unless|until|must|should|only|never|may|no|not|than|at\s+(?:least|most)|under|needs?|before|after|every)\b|^(?:do|always|keep|take|put|leave|call|wear|use|open|close)\b"
    r"|यदि|अगर|जब|चाहिए|केवल|सिर्फ|मना|नहीं|\bन\b|से\s+(?:अधिक|कम|छोटे|बड़े|पहले)|तक|पर\s+ही",
    re.IGNORECASE,
)
ASKS_WHY = re.compile(r"\bwhy\b|\breasons?\b|\bwhat\s+(?:can\s+|could\s+|will\s+|would\s+|may\s+|might\s+)?(?:happens?|causes?)\b|क्यों|कारण|क्या\s+हो(?:गा|ता)", re.IGNORECASE)
ASKS_A_CASE = re.compile(r"\b(?:if|when)\b|यदि|अगर|जब", re.IGNORECASE)
# The parts of a sentence that a question can ask for.
BECAUSE = re.compile(r",?\s+(?:because|so\s+that)\s+|,?\s+(?:क्योंकि|ताकि)\s+", re.IGNORECASE)
IF_FIRST = re.compile(r"^(?:if|when)\s+[^,]+,\s*(?:then\s+)?(?P<result>.+)$", re.IGNORECASE)
IF_LAST = re.compile(r"^(?P<result>.+?),?\s+(?:if|when)\s+.+$", re.IGNORECASE)
ASKS_WHAT_TO_DO = re.compile(r"\bwhat\s+(?:must|should)\b|क्या\s+करना", re.IGNORECASE)
# "Half" and "one" are amounts too.
AMOUNT = re.compile(r"\d|\b(?:half|quarter|one|two|three|four|five|six|seven|eight|nine|ten|twelve|twenty|hundred|thousand)\b|आध[ाीे]|एक|दो|तीन|चार|पाँच|दस|सौ", re.IGNORECASE)
QUESTIONS_PER_ROUND = 3
LONGEST_QUOTE = 600
# A longer right answer joins several facts, and is easy to guess by its length.
LONGEST_ANSWER = 15
REMEMBERED_QUESTIONS = 12
LEVEL = {
    "easy": "easy: ask for one fact that is stated directly",
    "medium": "of medium difficulty: the learner must understand a fact or tell similar things apart",
    "hard": "hard: ask why something is so, or describe a new short case in one sentence and then ask what follows from the rule. Do not ask for a fact that is only remembered",
}
TASK = {
    "multiple_choice": "Write multiple-choice questions.",
    "true_false": "Write questions that are answered with one word, name, number or date copied from the passage.",
    "short_answer": "Write questions that are answered with one to five words copied from the passage.",
    "scenario": "Write scenario questions: describe a short situation with an invented person, then ask for the one thing that applies or must be done. Write at most three short sentences.",
}
COPIED = {"true_false", "short_answer"}
# A learner does not see the passages while answering.
POINTS_AT_TEXT = re.compile(r"\bpassages?\b|\b(?:text|sentence|section)\s+(?:above|below)\b|\babove\s+text\b", re.IGNORECASE)
# "What happens, and why?" has two answers, so one of them can be wrong.
TWO_QUESTIONS = re.compile(r"\b(?:and|or)\s+(?:what|why|how|when|where|which|who)\b|और\s+(?:क्या|क्यों|कैसे|कब|कहाँ|कौन)", re.IGNORECASE)
# "₹900 or more" is still true for 8,000, so a changed number beside such words may not make a sentence false.
COMPARES = re.compile(
    r"\b(?:or\s+more|or\s+less|at\s+(?:least|most)|than|under|over|above|below|within|up\s+to|between|until|before|after)\b|से\s+(?:अधिक|कम|ज़्यादा|ऊपर|नीचे)|के\s+भीतर|तक",
    re.IGNORECASE,
)
# Such a sentence says little without the one before it.
HINDI_PREVIOUS = re.compile(r"(?:इस|इसे|इसका|इसकी|इसके|इन्हें|यह|ये|वह|वे|उस|उसे)\s")
ONE = {"one", "1", "एक"}
NOT_AN_OPTION = re.compile(r"\b(?:all|none|both|neither)\s+of\s+(?:the\s+|these\b|them\b)|उपरोक्त|इनमें से", re.IGNORECASE)
CODE = re.compile(
    r"^\s*(?:def|class|import|from|for|while|if|public|private|const|let|var|function|return|print)\b.*[:;({]\s*\w*.*$"
    r"|\bSELECT\b.+\bFROM\b|^\s*#include\b|</\w+>|\w+\([^)\n]*\)\s*[;{]",
    re.MULTILINE,
)
# As one of the options a small model chooses it. As a rule in the task, it was ignored.
UNDECIDED = "The passages do not decide this, more than one option is right, or the question makes no sense"
# A statement that is false in the document can be true elsewhere, and an instruction is neither true nor false by itself.
ACCORDING = {False: "According to your document: ", True: "आपके दस्तावेज़ के अनुसार: "}
CODE_ANSWER = re.compile(r"\w\(.*\)|[=;{]|\bSELECT\b|</", re.DOTALL)
UNCHECKED_CODE = "This sample answer was written by local AI. It was not run or checked."


class ShortDraft(BaseModel):
    # Ollama writes fields in alphabetical order, so these names put the question before its answers.
    passage: int = Field(description="The number of the passage that answers the question")
    question: str = Field(max_length=400, description="Asks for one thing only")
    right_answer: str = Field(max_length=120, description="A few words")


class StatementDraft(ShortDraft):
    wrong_answers: list[str] = Field(min_length=2, max_length=3, description="Answers of the same kind that are clearly wrong")


class DraftQuestion(ShortDraft):
    why_right: str = Field(max_length=200, description="Why the right answer is right, in at most 15 words")
    wrong_answers: list[str] = Field(
        min_length=3, max_length=4, json_schema_extra={"minItems": 4}, description="Four answers as long as the right one that look possible but are clearly wrong",
    )


class DraftQuestions(BaseModel):
    questions: list[DraftQuestion] = Field(max_length=QUESTIONS_PER_ROUND)


class StatementDrafts(BaseModel):
    questions: list[StatementDraft] = Field(max_length=QUESTIONS_PER_ROUND)


class ShortDrafts(BaseModel):
    questions: list[ShortDraft] = Field(max_length=QUESTIONS_PER_ROUND)


# Asking only for what is used makes a small model much faster.
DRAFTS = {"true_false": StatementDrafts, "short_answer": ShortDrafts}


class CodeTask(BaseModel):
    # With fields called "question" and "answer" the model asked for facts instead of code.
    passage: int
    program_task: str = Field(
        max_length=500, description="What the code must do, with example values, for example: Write a function that takes a list of names and returns the longest one",
    )
    solution_code: str = Field(max_length=1000, description="Only code")


class CodeTasks(BaseModel):
    tasks: list[CodeTask] = Field(min_length=1, max_length=2)


class Check(BaseModel):
    number: int = Field(description="The number of the question")
    option: int = Field(description="The number of the only right option")


class Checks(BaseModel):
    answers: list[Check] = Field(max_length=QUESTIONS_PER_ROUND)


class WrittenCheck(BaseModel):
    number: int = Field(description="The number of the question")
    written_answer: str = Field(max_length=200, description="Only the one to five words that answer it, never a sentence. Empty when the passages do not say")


class WrittenChecks(BaseModel):
    answers: list[WrittenCheck] = Field(max_length=QUESTIONS_PER_ROUND)


@dataclass(frozen=True)
class Question:
    kind: str
    question: str
    options: list[str]
    right: str
    explanation: str
    quote: str | None
    passage: FoundPassage

    @property
    def right_index(self) -> int | None:
        return self.options.index(self.right) if self.options else None


@dataclass
class Target:
    """One sentence to ask about, and the passage it stands in."""

    passage: FoundPassage
    around: FoundPassage
    kinds: set[str] = field(default_factory=set)
    tried: int = 0


@dataclass(frozen=True)
class Used:
    """What an earlier question asked about."""

    kind: str
    quote: str | None
    right: str


def has_code(text: str) -> bool:
    return bool(CODE.search(text))


def _one_line(text: str) -> str:
    return " ".join(text.split())


def _answer(text: str) -> str:
    """Remove the full stop of an answer, but not the one of "3 p.m."."""
    text = _one_line(text)
    return text if re.search(r"\b\w\.\w\.$", text) else text.strip(" .।")


def _sentences(text: str) -> list[str]:
    found: list[str] = []
    for sentence in split_sentences(text):
        if found and HINDI_PREVIOUS.match(sentence) and GAP not in found[-1]:
            found[-1] = f"{found[-1]} {sentence}"
        else:
            found.append(sentence)
    return found


def _source_of(draft: ShortDraft, part: list[FoundPassage], text: str, copied: bool) -> tuple[str, FoundPassage] | None:
    """Return the sentence that holds the answer and is about the question."""
    asked = stems(f"{draft.question} {draft.right_answer}")
    # A story before the question may say "has not", which does not belong to the answer.
    asks = split_sentences(draft.question)[-1]
    for passage in nearest_first(part, draft.passage):
        holding = [
            sentence for sentence in _sentences(passage.text)
            if len(sentence) <= LONGEST_QUOTE and contains(draft.right_answer, sentence) and same_subject(draft.question, sentence)
        ]
        # A longer answer may be worded differently. One sentence must hold all of it: an answer
        # made of several sentences can join facts that do not belong together.
        if not holding and not copied and len(draft.right_answer.split()) >= 3:
            holding = [
                sentence for sentence in _sentences(passage.text)
                if len(sentence) <= LONGEST_QUOTE and same_subject(draft.question, sentence)
                and supported(draft.right_answer, sentence, draft.question, text) and (says_the_same(draft.right_answer, sentence, draft.question) or says_the_same(draft.right_answer, sentence, asks))
            ]
        if holding:
            return max(holding, key=lambda sentence: len(asked & stems(sentence))), passage
    return None


def _answering_part(question: str, sentence: str) -> str | None:
    """Return the part of a sentence that answers a question about its reason, its rule or its result.

    A small model often copies the whole sentence "Porcelain is white because it contains kaolin"
    as the answer to "Why is porcelain white?".
    """
    asks = split_sentences(question)[-1]
    sentence = _answer(sentence)
    parts = BECAUSE.split(sentence)
    if len(parts) == 2:
        return parts[1] if ASKS_WHY.search(asks) else parts[0] if ASKS_WHAT_TO_DO.search(asks) else None
    found = IF_FIRST.match(sentence) or IF_LAST.match(sentence)
    # A question that does not describe this case is dropped by a later check.
    return found["result"] if found else None


def check_draft(draft: ShortDraft, kind: str, part: list[FoundPassage], text: str, swap: bool, hard: bool = False) -> Question | None:
    """Return a question whose answer the document supports, or nothing."""
    asked, right = _one_line(draft.question), _answer(draft.right_answer)
    wrong = [_answer(item) for item in getattr(draft, "wrong_answers", [])]
    draft = draft.model_copy(update={"question": asked, "right_answer": right})
    if not right or len(asked) < 10 or POINTS_AT_TEXT.search(asked) or GAP in f"{asked}{right}":
        return None
    if not (asked.endswith("?") or "__" in asked) or contains(right, asked) or foreign(" ".join([asked, right, *wrong]), text):
        return None
    if TWO_QUESTIONS.search(split_sentences(asked)[-1]):
        return None
    # A practical question may invent a case, such as a greenhouse at 35 degrees.
    if not (hard or kind == "scenario") and numbers(asked) - numbers(text):
        return None
    source = _source_of(draft, part, text, kind in COPIED)
    if source is None:
        return None
    quote, passage = source
    if kind not in COPIED and copies_the_sentence(right, quote) and (part_of_it := _answering_part(asked, quote)):
        right = part_of_it[0].upper() + part_of_it[1:]
    if len(right.split()) > LONGEST_ANSWER or not counts_the_same(asked, quote):
        return None
    if adds_a_case(split_sentences(asked)[-1], quote) or (kind != "true_false" and copies_the_sentence(right, quote)):
        return None
    # "Why does walking make the heart strong?" "Because walking makes the heart strong."
    if kind not in COPIED and repeats_the_question(right, asked):
        return None
    if hard and kind not in COPIED and not _needs_thought(asked, quote, kind):
        return None
    # An invented case can share one common word with a sentence that does not decide it.
    if (hard or kind == "scenario") and not about_the_question(quote, asked, right):
        return None
    if kind != "true_false" and not names_the_condition(quote, asked, right):
        return None
    shown = _one_line(quote)
    says = f'The document says: "{shown}"'
    why = _one_line(getattr(draft, "why_right", ""))
    explained = why.endswith((".", "!", "।")) and not (POINTS_AT_TEXT.search(why) or foreign(why, text)) and (
        supported(why, quote, asked, text) and says_the_same(why, quote, asked)
    )
    explanation = why if explained else says

    if kind == "short_answer":
        return Question(kind, asked, [], right, explanation, quote, passage) if len(right.split()) <= 5 else None
    if NOT_AN_OPTION.search(right):
        return None
    fair: list[str] = []
    for item in wrong:
        same = any(same_answer(item, other) or item.lower() == other.lower() for other in [right, *fair])
        # An option that the same sentence also mentions could be right as well.
        # "A dam" beside "a cofferdam" is right as well.
        wider = any(part != word and part in word for part in item.lower().split()[-1:] if len(part) > 2 for word in right.lower().split())
        # So is "half a millimetre" beside "less than one millimetre".
        inside = bool(COMPARES.search(right) and AMOUNT.search(right) and AMOUNT.search(item)) and not COMPARES.search(item)
        # An amount of the same sentence is true of something, even when the question asks for something else.
        stated = bool((numbers(item) & numbers(quote)) - numbers(right))
        if item and not (same or wider or inside or stated or NOT_AN_OPTION.search(item) or contains(item, quote)):
            fair.append(item)
    if kind == "true_false":
        match = find_words(right, quote)
        if match is None:
            return None
        usable = [item for item in fair if (item.lower() in ONE) == (right.lower() in ONE)]
        if numbers(right) and COMPARES.search(quote):
            usable = []
        swap = swap and bool(usable)
        before = quote[:match.start()]
        if swap and (article := re.search(r"\b(an?)\s+$", before, re.IGNORECASE)):
            before = f"{before[:article.start()]}{'an' if usable[0][0].lower() in 'aeiou' else 'a'} "
        statement = _one_line(before + usable[0] + quote[match.end():]) if swap else shown
        statement = statement[0].upper() + statement[1:]
        if swap and contains(statement, text):
            return None
        hindi = mostly_hindi(quote)
        options = ["सही", "गलत"] if hindi else ["True", "False"]
        return Question(kind, ACCORDING[hindi] + statement, options, options[int(swap)], says, quote, passage)
    # The story of a scenario names other things than the rule that makes a second option right.
    fair = [item for item in fair if not any(
        also_stated(item, sentence if kind == "scenario" else asked, sentence) for sentence in _sentences(text)
    )]
    if len(fair) < 3:
        return None
    options = [right, *fair[:3]]
    random.Random(fingerprint(asked, right)).shuffle(options)
    return Question(kind, asked, options, right, explanation, quote, passage)


def _needs_thought(question: str, sentence: str, kind: str) -> bool:
    """Report whether a question asks for a reason, or describes a case for a rule."""
    if kind == "scenario" or len(split_sentences(question)) > 1 or ASKS_A_CASE.search(question):
        return bool(RULE.search(sentence) or REASON.search(sentence))
    return bool(ASKS_WHY.search(question) and REASON.search(sentence))


def _confirmed(job: BackgroundJob, questions: list[Question], around: list[FoundPassage]) -> list[Question]:
    """Let the model answer without knowing the marked answer, and keep only those where both agree."""
    # It reads the whole passages, because another sentence can make a wrong option right.
    passages = [item for item in around if any(question.quote and question.quote in item.text for question in questions)]
    # A very long passage may not have fitted.
    passages += [item.passage for item in questions if not any(item.passage.text in passage.text for passage in passages)]
    written = questions[0].kind == "short_answer"
    listed = "\n\n".join(
        f"Question {number}: {'True or false? ' if item.kind == 'true_false' else ''}{item.question}" + "".join(
            f"\n{place}. {option}" for place, option in enumerate([*item.options, *([] if item.kind == "true_false" else [UNDECIDED])], start=1)
        ) for number, item in enumerate(questions, start=1)
    )
    reply = ask_part(
        job, "quiz", "Answer quiz questions using only the numbered passages. Do not use anything else you know.",
        # The questions come from the document, so they are kept with it and not given as instructions.
        [*passages, FoundPassage(listed, title="Quiz questions")], WrittenChecks if written else Checks,
        "Answer every quiz question in the last passage.",
    )
    if reply is None:
        return []
    given = {item.number: item for item in reply.answers}
    kept = []
    for number, item in enumerate(questions, start=1):
        answer = given.get(number)
        if answer is None:
            continue
        if written:
            agrees = same_answer(answer.written_answer, item.right) or (
                contains(item.right, answer.written_answer) and len(answer.written_answer.split()) <= len(item.right.split()) + 3
            ) or (
                # "32 degrees" agrees with "above 32 degrees".
                contains(answer.written_answer, item.right) and same_point(answer.written_answer, item.right)
                and numbers(answer.written_answer) == numbers(item.right)
            ) or (contains(item.right, answer.written_answer) and adds_nothing(answer.written_answer, item.right, item.question))
        else:
            agrees = answer.option == item.right_index + 1
        if agrees:
            kept.append(item)
    return kept


def _code_round(job: BackgroundJob, part: list[FoundPassage], difficulty: str) -> tuple[list[Question], int]:
    reply = ask_part(
        job, "quiz", "You are a programming teacher. You give learners small pieces of code to write.", part, CodeTasks,
        f"Write 2 programming exercises of {difficulty} difficulty. In each one the learner writes a few lines of code that use something "
        "shown in the passages. Do not ask for facts, and do not mention the passages.",
    )
    offered = reply.tasks if reply else []
    kept = []
    for item in offered:
        asked = _one_line(item.program_task)
        passage = nearest_first(part, item.passage)[0]
        if len(asked) < 10 or not CODE_ANSWER.search(item.solution_code) or foreign(asked + item.solution_code, passage.text) or POINTS_AT_TEXT.search(asked) or len(stems(asked) & stems(passage.text)) < 2:
            continue
        kept.append(Question("coding", asked, [], item.solution_code.strip(), UNCHECKED_CODE, None, passage))
    return kept, len(offered) - len(kept)


def _round(
    job: BackgroundJob, part: list[FoundPassage], around: list[FoundPassage], kind: str, difficulty: str, text: str, asked: list[str],
    used: list[Used], swap: bool, old: list[str],
) -> tuple[list[Question], int]:
    """Return the questions of one request that passed every check, and how many did not."""
    if kind == "coding":
        drafts, removed = _code_round(job, part, difficulty)
    else:
        language = " Write in Hindi." if mostly_hindi(part[0].text) else ""
        if kind not in COPIED:
            # Otherwise a small model copies other true sentences of the passages as wrong answers.
            language += " Invent the wrong answers: each one must be false, and none may repeat another sentence of the passages."
        # These sentences had a question before. The old questions come from the document, so they are kept with it.
        known = [FoundPassage("\n".join(f"- {item}" for item in old[-REMEMBERED_QUESTIONS:]), title="Questions that were already asked")] if old else []
        if known:
            language += f" Do not repeat the questions in passage {len(part) + 1}."
        # A sentence alone can be misread: "a later change" of what?
        whole = [FoundPassage(item.text, title="Only to understand the passages above, not to ask about") for item in around]
        # Otherwise the model adds reasons and advice that the document does not give, and the checks drop the question.
        in_its_words = (
            " The right answer answers the question directly, in at most 12 words, and uses the words of the passage without adding a reason."
            if kind == "scenario" or difficulty == "hard" else ""
        )
        reply = ask_part(
            job, "quiz",
            "You write quiz questions for a learner. Use only the numbered passages. Every question must have exactly one right answer, "
            "must make sense without the passages, and must not mention them.",
            [*part, *known, *whole], DRAFTS.get(kind, DraftQuestions), f"{TASK[kind]} Write {len(part)} questions, one about each of the passages 1 to {len(part)}. They are {LEVEL[difficulty]}.{in_its_words}{language}",
        )
        offered = reply.questions if reply else []
        drafts = []
        for draft in offered:
            if question := check_draft(draft, kind, part, text, swap != bool(len(drafts) % 2), difficulty == "hard"):
                drafts.append(question)
        removed = len(offered) - len(drafts)
    new = []
    for question in drafts:
        earlier = [*used, *(Used(item.kind, item.quote, item.right) for item in new)]
        if is_repeat(question.question, [*asked, *(item.question for item in new)]) or _clashes(question, earlier):
            removed += 1
        else:
            new.append(question)
    if new and kind != "coding":
        confirmed = _confirmed(job, new, around)
        removed += len(new) - len(confirmed)
        new = confirmed
    return new, removed


def _clashes(question: Question, used: list[Used]) -> bool:
    """Report a question about the same fact, or one whose answer another question shows.

    A true or false statement shows its whole sentence, so nothing else may come from that sentence.
    """
    return question.quote is not None and any(
        item.quote and _one_line(item.quote).strip(" .।") == _one_line(question.quote).strip(" .।")
        and ("true_false" in (item.kind, question.kind) or contains(item.right, question.question) or same_answer(item.right, question.right) or same_point(item.right, question.right))
        for item in used
    )


def _next_is_false(kept: list[Question], number: int) -> bool:
    """Keep true and false statements in balance."""
    made = [item.right_index for item in kept if item.kind == "true_false"]
    return made.count(0) > made.count(1) or (made.count(0) == made.count(1) and bool(number % 2))


def _plain(text: str) -> str:
    return _one_line(text).strip(" .।").lower()


def _targets(passages: list[FoundPassage], used: list[Used], wanted: int) -> list[Target]:
    """Return the sentences worth asking about, new ones first and spread over the document.

    Given whole passages, a small model asks about the same few sentences again and again.
    """
    kinds: dict[str, set[str]] = {}
    for item in used:
        if item.quote:
            kinds.setdefault(_plain(item.quote), set()).add(item.kind)
    found: dict[str, Target] = {}
    for passage in passages:
        for place, sentence in enumerate(_sentences(passage.text)):
            if place == 0 and (HINDI_TITLE.search(sentence) or TITLE.search(sentence) and not HAS_VERB.search(sentence)):
                continue
            # "From 10 p.m. and ends at 7 a.m." is cut after "p.m.", and the rest is no sentence.
            if sentence[:1].islower():
                continue
            if len(sentence.split()) >= SHORTEST_FACT and len(sentence) <= LONGEST_QUOTE and GAP not in sentence and not has_code(sentence):
                found.setdefault(_plain(sentence), Target(replace(passage, text=sentence), passage, kinds.get(_plain(sentence), set())))
    targets = list(found.values())
    step = max(1, len(targets) // max(1, 2 * wanted))
    spread = [target for start in range(step) for target in targets[start::step]]
    return sorted(spread, key=lambda target: len(target.kinds))


def _next_targets(targets: list[Target], kind: str, difficulty: str) -> list[Target]:
    """Return the next sentences for a kind of question. Each one gets two chances."""
    if kind == "scenario" or (difficulty == "hard" and kind not in COPIED):
        # Reasons first: "why" is clear in one sentence, and an invented case can go wrong.
        targets = sorted(
            (item for item in targets if REASON.search(item.passage.text) or RULE.search(item.passage.text)),
            key=lambda item: not REASON.search(item.passage.text) if kind != "scenario" else False,
        )
    # A true or false statement shows its whole sentence, so it never shares one.
    free = [item for item in targets if item.tried < 2 and "true_false" not in item.kinds and not (kind == "true_false" and item.kinds)]
    free = sorted(free, key=lambda item: (item.tried, len(item.kinds)))
    # Hindi needs more tokens. Three questions with options were cut off, and then the whole reply was lost.
    few = kind not in COPIED and any(mostly_hindi(item.passage.text) for item in free[:SENTENCES_PER_ROUND])
    return free[:SENTENCES_PER_ROUND - int(few)]


def _rounds(passages: list[FoundPassage], settings: AISettings):
    """Yield passages to ask about, starting again when all were used."""
    place = 0
    while True:
        part = fitting([passages[(place + step) % len(passages)] for step in range(min(PASSAGES_PER_ROUND, len(passages)))], settings)
        if not part:
            raise jobs.JobError("The local AI text limit is too small to read a passage.")
        yield part
        place += len(part)


def _run_quiz(job: BackgroundJob) -> dict[str, Any]:
    settings, parts, text, skipped = load_document(job)
    topic_id, count = int(job.payload["topic_id"]), int(job.payload["count"])
    difficulty = str(job.payload["difficulty"])
    passages = [passage for part in parts for passage in part]
    with SessionLocal() as db:
        saved = db.scalars(select(QuizQuestion).where(
            QuizQuestion.topic_id == topic_id, QuizQuestion.user_id == job.user_id,
        )).all()
    asked = [row.question for row in saved]
    used = [Used(row.kind, row.quote, row.answer_text or row.options[row.correct_option_index]) for row in saved]
    coding = [passage for passage in passages if has_code(passage.text)]
    kinds = [kind for kind in job.payload["kinds"] if kind != "coding" or coding]
    if not kinds:
        raise jobs.JobError("This document has no code in it, so coding questions cannot be made from it.")

    need = {kind: len(range(place, count, len(kinds))) for place, kind in enumerate(kinds)}
    tries = {kind: -(-wanted // 2) + 2 if wanted else 0 for kind, wanted in need.items()}
    targets = _targets(passages, used, count)
    if "coding" not in kinds and not any(_next_targets(targets, kind, difficulty) for kind in kinds):
        raise jobs.JobError("This topic already has a question about every fact that Local AI can use in this document. Delete old questions or choose a longer document.")
    code_parts = _rounds(coding, settings) if coding else None
    started = time.monotonic()
    kept: list[Question] = []
    removed = 0
    while any(need[kind] > 0 and tries[kind] > 0 for kind in kinds) and time.monotonic() - started < QUIZ_SECONDS:
        for kind in kinds:
            if need[kind] <= 0 or tries[kind] <= 0:
                continue
            tries[kind] -= 1
            jobs.report_progress(job, len(kept), count)
            chosen: list[Target] = []
            if kind == "coding":
                part = around = next(code_parts)
            else:
                chosen = _next_targets(targets, kind, difficulty)
                part = fitting([item.passage for item in chosen], settings)
                if not part:
                    tries[kind] = 0
                    continue
                chosen = chosen[:len(part)]
                around = fitting(list({item.around.text: item.around for item in chosen}.values()), settings)
                # The sentences come first when both do not fit.
                around = fitting([*part, *around], settings)[len(part):]
            quotes = {_plain(item.text) for item in part}
            old = [row.question for row in saved if row.quote and _plain(row.quote) in quotes]
            old += [item.question for item in kept if item.quote and _plain(item.quote) in quotes]
            found, dropped = _round(job, part, around, kind, difficulty, text, asked, used, _next_is_false(kept, job.id), old)
            found = found[:need[kind]]
            need[kind] -= len(found)
            removed += dropped
            kept += found
            asked += [item.question for item in found]
            used += [Used(item.kind, item.quote, item.right) for item in found]
            for target in chosen:
                target.tried += 1
                target.kinds |= {item.kind for item in found if item.quote and _plain(item.quote) == _plain(target.passage.text)}
    if not kept:
        raise jobs.JobError("Local AI made no question that passed the checks. Try other types, or a basic quiz.")

    with SessionLocal() as db:
        jobs.hold(db, job)
        topic = db.scalar(select(LearningTopic).where(
            LearningTopic.id == topic_id, LearningTopic.user_id == job.user_id,
        ).with_for_update())
        document = db.scalar(select(KnowledgeDocument.id).where(
            KnowledgeDocument.id == int(job.payload["document_id"]), KnowledgeDocument.user_id == job.user_id,
        ).with_for_update())
        if topic is None or document is None:
            raise jobs.JobError("This topic or its document was deleted.")
        added = db.scalars(insert(QuizQuestion).values([{
            "user_id": job.user_id, "topic_id": topic.id, "kind": item.kind, "difficulty": difficulty, "question": item.question,
            "options": item.options, "correct_option_index": item.right_index, "answer_text": None if item.options else item.right,
            "explanation": item.explanation, "quote": item.quote, "page_number": item.passage.page_number,
            "section": item.passage.section, "source_document_id": document,
            "generation_method": f"local_ai:{settings.model}"[:50], "fingerprint": fingerprint(item.question, item.right),
        } for item in kept]).on_conflict_do_nothing(constraint="uq_quiz_questions_fingerprint").returning(QuizQuestion.id)).all()
        db.commit()
    return {
        "added": len(added), "asked": count, "removed": removed, "skipped": skipped,
        "no_code": "coding" in job.payload["kinds"] and not coding,
    }


jobs.HANDLERS["topic_quiz"] = jobs.JobHandler("ai", _run_quiz)
