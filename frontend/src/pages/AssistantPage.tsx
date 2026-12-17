import { useEffect, useRef, useState, type FormEvent } from "react";

import { aiApi, type AiStatus } from "../api/ai";
import { assistantApi, type AssistantAction, type Conversation, type ConversationSummary } from "../api/assistant";
import { useAuth } from "../auth/AuthContext";
import { AiProgress } from "../components/AiProgress";
import { AssistantMessage } from "../components/assistant/AssistantMessage";
import { MemoryPanel } from "../components/assistant/MemoryPanel";
import { Empty, FieldError, Tabs } from "../components/ModuleUi";
import { useAction } from "../lib/useAction";
import { useAiJob } from "../lib/useAiJob";

const EXAMPLES = ["Give me my daily brief", "What should I work on today and how much did I spend on food this month?", "Which topics am I weak in?", "Add a learning goal 'Learn SQL joins' by 31 January"];

function AiOff({ ai }: { ai: AiStatus | null }) {
  return <p className="muted">{!ai ? "Local AI could not be checked." : !ai.available ? ai.message : <>Local AI needs your permission first. <a href="#/profile">Open your profile to allow it</a>.</>} You can still read, search, rename and delete conversations, and manage Memory.</p>;
}

export function AssistantPage() {
  const { token } = useAuth();
  const [ai, setAi] = useState<AiStatus | null>(null);
  const [tab, setTab] = useState<"chat" | "memory">("chat");
  const [list, setList] = useState<ConversationSummary[]>([]);
  const [search, setSearch] = useState("");
  const [open, setOpen] = useState<Conversation | null>(null);
  const [message, setMessage] = useState("");
  const [title, setTitle] = useState<string | null>(null);
  const [memoryChanged, setMemoryChanged] = useState(0);
  const [actions, setActions] = useState<Record<number, AssistantAction>>({});
  const end = useRef<HTMLDivElement>(null);
  const { busy, error, showError, run } = useAction("The assistant could not be reached.");
  const { job, setJob, active } = useAiJob<unknown>(token ?? "", (finished, caught) => {
    if (caught) showError(caught);
    if (finished && open) void reopen(open.id);
  });

  const loadList = (words = search) => token ? assistantApi.conversations(token, words.trim()).then(setList) : Promise.resolve();
  const reopen = async (id: number) => {
    if (!token) return;
    const [conversation, proposals] = await Promise.all([assistantApi.read(token, id), assistantApi.actions(token, id)]);
    setActions(Object.fromEntries(proposals.map((item) => [item.id, item])));
    setOpen(conversation);
    if (conversation.messages.at(-1)?.details.memory?.saved) setMemoryChanged((count) => count + 1);
    await loadList();
  };
  useEffect(() => { if (token) { aiApi.status(token).then(setAi).catch(() => setAi(null)); void run(() => loadList("")); } }, [token]);
  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [open?.messages.length, active]);

  if (!token) return null;
  const ready = Boolean(ai?.available && ai.consented);

  const send = (text: string) => void run(async () => {
    const conversation = open ?? await assistantApi.create(token);
    setMessage("");
    setJob(await assistantApi.send(token, conversation.id, text));
    await reopen(conversation.id);
  });
  const rename = (event: FormEvent) => {
    event.preventDefault();
    if (open && title !== null) void run(async () => { setOpen(await assistantApi.rename(token, open.id, title)); setTitle(null); await loadList(); });
  };
  const remove = () => {
    if (open && window.confirm(`Delete the conversation “${open.title}” and all its messages? Memory entries stay.`)) {
      void run(async () => { await assistantApi.remove(token, open.id); setOpen(null); setJob(null); await loadList(); });
    }
  };
  const questions = open?.messages.filter((item) => item.role === "user") ?? [];

  return <section className="assistant-page">
    <header className="page-heading compact"><div><p className="eyebrow">NEXUS INTELLIGENCE</p><h1>Assistant</h1>
      <p>Ask across your documents, money, work and learning. Answers come from your records. Changes to projects, tasks and goals happen only after you approve them.</p></div></header>
    <Tabs tabs={[["chat", "Conversations"], ["memory", "Memory"]]} selected={tab} onSelect={setTab}/>
    <FieldError message={error}/>
    {tab === "memory" ? <MemoryPanel token={token} refresh={memoryChanged}/> : <div className="assistant-layout">
      <aside className="panel conversation-list">
        <button type="button" className="primary-button" disabled={active} onClick={() => { setOpen(null); setJob(null); setTitle(null); }}>New conversation</button>
        <form role="search" onSubmit={(event) => { event.preventDefault(); void run(() => loadList()); }}>
          <label htmlFor="conversation-search">Search conversations</label>
          <div><input id="conversation-search" type="search" maxLength={100} value={search} onChange={(event) => setSearch(event.target.value)}/><button className="secondary-button" disabled={busy}>Search</button></div>
        </form>
        {list.length ? <ul>{list.map((item) => <li key={item.id}>
          <button type="button" className={open?.id === item.id ? "conversation-link selected" : "conversation-link"} aria-current={open?.id === item.id || undefined}
            disabled={active} onClick={() => void run(async () => { setJob(null); setTitle(null); await reopen(item.id); })}>
            <span>{item.title}</span>{item.match && <small>{item.match}</small>}
          </button></li>)}</ul> : <Empty>{search.trim() ? "No conversation contains these words." : "No conversations yet."}</Empty>}
      </aside>
      <div className="panel chat-panel">
        {open && <div className="chat-heading">
          {title === null ? <><h2>{open.title}</h2><span className="action-row">
            <button type="button" className="secondary-button" onClick={() => setTitle(open.title)}>Rename</button>
            <button type="button" className="danger-button" disabled={active} onClick={remove}>Delete</button></span></>
            : <form onSubmit={rename}><label className="sr-only" htmlFor="conversation-title">Conversation title</label>
              <input id="conversation-title" required maxLength={120} value={title} onChange={(event) => setTitle(event.target.value)}/>
              <button className="primary-button" disabled={busy}>Save</button><button type="button" className="secondary-button" onClick={() => setTitle(null)}>Cancel</button></form>}
        </div>}
        <div className="chat-turns" aria-live="polite">
          {open?.messages.length ? open.messages.map((item) => <AssistantMessage key={item.id} message={item} token={token}
            action={item.details.result?.action_id ? actions[item.details.result.action_id] : undefined}
            onDecided={(decided) => setActions((current) => ({ ...current, [decided.id]: decided }))}
            previous={item.role === "assistant" ? questions.filter((question) => question.id < item.id).at(-1)?.content : undefined}/>)
            : <div className="chat-empty"><p>Start with a question, or try one of these.</p>
              <div className="action-row">{EXAMPLES.map((text) => <button type="button" className="secondary-button" key={text} disabled={!ready || busy || active} onClick={() => send(text)}>{text}</button>)}</div></div>}
          {job && active && <AiProgress token={token} job={job} onChange={(next) => { setJob(next); if (open) void reopen(open.id); }} onError={showError}
            describe={(done) => done ? "Answering from your records on this computer." : "Understanding your message on this computer."}/>}
          {job?.status === "failed" && <p role="alert">{job.error} Your message is kept; you can ask again.</p>}
          <div ref={end}/>
        </div>
        {ready ? <form className="chat-composer" onSubmit={(event) => { event.preventDefault(); send(message); }}>
          <label className="sr-only" htmlFor="assistant-message">Your message</label>
          <textarea id="assistant-message" rows={2} required maxLength={1000} value={message} placeholder="Ask about your records, or write “Remember that …”"
            onChange={(event) => setMessage(event.target.value)}
            onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey && message.trim() && !active) { event.preventDefault(); send(message); } }}/>
          <button className="primary-button" disabled={busy || active || !message.trim()}>{active ? "Working…" : "Send"}</button>
        </form> : <AiOff ai={ai}/>}
        <p className="muted chat-label">Local AI only chooses which part of NEXUS answers, reads follow-ups with the earlier turns, and names what a change is about. Numbers, dates and lists come from your records. General answers are labelled and can be wrong.</p>
      </div>
    </div>}
  </section>;
}
