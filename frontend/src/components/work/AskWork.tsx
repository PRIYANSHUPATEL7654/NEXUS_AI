import { useState, type FormEvent } from "react";

import { aiApi, type AiStatus, type WorkAnswer } from "../../api/ai";
import { useAction } from "../../lib/useAction";
import { useAiJob } from "../../lib/useAiJob";
import { AiProgress } from "../AiProgress";
import { FieldError } from "../ModuleUi";
import { AiNotice } from "./PlanWithAi";

const EXAMPLES = ["What should I work on today?", "Which tasks are at risk?", "What is blocking my progress?", "How did my week go?", "Are my estimates accurate?"];

export function AskWork({ token, ai, minutesPerDay }: { token: string; ai: AiStatus | null; minutesPerDay: number }) {
  const [question, setQuestion] = useState("");
  const { busy, error, showError, run } = useAction("The question could not be sent.");
  const { job, setJob, active } = useAiJob<WorkAnswer>(token, (_, caught) => { if (caught) showError(caught); });
  const ask = (text: string) => void run(async () => { setJob(null); setJob(await aiApi.askWork(token, text, minutesPerDay)); });
  const waiting = busy || active;

  return <section className="panel ask-documents"><div className="panel-heading"><h2>Ask about your work</h2></div>
    <FieldError message={error}/>
    {!ai?.available || !ai.consented ? <AiNotice ai={ai}/> : <>
      <form onSubmit={(event: FormEvent) => { event.preventDefault(); ask(question); }}>
        <label htmlFor="work-question">Your question</label>
        <div><input id="work-question" required minLength={3} maxLength={500} value={question} onChange={(event) => setQuestion(event.target.value)}/><button className="primary-button" disabled={waiting}>{active ? "Working…" : "Ask"}</button></div>
      </form>
      <div className="action-row">{EXAMPLES.map((text) => <button type="button" className="secondary-button" key={text} disabled={waiting} onClick={() => { setQuestion(text); ask(text); }}>{text}</button>)}</div>
      <p className="muted">Local AI only chooses which list answers your question. NEXUS makes the list from your tasks. Questions change nothing: to plan or split work, use Plan with AI or a task's Split button.</p>
      <div aria-live="polite">
        {job && active && <AiProgress token={token} job={job} onChange={setJob} onError={showError} describe={() => "Understanding the question on this computer."}/>}
        {job?.status === "succeeded" && job.result && <div className="document-answer"><h3>{job.result.title}</h3><ul>{job.result.lines.map((line) => <li key={line}>{line}</li>)}</ul></div>}
        {job?.status === "failed" && <p>{job.error}</p>}
        {job?.status === "cancelled" && <p>The question was cancelled.</p>}
      </div>
    </>}
  </section>;
}
