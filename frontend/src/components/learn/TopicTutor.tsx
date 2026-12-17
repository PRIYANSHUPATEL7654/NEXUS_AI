import { useEffect, useState, type FormEvent } from "react";

import { aiApi, type TutorRequest } from "../../api/ai";
import { learnApi } from "../../api/modules";
import { useAction } from "../../lib/useAction";
import { useAiJob } from "../../lib/useAiJob";
import type { LearningTopic, TutorAction, TutorMessage } from "../../module-types";
import { AiProgress } from "../AiProgress";
import { skippedNote } from "../DocumentSummaries";
import { Empty, FieldError } from "../ModuleUi";
import { SourcePoints } from "../SourcePoints";

const BUTTONS: [TutorAction, string][] = [
  ["explain_simple", "Explain simply"], ["explain_technical", "Explain technically"], ["example", "Give an example"], ["exercise", "Give an exercise"],
];

export function MessageView({ message }: { message: TutorMessage }) {
  const details = message.details;
  if (message.role === "learner" || !details) return <article className={message.role}><p>{message.content}</p></article>;
  const own = details.general ?? details.exercise;
  return <article className="tutor">
    {details.not_in_documents && <p>Your documents do not answer this.</p>}
    {details.points.length > 0 && <><strong>From your documents</strong><SourcePoints points={details.points}/></>}
    {own && <div className="unchecked"><strong>{details.label}</strong><p>{own}</p>
      {details.sample_answer && <details className="sample-answer"><summary>Show a sample answer</summary><pre>{details.sample_answer}</pre></details>}
    </div>}
    {!own && !details.points.length && !details.not_in_documents && <p>{message.content}</p>}
    {details.skipped > 0 && <small>{skippedNote(details.skipped)}</small>}
  </article>;
}

type Props = { token: string; topic: LearningTopic; aiReady: boolean; mistake: { questionId: number } | null };

/** A conversation about one topic. Each new mistake object asks the tutor to explain that question. */
export function TopicTutor({ token, topic, aiReady, mistake }: Props) {
  const [messages, setMessages] = useState<TutorMessage[]>([]);
  const [question, setQuestion] = useState("");
  const { busy, error, setError, showError, run } = useAction("The tutor could not be reached.");

  async function refresh() { setMessages(await learnApi.messages(token, topic.id)); }
  useEffect(() => { refresh().catch(showError); }, [token, topic.id]);

  const { job, setJob, active } = useAiJob<{ message_id: number }>(token, (finished, caught) => {
    if (caught) showError(caught);
    else if (finished?.status === "succeeded") { setQuestion(""); refresh().catch(showError); }
    else if (finished?.error) setError(finished.error);
  });
  const ask = (request: TutorRequest) => run(async () => setJob(await aiApi.askTutor(token, topic.id, request)));
  useEffect(() => { if (mistake) void ask({ action: "explain_mistake", question_id: mistake.questionId }); }, [mistake]);

  function send(event: FormEvent) {
    event.preventDefault();
    void ask({ action: "ask", message: question });
  }
  function clear() {
    if (window.confirm("Delete this conversation? This cannot be undone.")) void run(async () => { await learnApi.deleteMessages(token, topic.id); await refresh(); });
  }

  return <div className="panel">
    <div className="detail-title"><h2>Tutor</h2>{messages.length > 0 && <button type="button" className="danger-button" disabled={busy || active} onClick={clear}>Delete conversation</button>}</div>
    {aiReady && <p className="muted">{topic.source_document_id ? "The tutor looks in the document of this topic first." : "The tutor looks in all your documents first."} Anything it adds from general knowledge is marked.</p>}
    {messages.length === 0 ? <Empty>{aiReady ? "Choose a button or ask a question." : "Conversations with the tutor appear here."}</Empty>
      : <div className="conversation">{messages.map((message) => <MessageView key={message.id} message={message}/>)}</div>}
    <FieldError message={error}/>
    {job && active && <AiProgress token={token} job={job} onChange={setJob} onError={showError}
      describe={(done) => done === 0 ? "Looking in your documents…" : "Writing the reply. This can take a minute."}/>}
    {job?.status === "cancelled" && <p role="status">The tutor was stopped. Nothing was saved.</p>}
    {aiReady && <>
      <div className="action-row">{BUTTONS.map(([action, label]) => <button type="button" key={action} className="secondary-button" disabled={busy || active} onClick={() => void ask({ action })}>{label}</button>)}</div>
      <form className="summary-controls" onSubmit={send}>
        <label><span>Your question</span><input required minLength={3} maxLength={1000} value={question} onChange={(event) => setQuestion(event.target.value)} placeholder="Ask about this topic"/></label>
        <button className="primary-button" disabled={busy || active}>Ask</button>
      </form>
    </>}
  </div>;
}
