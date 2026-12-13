import { useEffect, useState, type FormEvent } from "react";

import { aiApi, type AiStatus, type DocumentAnswer, type DocumentIndex } from "../api/ai";
import { ApiError } from "../api/client";
import { knowledgeApi } from "../api/modules";
import { useAiJob } from "../lib/useAiJob";
import type { SavedAnswer } from "../module-types";
import { AiProgress } from "./AiProgress";
import { readableDate } from "./ModuleUi";
import { SourcePoints } from "./SourcePoints";

export function DocumentAnswerView({ answer }: { answer: DocumentAnswer }) {
  if (!answer.answered) return <div className="document-answer">
    <p><strong>{answer.message}</strong></p>
    {answer.removed > 0 && <p>NEXUS hid {answer.removed} {answer.removed === 1 ? "point" : "points"} because your documents did not support {answer.removed === 1 ? "it" : "them"}.</p>}
  </div>;
  return <div className="document-answer">
    <SourcePoints points={answer.points}/>
    {answer.removed > 0 && <p>{answer.removed} more {answer.removed === 1 ? "point was" : "points were"} hidden because your documents did not support {answer.removed === 1 ? "it" : "them"}.</p>}
    <small>AI can misread a source. Check the quote before you rely on an answer.{answer.search === "words" && " Only word search was used."}</small>
  </div>;
}

export function AskDocuments({ token }: { token: string }) {
  const [status, setStatus] = useState<AiStatus | null>(null);
  const [index, setIndex] = useState<DocumentIndex | null>(null);
  const [question, setQuestion] = useState("");
  const [asked, setAsked] = useState("");
  const [saved, setSaved] = useState<SavedAnswer[]>([]);
  const [kept, setKept] = useState(false);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");

  function showError(caught: unknown) {
    setError(caught instanceof ApiError ? caught.message : "The question could not be sent.");
  }

  const { job, setJob, active } = useAiJob<DocumentAnswer>(token, (_, caught) => { if (caught) showError(caught); });

  useEffect(() => {
    let current = true;
    Promise.all([aiApi.status(token), aiApi.documents(token), knowledgeApi.answers(token)])
      .then(([nextStatus, nextIndex, answers]) => { if (current) { setStatus(nextStatus); setIndex(nextIndex); setSaved(answers); } })
      .catch((caught) => current && showError(caught));
    return () => { current = false; };
  }, [token]);

  async function ask(event: FormEvent) {
    event.preventDefault();
    const value = question.trim();
    if (value.length < 3) { setError("Write a longer question."); return; }
    setSending(true); setError(""); setJob(null); setKept(false); setAsked(value);
    try { setJob(await aiApi.askDocuments(token, value)); } catch (caught) { showError(caught); } finally { setSending(false); }
  }

  async function keep(answer: DocumentAnswer) {
    setSending(true); setError("");
    try {
      const next = await knowledgeApi.saveAnswer(token, asked, answer.points);
      setSaved((current) => [next, ...current]);
      setKept(true);
    } catch (caught) { showError(caught); } finally { setSending(false); }
  }

  async function forget(item: SavedAnswer) {
    if (!window.confirm("Delete this saved answer? This cannot be undone.")) return;
    setError("");
    try { await knowledgeApi.removeAnswer(token, item.id); setSaved((current) => current.filter((other) => other.id !== item.id)); } catch (caught) { showError(caught); }
  }

  const ready = status?.available && status.consented && index && index.passages > 0;
  return <section className="panel ask-documents" aria-labelledby="ask-documents-title">
    <div className="panel-heading"><h2 id="ask-documents-title">Ask your documents</h2></div>
    {error && <div className="notice error" role="alert">{error}</div>}
    {!status || !index ? !error && <p>Checking local AI…</p>
      : !status.available ? <p>{status.message} The search above still works without AI.</p>
      : !status.consented ? <p>Local AI needs your permission before it reads your documents. <a href="#/profile">Open your profile to allow it</a>.</p>
      : index.passages === 0 ? <p>Add a document first, then ask about it here. <a href="#/knowledge">Open Knowledge</a>.</p>
      : <form onSubmit={ask}>
        <label htmlFor="document-question">Your question</label>
        <div><input id="document-question" value={question} onChange={(event) => setQuestion(event.target.value)} maxLength={500} placeholder="For example: when does the warranty end?"/><button className="primary-button" disabled={sending || active}>{active ? "Working…" : "Ask"}</button></div>
      </form>}
    {ready && <div aria-live="polite">
      {job && active && <AiProgress token={token} job={job} onChange={setJob} onError={showError}/>}
      {job?.status === "succeeded" && (job.result ? <>
        <DocumentAnswerView answer={job.result}/>
        {job.result.answered && <button type="button" className="secondary-button" disabled={sending || kept} onClick={() => job.result && void keep(job.result)}>{kept ? "Saved" : "Save this answer"}</button>}
      </> : <p>This answer was already shown once and was not kept. Ask again to see it.</p>)}
      {job?.status === "failed" && <p>{job.error}</p>}
      {job?.status === "cancelled" && <p>The question was cancelled.</p>}
    </div>}
    {saved.length > 0 && <details className="saved-answers"><summary>Saved answers ({saved.length})</summary>{saved.map((item) => <article key={item.id} className="document-answer">
      <h3>{item.question}</h3><SourcePoints points={item.points}/>
      <div className="action-row"><small>Saved {readableDate(item.created_at)}</small><button type="button" className="danger-button" onClick={() => void forget(item)}>Delete</button></div>
    </article>)}</details>}
  </section>;
}
