import { useEffect, useState, type FormEvent } from "react";

import { aiApi, type AiStatus, type PlanOutcome } from "../../api/ai";
import { knowledgeApi } from "../../api/modules";
import { useAction } from "../../lib/useAction";
import { useAiJob } from "../../lib/useAiJob";
import type { KnowledgeDocument, WorkProject } from "../../module-types";
import { AiProgress } from "../AiProgress";
import { FieldError } from "../ModuleUi";

const describe = (done: number, total: number) => done === 0 ? "Finding the deliverables, milestones and risks on this computer."
  : `Planning the tasks of milestone ${Math.min(done, total - 1)} of ${total - 1} on this computer.`;

export function AiNotice({ ai }: { ai: AiStatus | null }) {
  return !ai ? <p>Local AI could not be checked. Everything else in Work works without it.</p>
    : !ai.available ? <p>{ai.message} Everything else in Work works without it.</p>
    : <p>Local AI needs your permission before it reads your work. <a href="#/profile">Open your profile to allow it</a>.</p>;
}

/** Asks local AI for a plan from a goal or a saved document. The result is a draft that the owner reviews. */
export function PlanWithAi({ token, ai, projects, minutesPerDay, onPlan }: {
  token: string; ai: AiStatus | null; projects: WorkProject[]; minutesPerDay: number; onPlan: (planId: number) => void;
}) {
  const [source, setSource] = useState<"goal" | "document">("goal");
  const [objective, setObjective] = useState("");
  const [documents, setDocuments] = useState<KnowledgeDocument[]>([]);
  const [documentId, setDocumentId] = useState("");
  const [projectId, setProjectId] = useState("");
  const [target, setTarget] = useState("");
  const { busy, error, showError, run } = useAction("The plan could not be requested.");
  const { job, setJob, active } = useAiJob<PlanOutcome>(token, (done, caught) => {
    if (caught) showError(caught);
    else if (done?.status === "succeeded" && done.result) onPlan(done.result.plan_id);
  });
  const ready = !!ai?.available && ai.consented;

  useEffect(() => { if (ready) knowledgeApi.list(token).then(setDocuments).catch(showError); }, [token, ready]);

  function plan(event: FormEvent) {
    event.preventDefault();
    void run(async () => {
      setJob(null);
      setJob(await aiApi.planWork(token, {
        ...(source === "goal" ? { objective } : { document_id: Number(documentId) }),
        project_id: projectId ? Number(projectId) : null, target_date: target || null, minutes_per_day: minutesPerDay,
      }));
    });
  }

  return <section className="panel"><div className="panel-heading"><div><p className="eyebrow">LOCAL AI</p><h2>Plan with AI</h2></div></div>
    <FieldError message={error}/>
    {!ready ? <AiNotice ai={ai}/> : <form className="module-form" onSubmit={plan}>
      <div className="segmented" role="radiogroup" aria-label="Plan from">
        <label><input type="radio" checked={source === "goal"} onChange={() => setSource("goal")}/> A goal</label>
        <label><input type="radio" checked={source === "document"} onChange={() => setSource("document")}/> A saved document</label>
      </div>
      {source === "goal"
        ? <label><span>What do you want to achieve?</span><textarea required minLength={10} maxLength={2000} rows={3} placeholder="Create a complete development plan for my portfolio website" value={objective} onChange={(event) => setObjective(event.target.value)}/></label>
        : <label><span>Proposal, requirements, meeting notes or brief from Knowledge</span><select required value={documentId} onChange={(event) => setDocumentId(event.target.value)}><option value="">Choose a document</option>{documents.map((item) => <option key={item.id} value={item.id}>{item.title}</option>)}</select></label>}
      <div className="form-grid two">
        <label><span>Add the tasks to</span><select value={projectId} onChange={(event) => setProjectId(event.target.value)}><option value="">A new project, after approval</option>{projects.map((item) => <option key={item.id} value={item.id}>{item.title}</option>)}</select></label>
        <label><span>Target date (optional)</span><input type="date" value={target} onChange={(event) => setTarget(event.target.value)}/></label>
      </div>
      <button className="primary-button" disabled={busy || active}>{active ? "Planning…" : "Make a draft plan"}</button>
      <p className="muted">AI proposes milestones, tasks, estimates and which task needs which. NEXUS checks them, recommends dates at {Math.round(minutesPerDay / 6) / 10} hours a work day, and saves a draft. Nothing becomes a task until you approve it.{source === "document" && " A date counts only when the sentence it comes from is in the document."}</p>
      <div aria-live="polite">
        {job && active && <AiProgress token={token} job={job} onChange={setJob} onError={showError} describe={describe}/>}
        {job?.status === "failed" && <p>{job.error}</p>}
        {job?.status === "cancelled" && <p>The plan was cancelled.</p>}
      </div>
    </form>}
  </section>;
}
