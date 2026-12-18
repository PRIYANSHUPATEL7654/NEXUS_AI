import { useEffect, useState } from "react";

import { aiApi } from "../api/ai";
import { knowledgeApi } from "../api/modules";
import { useAiJob } from "../lib/useAiJob";
import type { DocumentDetail } from "../module-types";
import { skippedNote } from "./DocumentSummaries";
import { AiProgress } from "./AiProgress";
import { Empty, FieldError, Status, readableDate } from "./ModuleUi";
import { SourceLink, placeOf } from "./SourcePoints";

const GROUPS: [DocumentDetail["kind"], string][] = [
  ["deadline", "Deadlines"], ["tag", "Suggested tags"], ["amount", "Amounts"], ["date", "Other dates"],
  ["person", "People"], ["organisation", "Organisations"],
];

type Change = { status?: DocumentDetail["status"]; due_date?: string };

export function DetailRow({ detail, busy, onChange }: { detail: DocumentDetail; busy: boolean; onChange: (change: Change) => void }) {
  const [dueDate, setDueDate] = useState(detail.due_date ?? "");
  const needsDate = detail.kind === "deadline" && !detail.due_date;
  const suggested = detail.status === "suggested";
  return <li className="detail-row">
    <div>
      <strong>{detail.value}</strong>{detail.about && <span> {detail.about}</span>}
      {detail.kind === "deadline" && detail.due_date && <small>Due {readableDate(detail.due_date)}</small>}
      {needsDate && <small>This date is not clear. Choose the right one.</small>}
      {detail.quote && <blockquote>{detail.quote}</blockquote>}
      {detail.quote && <SourceLink documentId={detail.document_id} page={detail.page_number} quote={detail.quote}>{`Open ${placeOf(detail) || "in the document"}`}</SourceLink>}
    </div>
    <div className="action-row">
      {!suggested && <Status value="accepted"/>}
      {suggested && detail.kind === "deadline" && <label>Due date<input type="date" value={dueDate} onChange={(event) => setDueDate(event.target.value)}/></label>}
      {suggested && <button type="button" className="secondary-button" disabled={busy || (detail.kind === "deadline" && !dueDate)}
        aria-label={`Keep ${detail.value}`} onClick={() => onChange({ status: "accepted", ...(detail.kind === "deadline" && { due_date: dueDate }) })}>Keep</button>}
      <button type="button" className="danger-button" disabled={busy} aria-label={`Remove ${detail.value}`} onClick={() => onChange({ status: "dismissed" })}>Remove</button>
    </div>
  </li>;
}

type Props = { token: string; documentId: number; aiReady: boolean; onTagAdded: () => void };

export function DocumentDetails({ token, documentId, aiReady, onTagAdded }: Props) {
  const [details, setDetails] = useState<DocumentDetail[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const showError = (caught: unknown) => setError(caught instanceof Error ? caught.message : "The details could not be loaded.");

  // An accepted tag is already shown as a tag of the document.
  async function refresh() {
    const all = await knowledgeApi.details(token, documentId);
    setDetails(all.filter((detail) => detail.kind !== "tag" || detail.status === "suggested"));
  }
  useEffect(() => { refresh().catch(showError); }, [token, documentId]);

  const { job, setJob, active } = useAiJob<{ found: number; left_out?: number; skipped?: number; parts: number; parts_read: number }>(token, (finished, caught) => {
    if (caught) showError(caught);
    else if (finished?.status === "succeeded") refresh().catch(showError);
    else if (finished?.error) setError(finished.error);
  });

  async function run(action: () => Promise<unknown>) {
    setBusy(true); setError("");
    try { await action(); } catch (caught) { showError(caught); } finally { setBusy(false); }
  }

  const change = (detail: DocumentDetail, values: Change) => run(async () => {
    await knowledgeApi.updateDetail(token, detail.id, values);
    await refresh();
    if (detail.kind === "tag" && values.status === "accepted") onTagAdded();
  });

  const outcome = job?.status === "succeeded" ? job.result : null;
  return <section className="document-section" aria-labelledby="details-title">
    <div className="panel-heading"><h3 id="details-title">Key details</h3>
      {aiReady && <button type="button" className="secondary-button" disabled={busy || active} onClick={() => void run(async () => setJob(await aiApi.findDetails(token, documentId)))}>{details.length ? "Find again" : "Find details with AI"}</button>}
    </div>
    <FieldError message={error}/>
    {job && active && <AiProgress token={token} job={job} onChange={setJob} onError={showError}/>}
    {job?.status === "cancelled" && <p role="status">The search for details was stopped. Nothing was changed.</p>}
    {outcome && outcome.parts_read < outcome.parts && <p role="status">Only {outcome.parts_read} of {outcome.parts} parts of the document were read.</p>}
    {outcome && Boolean(outcome.skipped) && <p role="status">{skippedNote(outcome.skipped ?? 0)}</p>}
    {outcome && Boolean(outcome.left_out) && <p role="status">{outcome.left_out} more amounts or dates were found than can be listed here. Read the document for the rest.</p>}
    {details.length === 0 ? <Empty>{outcome ? "No details were found that the document supports." : "People, amounts, dates and deadlines found by local AI appear here for you to keep or remove."}</Empty>
      : GROUPS.map(([kind, label]) => {
        const rows = details.filter((detail) => detail.kind === kind);
        return rows.length > 0 && <div key={kind}><h4>{label}</h4><ul className="detail-list">{rows.map((detail) => <DetailRow
          key={detail.id} detail={detail} busy={busy} onChange={(values) => void change(detail, values)}/>)}</ul></div>;
      })}
    {details.length > 0 && <small>AI found these and may have missed some. Check dates and amounts against the document.</small>}
  </section>;
}
