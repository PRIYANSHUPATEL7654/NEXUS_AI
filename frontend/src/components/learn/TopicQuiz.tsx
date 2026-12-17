import { useEffect, useState, type FormEvent } from "react";

import { aiApi, type QuizOutcome } from "../../api/ai";
import { learnApi } from "../../api/modules";
import { useAction } from "../../lib/useAction";
import { useAiJob } from "../../lib/useAiJob";
import type { Difficulty, LearningTopic, QuestionKind, QuizAnswer, QuizQuestion, QuizReadyDocument, TopicResult } from "../../module-types";
import { AiProgress } from "../AiProgress";
import { skippedNote } from "../DocumentSummaries";
import { Empty, FieldError, Notice } from "../ModuleUi";
import { SourceLink, placeOf } from "../SourcePoints";

export const KINDS: [QuestionKind, string][] = [
  ["multiple_choice", "Multiple choice"], ["true_false", "True or false"], ["short_answer", "Short answer"], ["scenario", "Scenario"], ["coding", "Coding"],
];
const DIFFICULTIES: Difficulty[] = ["easy", "medium", "hard"];

/** Says how many questions were kept and why others are missing. */
export function outcomeNote({ added, asked, removed, skipped, no_code }: QuizOutcome): string {
  const notes = [`${added} of ${asked} ${asked === 1 ? "question was" : "questions were"} added.`];
  if (removed) notes.push(`${removed} ${removed === 1 ? "draft was" : "drafts were"} dropped because a check failed.`);
  if (no_code) notes.push("The document has no code, so no coding questions were made.");
  if (skipped) notes.push(skippedNote(skipped));
  return notes.join(" ");
}

type Answer = { selected_option_index: number } | { answer_text: string };
type CardProps = {
  question: QuizQuestion; number: number; busy: boolean; onAnswer: (answer: Answer) => Promise<void>; onMark: (correct: boolean) => void;
  onDelete: () => void; onExplain?: () => void;
};

function AnswerDetail({ question, answer, busy, onMark }: { question: QuizQuestion; answer: QuizAnswer; busy: boolean; onMark: (correct: boolean) => void }) {
  const coding = question.kind === "coding";
  return <div className="answer-detail">
    {answer.is_correct === null ? <Notice kind="warning">Compare your answer with this one and mark it yourself.</Notice>
      : <Notice kind={answer.is_correct ? "success" : "warning"}>{answer.is_correct ? "Correct." : "Not quite."}{answer.self_marked && " You marked this yourself."}{!answer.counts && " This was a repeat, so it does not change your score."}</Notice>}
    {answer.answer_text && <div><small>Your answer</small><pre className={coding ? "code" : undefined}>{answer.answer_text}</pre></div>}
    {answer.right_answer && <div><small>{coding ? "Sample answer" : "Answer in your document"}</small><pre className={coding ? "code" : undefined}>{answer.right_answer}</pre></div>}
    {(answer.is_correct === null || answer.self_marked) && <div className="action-row">
      <button type="button" className="small-button" disabled={busy || answer.is_correct === true} onClick={() => onMark(true)}>I was right</button>
      <button type="button" className="small-button" disabled={busy || answer.is_correct === false} onClick={() => onMark(false)}>I was wrong</button>
    </div>}
    <p>{answer.explanation}</p>
    {answer.quote && !answer.explanation.includes(answer.quote) && <blockquote>{answer.quote}</blockquote>}
    {answer.quote && answer.document_id && <SourceLink documentId={answer.document_id} page={answer.page_number} quote={answer.quote}>{`Open ${placeOf(answer) || "in the document"}`}</SourceLink>}
  </div>;
}

export function QuestionCard({ question, number, busy, onAnswer, onMark, onDelete, onExplain }: CardProps) {
  const [again, setAgain] = useState(false);
  const [text, setText] = useState("");
  const answer = again ? null : question.last_answer;
  const give = async (value: Answer) => { await onAnswer(value); setAgain(false); setText(""); };

  return <article>
    <div className="question-head">
      <div><h3>{number}. {question.question}</h3>
        <small>{KINDS.find(([kind]) => kind === question.kind)?.[1]}{question.difficulty && ` · ${question.difficulty}`} · {question.generation_method.startsWith("local_ai") ? "Written by local AI" : "Basic, without AI"}</small></div>
      <button type="button" className="icon-button danger" disabled={busy} aria-label={`Delete question ${number}`} onClick={onDelete}>×</button>
    </div>
    {question.options.length > 0 ? <div className="option-grid">{question.options.map((option, index) => <button type="button" key={index} disabled={busy || !!answer}
      className={!answer ? "" : index === answer.correct_option_index ? "correct" : index === answer.selected_option_index ? "wrong" : ""}
      onClick={() => void give({ selected_option_index: index })}>{option}</button>)}</div>
      : !answer && <form className="answer-detail" onSubmit={(event) => { event.preventDefault(); void give({ answer_text: text }); }}>
        <label><span>Your answer</span><textarea required rows={question.kind === "coding" ? 6 : 2} maxLength={4000} value={text} onChange={(event) => setText(event.target.value)}/></label>
        <button className="secondary-button" disabled={busy || !text.trim()}>Check my answer</button>
      </form>}
    {answer && <>
      <AnswerDetail question={question} answer={answer} busy={busy} onMark={onMark}/>
      <div className="action-row">
        <button type="button" className="small-button" disabled={busy} onClick={() => setAgain(true)}>Try again</button>
        {answer.is_correct === false && onExplain && <button type="button" className="small-button" disabled={busy} onClick={onExplain}>Explain my mistake</button>}
      </div>
    </>}
  </article>;
}

