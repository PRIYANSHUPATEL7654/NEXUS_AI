import { useEffect, useState } from "react";

import { aiApi } from "../api/ai";
import { knowledgeApi } from "../api/modules";
import { useAiJob } from "../lib/useAiJob";
import type { KnowledgeSummary } from "../module-types";
import { AiProgress } from "./AiProgress";
import { Empty, FieldError, Status, readableDate } from "./ModuleUi";
import { SourcePoints } from "./SourcePoints";

const messageOf = (caught: unknown) => caught instanceof Error ? caught.message : "The summary request failed.";

export function skippedNote(count: number): string {
  return `${count} ${count === 1 ? "sentence looks" : "sentences look"} written for an AI, not for you, and ${count === 1 ? "was" : "were"} skipped. Read the document to check.`;
}

export function coverageNote(details: NonNullable<KnowledgeSummary["details"]>): string {
  const notes = [];
  if (details.parts_read < details.parts) {
    notes.push(`Only ${details.parts_read} of ${details.parts} parts were read${details.last_page ? `, up to page ${details.last_page}` : ""}.`);
  }
  if (details.parts_failed > 0) notes.push(`${details.parts_failed} could not be read by the model.`);
  if (details.removed > 0) notes.push(`${details.removed} ${details.removed === 1 ? "point was" : "points were"} hidden because the document did not support ${details.removed === 1 ? "it" : "them"}.`);
  if (details.more_deadlines) notes.push(`${details.more_deadlines} more ${details.more_deadlines === 1 ? "deadline did" : "deadlines did"} not fit. Use Find details to see every deadline found.`);
  if (details.skipped) notes.push(skippedNote(details.skipped));
  return notes.join(" ");
}

export function SummaryCard({ summary, onDownload, onDelete }: { summary: KnowledgeSummary; onDownload: () => void; onDelete: () => void }) {
  const details = summary.details;
  return <article className="summary-card">
    <div><Status value={summary.summary_type}/><small>{details ? "Written by local AI" : "Basic, without AI"} · {readableDate(summary.created_at)}</small></div>
    {details ? <>
      <SourcePoints points={details.points} documentId={summary.document_id}/>
      <small>{coverageNote(details)} AI can misread a source. Check the quote before you rely on a point.</small>
    </> : <p>{summary.content}</p>}
    <div className="action-row">
      <button type="button" className="secondary-button" onClick={onDownload}>Download PDF</button>
      <button type="button" className="danger-button" onClick={onDelete}>Delete</button>
    </div>
  </article>;
}

export function DocumentSummaries({ token, documentId, aiReady }: { token: string; documentId: number; aiReady: boolean }) {
  const [summaries, setSummaries] = useState<KnowledgeSummary[]>([]);
  const [style, setStyle] = useState<KnowledgeSummary["summary_type"]>("short");
  const [useAi, setUseAi] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const showError = (caught: unknown) => setError(messageOf(caught));

  async function refresh() { setSummaries(await knowledgeApi.summaries(token, documentId)); }
  useEffect(() => { refresh().catch(showError); }, [token, documentId]);

  const { job, setJob, active } = useAiJob<{ summary_id: number }>(token, (finished, caught) => {
    if (caught) showError(caught);
    else if (finished?.status === "succeeded") refresh().catch(showError);
    else if (finished?.error) setError(finished.error);
  });

  async function run(action: () => Promise<unknown>) {
    setBusy(true); setError("");
    try { await action(); } catch (caught) { showError(caught); } finally { setBusy(false); }
  }

  const create = () => run(async () => {
    if (aiReady && useAi) setJob(await aiApi.summarise(token, documentId, style));
    else { await knowledgeApi.createSummary(token, documentId, style); await refresh(); }
  });
  const remove = (summary: KnowledgeSummary) => {
    if (window.confirm("Delete this summary? This cannot be undone.")) void run(async () => { await knowledgeApi.removeSummary(token, summary.id); await refresh(); });
  };

  return <section aria-label="Summaries">
    <div className="summary-controls">
      <label><span>Summary style</span><select value={style} onChange={(event) => setStyle(event.target.value as KnowledgeSummary["summary_type"])}>
        <option value="short">Short</option><option value="detailed">Detailed</option><option value="revision_notes">Revision notes</option><option value="key_insights">Key insights</option>
      </select></label>
      {aiReady && <label><span>Made by</span><select value={useAi ? "ai" : "basic"} onChange={(event) => setUseAi(event.target.value === "ai")}>
        <option value="ai">Local AI, with sources</option><option value="basic">Basic, without AI</option>
      </select></label>}
      <button type="button" className="primary-button" onClick={() => void create()} disabled={busy || active}>Create summary</button>
    </div>
    <FieldError message={error}/>
    {job && active && <AiProgress token={token} job={job} onChange={setJob} onError={showError}/>}
    {job?.status === "cancelled" && <p role="status">The summary was stopped. Nothing was saved.</p>}
    <div className="summary-list">{summaries.length === 0 ? <Empty>No summaries yet.</Empty> : summaries.map((summary) => <SummaryCard
      key={summary.id} summary={summary} onDelete={() => remove(summary)}
      onDownload={() => void knowledgeApi.downloadSummary(token, summary.id).catch(showError)}/>)}</div>
  </section>;
}
