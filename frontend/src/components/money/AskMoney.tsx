import { useState, type FormEvent } from "react";

import { aiApi, type AiStatus, type MoneyAnswer } from "../../api/ai";
import { useAction } from "../../lib/useAction";
import { useAiJob } from "../../lib/useAiJob";
import { AiProgress } from "../AiProgress";
import { FieldError } from "../ModuleUi";

const EXAMPLES = ["Why did I spend more this month?", "Am I likely to exceed my food budget?", "How much can I save each month?", "पिछले महीने खाने पर कितना खर्च हुआ?"];
const progress = (done: number) => done === 0 ? "Understanding the question on this computer." : "Writing the explanation on this computer.";

export function MoneyAnswerView({ answer }: { answer: MoneyAnswer }) {
  return <div className="money-answer document-answer">
    <h3>{answer.title}</h3>
    {answer.explanation.map((sentence) => <p key={sentence}>{sentence}</p>)}
    <ul>{answer.lines.map((line) => <li key={line}>{line}</li>)}</ul>
    {answer.answered && <small>NEXUS calculated every amount in this list from your records.{answer.explanation.length > 0 && " Local AI wrote the sentences above it and can be wrong."}{answer.removed > 0 && ` ${answer.removed} more ${answer.removed === 1 ? "sentence was" : "sentences were"} hidden because the results did not support ${answer.removed === 1 ? "it" : "them"}.`}</small>}
  </div>;
}

export function AskMoney({ token, currency, ai }: { token: string; currency: string; ai: AiStatus | null }) {
  const [question, setQuestion] = useState("");
  const { busy, error, showError, run } = useAction("The question could not be sent.");
  const { job, setJob, active } = useAiJob<MoneyAnswer>(token, (_, caught) => { if (caught) showError(caught); });
  const ask = (text: string) => void run(async () => { setJob(null); setJob(await aiApi.askMoney(token, text, currency)); });
  function explain() {
    const today = new Date();
    void run(async () => { setJob(null); setJob(await aiApi.explainMonth(token, today.getFullYear(), today.getMonth() + 1, currency)); });
  }
  const waiting = busy || active;

  return <section className="panel ask-documents"><div className="panel-heading"><h2>Ask about your money</h2></div>
    <FieldError message={error}/>
    {!ai ? <p>Local AI could not be checked. Everything else in Money works without it.</p>
      : !ai.available ? <p>{ai.message} Everything else in Money works without it.</p>
      : !ai.consented ? <p>Local AI needs your permission before it reads your money records. <a href="#/profile">Open your profile to allow it</a>.</p>
      : <>
        <form onSubmit={(event: FormEvent) => { event.preventDefault(); ask(question); }}>
          <label htmlFor="money-question">Your question, in English or Hindi</label>
          <div><input id="money-question" required minLength={3} maxLength={300} value={question} onChange={(event) => setQuestion(event.target.value)}/><button className="primary-button" disabled={waiting}>{active ? "Working…" : "Ask"}</button></div>
        </form>
        <div className="action-row"><button type="button" className="secondary-button" disabled={waiting} onClick={explain}>Explain this month</button>
          {EXAMPLES.map((text) => <button type="button" className="secondary-button" key={text} disabled={waiting} onClick={() => { setQuestion(text); ask(text); }}>{text}</button>)}</div>
        <p className="muted">Answers use records in {currency} only. NEXUS gives no investment, loan or tax advice.</p>
        <div aria-live="polite">
          {job && active && <AiProgress token={token} job={job} onChange={setJob} onError={showError} describe={progress}/>}
          {job?.status === "succeeded" && job.result && <MoneyAnswerView answer={job.result}/>}
          {job?.status === "failed" && <p>{job.error}</p>}
          {job?.status === "cancelled" && <p>The question was cancelled.</p>}
        </div>
      </>}
  </section>;
}