type Props = { token: string; topic: LearningTopic; document: QuizReadyDocument | null; aiReady: boolean; onExplain: (questionId: number) => void };

export function TopicQuiz({ token, topic, document, aiReady, onExplain }: Props) {
  const [questions, setQuestions] = useState<QuizQuestion[]>([]);
  const [result, setResult] = useState<TopicResult | null>(null);
  const [count, setCount] = useState(5);
  const [useAi, setUseAi] = useState(true);
  const [chosen, setChosen] = useState<Difficulty | null>(null);
  const [kinds, setKinds] = useState<QuestionKind[]>(["multiple_choice"]);
  const [note, setNote] = useState("");
  const { busy, error, setError, showError, run } = useAction("The quiz request failed.");
  const withAi = aiReady && useAi;
  const difficulty = chosen ?? result?.next_difficulty ?? "medium";

  async function refresh() {
    const [nextQuestions, results] = await Promise.all([learnApi.quiz(token, topic.id), learnApi.results(token, topic.goal_id)]);
    setQuestions(nextQuestions);
    setResult(results.topics.find((item) => item.topic_id === topic.id) ?? null);
  }
  useEffect(() => { refresh().catch(showError); }, [token, topic.id]);

  const { job, setJob, active } = useAiJob<QuizOutcome>(token, (finished, caught) => {
    if (caught) showError(caught);
    else if (finished?.status === "succeeded") { if (finished.result) setNote(outcomeNote(finished.result)); refresh().catch(showError); }
    else if (finished?.error) setError(finished.error);
  });

  function make(event: FormEvent) {
    event.preventDefault();
    setNote("");
    void run(async () => {
      if (withAi) { setJob(await aiApi.writeQuiz(token, topic.id, count, difficulty, kinds)); return; }
      const added = await learnApi.generateQuiz(token, topic.id, count);
      setNote(`${added.length} ${added.length === 1 ? "question was" : "questions were"} added.`);
      await refresh();
    });
  }

  const answer = (question: QuizQuestion, value: Answer) => run(async () => { await learnApi.answer(token, question.id, value); await refresh(); });
  const mark = (question: QuizQuestion, correct: boolean) => run(async () => {
    if (question.last_answer) await learnApi.markAnswer(token, question.last_answer.attempt_id, correct);
    await refresh();
  });
  function remove(question: QuizQuestion) {
    if (window.confirm("Delete this question and your answers to it? This cannot be undone.")) void run(async () => { await learnApi.deleteQuestion(token, question.id); await refresh(); });
  }
  const toggle = (kind: QuestionKind) => setKinds((current) => current.includes(kind) ? current.filter((item) => item !== kind) : [...current, kind]);

  return <div className="panel quiz-panel">
    <div className="detail-title"><h2>Quiz</h2>{result && result.answered > 0 && <b className="score-badge" aria-label={`Score ${Math.round(result.score_percent)} percent`}>{Math.round(result.score_percent)}%</b>}</div>
    {result && <p className="muted">{result.answered} answered, {result.correct} right the first time. {result.standing === "too_few" ? "Answer at least 5 questions to see how you are doing."
      : result.standing === "weak" ? "This topic needs more work." : "You are doing well."} Suggested difficulty: {result.next_difficulty}.</p>}
    {!topic.source_document_id ? <Notice kind="warning">Choose a document for this topic under Progress and settings. Quizzes use only your documents.</Notice> : <form onSubmit={make}>
      <div className="action-row">
        <label><span>Questions</span><input type="number" min="1" max="10" required value={count} onChange={(event) => setCount(Number(event.target.value))}/></label>
        {aiReady && <label><span>Made by</span><select value={useAi ? "ai" : "basic"} onChange={(event) => setUseAi(event.target.value === "ai")}><option value="ai">Local AI, checked against the document</option><option value="basic">Basic, without AI</option></select></label>}
        {withAi && <label><span>Difficulty</span><select value={difficulty} onChange={(event) => setChosen(event.target.value as Difficulty)}>{DIFFICULTIES.map((value) => <option key={value} value={value}>{value}{value === result?.next_difficulty ? " (suggested)" : ""}</option>)}</select></label>}
      </div>
      {withAi && <fieldset className="kind-row"><legend>Types</legend>{KINDS.map(([kind, label]) => <label key={kind}><input type="checkbox" checked={kinds.includes(kind)} onChange={() => toggle(kind)}/>{label}</label>)}</fieldset>}
      {!withAi && document && !document.quiz_ready && <Notice kind="warning">{document.reason}</Notice>}
      <div className="action-row"><button className="primary-button" disabled={busy || active || (withAi ? kinds.length === 0 : !document?.quiz_ready)}>Make questions</button></div>
    </form>}
    <FieldError message={error}/>
    {job && active && <AiProgress token={token} job={job} onChange={setJob} onError={showError}
      describe={(done, total) => `${done} of ${total} questions are ready. Each one is checked against your document, so this can take a few minutes.`}/>}
    {job?.status === "cancelled" && <p role="status">The quiz was stopped. Nothing was added.</p>}
    {note && <Notice kind="success">{note}</Notice>}
    {questions.length === 0 ? <Empty>No quiz questions yet.</Empty> : <div className="quiz-list">{questions.map((question, index) => <QuestionCard
      key={question.id} question={question} number={index + 1} busy={busy} onAnswer={(value) => answer(question, value)} onMark={(correct) => void mark(question, correct)}
      onDelete={() => remove(question)} onExplain={aiReady ? () => onExplain(question.id) : undefined}/>)}</div>}
    {questions.some((question) => question.generation_method.startsWith("local_ai")) && <small>AI can still get a question wrong. Open the source when an answer looks odd, and delete bad questions.</small>}
  </div>;
}
