import { useEffect, useRef, useState } from "react";

import type { WorkDraft, WorkPlanDetail } from "../../module-types";
import { Empty, Notice, Status, minuteRange, minutes, readableDate } from "../ModuleUi";

const SOURCES = { document: "Read from a document by rules", ai_goal: "Planned by local AI from a goal", ai_document: "Planned by local AI from a document", ai_steps: "Steps proposed by local AI" };

function DraftEditor({ draft, needs, onSave, onDelete }: {
  draft: WorkDraft; needs: string[]; onSave: (id: number, payload: unknown) => Promise<void>; onDelete: (id: number) => Promise<void>;
}) {
  const [title, setTitle] = useState(draft.title);
  const [description, setDescription] = useState(draft.description || "");
  const [priority, setPriority] = useState(draft.priority);
  const [dueDate, setDueDate] = useState(draft.due_date || "");
  const [low, setLow] = useState(draft.estimated_minutes_low);
  const [high, setHigh] = useState(draft.estimated_minutes_high);
  const dateNote = draft.due_date_source === "document" ? "Date from the document" : draft.due_date_source === "schedule" ? "Date recommended by NEXUS" : draft.source_location;

  return <article className="draft-card">
    <div className="draft-head"><div><strong>{draft.title}</strong><small>{[dateNote, needs.length > 0 && `After: ${needs.join(", ")}`].filter(Boolean).join(" · ")}</small></div></div>
    {draft.source_quote && <blockquote className="source-quote">“{draft.source_quote}”</blockquote>}
    {draft.warnings.map((warning) => <Notice kind="warning" key={warning}>{warning}</Notice>)}
    <div className="editable-grid">
      <label><span>Task title</span><input value={title} onChange={(event) => setTitle(event.target.value)}/></label>
      <label><span>Due date</span><input type="date" value={dueDate} onChange={(event) => setDueDate(event.target.value)}/></label>
      <label><span>Priority, 5 is highest</span><input type="number" min="1" max="5" value={priority} onChange={(event) => setPriority(Number(event.target.value))}/></label>
      <label><span>Low estimate (min)</span><input type="number" min="1" value={low} onChange={(event) => setLow(Number(event.target.value))}/></label>
      <label><span>High estimate (min)</span><input type="number" min="1" value={high} onChange={(event) => setHigh(Number(event.target.value))}/></label>
    </div>
    <label><span>Description</span><textarea rows={2} value={description} onChange={(event) => setDescription(event.target.value)}/></label>
    <div className="action-row">
      <button className="secondary-button" onClick={() => void onSave(draft.id, { title, description: description || null, priority, due_date: dueDate || null, estimated_minutes_low: low, estimated_minutes_high: high })}>Save draft</button>
      <button className="danger-button" onClick={() => void onDelete(draft.id)}>Remove draft</button>
    </div>
  </article>;
}

/** Shows a draft plan grouped by milestone. Approving creates the tasks; nothing else does. */
export function PlanReview({ plan, onSave, onDelete, onApprove, onCancel, onClose }: {
  plan: WorkPlanDetail; onSave: (id: number, payload: unknown) => Promise<void>; onDelete: (id: number) => Promise<void>;
  onApprove: () => void; onCancel: () => void; onClose: () => void;
}) {
  const byPosition = new Map(plan.drafts.map((draft) => [draft.position, draft.title]));
  const groups: [string, WorkDraft[]][] = [];
  for (const draft of plan.drafts) {
    const name = draft.milestone || "";
    const last = groups[groups.length - 1];
    if (last && last[0] === name) last[1].push(draft); else groups.push([name, [draft]]);
  }
  const waiting = plan.status === "awaiting_review";
  const DELIVERABLE = "Deliverable: ";
  const deliverables = plan.assumptions.filter((item) => item.startsWith(DELIVERABLE)).map((item) => item.slice(DELIVERABLE.length));
  const panel = useRef<HTMLElement>(null);
  useEffect(() => { panel.current?.scrollIntoView?.({ block: "start" }); }, [plan.id]);

  return <section className="panel review-panel" ref={panel}>
    <div className="detail-title"><div><p className="eyebrow">PLAN REVIEW</p><h2>{plan.proposed_project_title}</h2></div><div className="action-row"><Status value={plan.status}/><button className="icon-button" aria-label="Close the plan" onClick={onClose}>×</button></div></div>
    <div className="meta-row"><span>{SOURCES[plan.source]}</span><span>{minuteRange(plan.estimated_minutes_low, plan.estimated_minutes_high)}</span><span>{plan.drafts.length} proposed tasks</span><span>{readableDate(plan.created_at)}</span></div>
    {plan.objective && <p><strong>Goal:</strong> {plan.objective}</p>}
    {plan.assumptions.filter((item) => !item.startsWith(DELIVERABLE)).map((item) => <Notice key={item}>{item}</Notice>)}
    {plan.warnings.map((item) => <Notice kind="warning" key={item}>{item}</Notice>)}
    {deliverables.length > 0 && <div><h3>Deliverables</h3><ul className="plain-list">{deliverables.map((item) => <li key={item}>{item}</li>)}</ul></div>}
    {plan.risks.length > 0 && <div><h3>Risks named by AI</h3><ul className="plain-list">{plan.risks.map((item) => <li key={item}>{item}</li>)}</ul></div>}
    {plan.drafts.length === 0 ? <Empty>No task drafts remain.</Empty> : groups.map(([name, drafts]) => <div key={`${name}-${drafts[0].id}`} className="milestone-group">
      {name && <h3>{name}</h3>}
      <div className="draft-list">{waiting
        ? drafts.map((draft) => <DraftEditor key={draft.id} draft={draft} needs={draft.depends_on.map((place) => byPosition.get(place)).filter((title): title is string => !!title)} onSave={onSave} onDelete={onDelete}/>)
        : drafts.map((draft) => <article className="draft-card" key={draft.id}><strong>{draft.title}</strong><small>{readableDate(draft.due_date)} · {minuteRange(draft.estimated_minutes_low, draft.estimated_minutes_high)}</small></article>)}</div>
    </div>)}
    {waiting && <div className="action-row">
      <button className="primary-button" disabled={!plan.drafts.length} onClick={onApprove}>{plan.source === "ai_steps" ? "Approve and add the steps as subtasks" : "Approve and create tasks"}</button>
      <button className="danger-button" onClick={onCancel}>Cancel plan</button>
    </div>}
  </section>;
}
