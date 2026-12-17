import { useEffect, useState, type FormEvent } from "react";

import { aiApi } from "../../api/ai";
import { learnApi } from "../../api/modules";
import { localDateString, parseDate } from "../../lib/dates";
import { useAction } from "../../lib/useAction";
import { useAiJob } from "../../lib/useAiJob";
import type { LearningTopic, PlanChange, PlanRequest, PlannedSession, StudyPlan, StudySession, SuggestedTopic } from "../../module-types";
import { AiProgress } from "../AiProgress";
import { Busy, Empty, FieldError, Notice, Status, minutes, readableDate } from "../ModuleUi";
import { SourceLink } from "../SourcePoints";

const DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const DAY_MILLISECONDS = 86_400_000;

/** Splits sessions into weeks counted from the first day of the plan. */
export function byWeek<Session extends PlannedSession>(sessions: Session[], start: string): { week: number; sessions: Session[] }[] {
  const weeks = new Map<number, Session[]>();
  for (const session of sessions) {
    const days = Math.round((parseDate(session.day).getTime() - parseDate(start).getTime()) / DAY_MILLISECONDS);
    const week = Math.floor(days / 7) + 1;
    weeks.set(week, [...(weeks.get(week) ?? []), session]);
  }
  return [...weeks].map(([week, items]) => ({ week, sessions: items }));
}

const dayLabel = (day: string) => parseDate(day).toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" });

export function Calendar({ sessions, start, today, busy, onChange }: {
  sessions: (PlannedSession | StudySession)[]; start: string; today?: string; busy?: boolean; onChange?: (session: StudySession, status: StudySession["status"]) => void;
}) {
  return <>{byWeek(sessions, start).map(({ week, sessions: items }, index) => {
    const done = items.filter((item) => "status" in item && item.status === "done").length;
    const current = today ? items[0].day <= today && items[items.length - 1].day >= today : index === 0;
    return <details className="plan-week" key={week} open={current}>
      <summary>Week {week}{onChange && ` · ${done} of ${items.length} done`}</summary>
      <ul>{items.map((item, place) => {
        const saved = "status" in item ? item : null;
        return <li key={saved?.id ?? place} className={`${saved && saved.status !== "planned" ? "done" : ""}${item.day === today ? " today" : ""}`}>
          <time dateTime={item.day}>{dayLabel(item.day)}</time>
          <span>{item.title} <small>{item.minutes} min</small></span>
          {saved && onChange && <div>{saved.status === "planned" ? <>
            <button type="button" className="small-button" disabled={busy} aria-label={`Done: ${item.title}, ${dayLabel(item.day)}`} onClick={() => onChange(saved, "done")}>Done</button>
            <button type="button" className="small-button" disabled={busy} aria-label={`Skip: ${item.title}, ${dayLabel(item.day)}`} onClick={() => onChange(saved, "skipped")}>Skip</button>
          </> : <><Status value={saved.status}/><button type="button" className="small-button" disabled={busy} aria-label={`Undo: ${item.title}, ${dayLabel(item.day)}`} onClick={() => onChange(saved, "planned")}>Undo</button></>}</div>}
        </li>;
      })}</ul>
    </details>;
  })}</>;
}

function PlanMaker({ token, goalId, topics, aiReady, onCreated }: {
  token: string; goalId: number; topics: LearningTopic[]; aiReady: boolean; onCreated: () => Promise<void>;
}) {
  const [wish, setWish] = useState("");
  const [rows, setRows] = useState<SuggestedTopic[]>([]);
  const [suggested, setSuggested] = useState(false);
  const [newTitle, setNewTitle] = useState("");
  const [start, setStart] = useState(() => localDateString());
  const [days, setDays] = useState(30);
  const [weekdays, setWeekdays] = useState([0, 1, 2, 3, 4]);
  const [daily, setDaily] = useState(60);
  const [shown, setShown] = useState<{ request: PlanRequest; sessions: PlannedSession[] } | null>(null);
  const { busy, error, setError, showError, run } = useAction("The plan could not be made.");

  const { job, setJob, active } = useAiJob<{ topics: SuggestedTopic[]; label: string }>(token, (finished, caught) => {
    if (caught) showError(caught);
    else if (finished?.status === "succeeded" && finished.result) { setRows(finished.result.topics); setSuggested(true); setShown(null); }
    else if (finished?.error) setError(finished.error);
  });

  // A shown calendar belongs to the values it was made from.
  function edit(change: () => void) { setShown(null); change(); }
  const move = (place: number, step: number) => edit(() => setRows((current) => {
    const next = [...current];
    [next[place], next[place + step]] = [next[place + step], next[place]];
    return next;
  }));
  function addTopic(event: FormEvent) {
    event.preventDefault();
    const title = newTitle.trim();
    if (title.length < 2) return;
    edit(() => { setRows((current) => [...current, { topic_id: null, title, description: null, document: null }]); setNewTitle(""); });
  }
  const useMine = () => edit(() => setRows((current) => [...current, ...topics
    .filter((topic) => topic.status !== "mastered" && !current.some((row) => row.topic_id === topic.id))
    .map((topic) => ({ topic_id: topic.id, title: topic.title, description: topic.description, document: null }))]));

  function preview(event: FormEvent) {
    event.preventDefault();
    const request: PlanRequest = {
      topics: rows.map((row) => row.topic_id ? { topic_id: row.topic_id } : { title: row.title, description: row.description, document_id: row.document?.id ?? null }),
      start_date: start, days, weekdays, minutes_per_day: daily,
    };
    void run(async () => setShown({ request, sessions: await learnApi.previewPlan(token, goalId, request) }));
  }

  return <div className="panel">
    <div className="panel-heading"><h2>Make a study plan</h2></div>
    {aiReady && <form className="summary-controls" onSubmit={(event) => { event.preventDefault(); void run(async () => setJob(await aiApi.suggestPlan(token, goalId, wish, days))); }}>
      <label><span>What do you want to learn?</span><input required minLength={3} maxLength={300} value={wish} onChange={(event) => setWish(event.target.value)} placeholder="Machine learning, from beginner to intermediate"/></label>
      <button className="secondary-button" disabled={busy || active || !days}>Suggest topics for {days} days</button>
    </form>}
    {job && active && <AiProgress token={token} job={job} onChange={setJob} onError={showError}/>}
    {job?.status === "cancelled" && <p role="status">The suggestion was stopped.</p>}
    {suggested && rows.length > 0 && <Notice kind="warning"><strong>General knowledge, not checked.</strong> Local AI suggested these topics. Change the list before you use it.</Notice>}
    {rows.length === 0 ? <Empty>Add the topics you want to learn, in order. Nexus makes the calendar.</Empty> : <ol className="plan-topics">{rows.map((row, place) => <li key={place}>
      <b>{place + 1}</b>
      <div>{row.topic_id ? <strong>{row.title}</strong> : <input aria-label={`Topic ${place + 1}`} minLength={2} maxLength={200} value={row.title}
        onChange={(event) => edit(() => setRows((current) => current.map((item, index) => index === place ? { ...item, title: event.target.value } : item)))}/>}
        {row.topic_id ? <small>You already have this topic.</small> : row.description && <small>{row.description}</small>}
        {row.document && <small>Learn from <SourceLink documentId={row.document.id} page={null} quote={null}>{row.document.title}</SourceLink></small>}</div>
      <div><button type="button" className="icon-button" disabled={place === 0} aria-label={`Move ${row.title} up`} onClick={() => move(place, -1)}>↑</button>
        <button type="button" className="icon-button" disabled={place === rows.length - 1} aria-label={`Move ${row.title} down`} onClick={() => move(place, 1)}>↓</button>
        <button type="button" className="icon-button danger" aria-label={`Remove ${row.title}`} onClick={() => edit(() => setRows((current) => current.filter((_, index) => index !== place)))}>×</button></div>
    </li>)}</ol>}
    <form className="summary-controls" onSubmit={addTopic}>
      <label><span>Add a topic</span><input maxLength={200} value={newTitle} onChange={(event) => setNewTitle(event.target.value)}/></label>
      <button className="secondary-button">Add</button>{topics.length > 0 && <button type="button" className="secondary-button" onClick={useMine}>Add my unfinished topics</button>}
    </form>
    <form onSubmit={preview}>
      <div className="action-row">
        <label><span>First day</span><input type="date" required value={start} onChange={(event) => edit(() => setStart(event.target.value))}/></label>
        <label><span>Number of days</span><input type="number" required min="1" max="366" value={days || ""} onChange={(event) => edit(() => setDays(Number(event.target.value)))}/></label>
        <label><span>Minutes on a study day</span><input type="number" required min="15" max="600" value={daily || ""} onChange={(event) => edit(() => setDaily(Number(event.target.value)))}/></label>
      </div>
      <fieldset className="kind-row"><legend>Study days</legend>{DAY_NAMES.map((name, day) => <label key={name}><input type="checkbox" checked={weekdays.includes(day)}
        onChange={() => edit(() => setWeekdays((current) => current.includes(day) ? current.filter((item) => item !== day) : [...current, day].sort()))}/>{name}</label>)}</fieldset>
      <div className="action-row"><button className="primary-button" disabled={busy || rows.length === 0 || weekdays.length === 0}>Show the calendar</button></div>
    </form>
    <FieldError message={error}/>
    {shown && <div className="mini-form"><h3>Your calendar</h3><p className="muted">Nothing is saved yet. Short revisions come 1, 3, 7 and 14 days after a topic, where there is room.</p>
      <Calendar sessions={shown.sessions} start={shown.request.start_date}/>
      <div className="action-row"><button type="button" className="primary-button" disabled={busy} onClick={() => void run(async () => { await learnApi.createPlan(token, goalId, shown.request); await onCreated(); })}>Use this plan</button></div></div>}
  </div>;
}

export function ChangeNotice({ change, busy, onEnd, onAccept }: { change: PlanChange; busy: boolean; onEnd: (end: string) => void; onAccept: () => void }) {
  const [end, setEnd] = useState(change.end_date);
  if (!change.needed) return null;
  return <div className="panel review-panel">
    <div className="panel-heading"><h2>Suggested new calendar</h2></div>
    <ul>{change.reasons.map((reason) => <li key={reason}>{reason}</li>)}</ul>
    {change.problem && <Notice kind="warning">{change.problem}</Notice>}
    <form className="action-row" onSubmit={(event) => { event.preventDefault(); onEnd(end); }}>
      <label><span>Last day of the plan</span><input type="date" required value={end} onChange={(event) => setEnd(event.target.value)}/></label>
      <button className="secondary-button" disabled={busy || end === change.end_date}>Work it out again</button>
    </form>
    {change.signature && <>
      <p className="muted">Finished sessions stay as they are. Missed ones are marked as skipped, and the rest of the plan is replaced by this calendar:</p>
      <Calendar sessions={change.sessions} start={change.sessions[0].day}/>
      <div className="action-row"><button type="button" className="primary-button" disabled={busy} onClick={onAccept}>Use the new calendar</button></div>
    </>}
  </div>;
}

export function StudyPlanPanel({ token, goalId, topics, aiReady, visible, onTopicsChanged }: {
  token: string; goalId: number; topics: LearningTopic[]; aiReady: boolean; visible: boolean; onTopicsChanged: () => Promise<void>;
}) {
  const [plan, setPlan] = useState<StudyPlan | null | undefined>(undefined);
  const [change, setChange] = useState<PlanChange | null>(null);
  const { busy, error, showError, run } = useAction("The study plan could not be changed.");

  async function refresh() {
    const next = await learnApi.plan(token, goalId);
    setChange(next && await learnApi.planChange(token, goalId));
    setPlan(next);
  }
  // Quiz answers and deleted topics change the advice, so it is loaded each time the plan is shown.
  useEffect(() => { if (visible) refresh().catch(showError); }, [token, goalId, topics, visible]);

  function remove() {
    if (window.confirm("Delete this study plan? Your topics, progress and quiz results stay. This cannot be undone.")) void run(async () => { await learnApi.deletePlan(token, goalId); await refresh(); });
  }

  if (plan === undefined) return <div className="panel">{error ? <FieldError message={error}/> : <Busy/>}</div>;
  if (plan === null) return <PlanMaker token={token} goalId={goalId} topics={topics} aiReady={aiReady} onCreated={async () => { await onTopicsChanged(); await refresh(); }}/>;
  const done = plan.sessions.filter((session) => session.status === "done");
  return <>
    <FieldError message={error}/>
    {change && <ChangeNotice key={`${change.signature}${change.end_date}`} change={change} busy={busy}
      onEnd={(end) => void run(async () => setChange(await learnApi.planChange(token, goalId, end)))}
      onAccept={() => void run(async () => { if (change.signature) await learnApi.acceptChange(token, goalId, change.signature, change.end_date); await refresh(); })}/>}
    <div className="panel">
      <div className="detail-title"><div><h2>Study plan</h2><p className="muted">{readableDate(plan.start_date)} to {readableDate(plan.end_date)} · {minutes(plan.minutes_per_day)} on {plan.weekdays.map((day) => DAY_NAMES[day]).join(", ")}</p></div>
        <button type="button" className="danger-button" disabled={busy} onClick={remove}>Delete plan</button></div>
      <p>{done.length} of {plan.sessions.length} sessions done, {minutes(done.reduce((total, session) => total + session.minutes, 0))} studied.</p>
      <Calendar sessions={plan.sessions} start={plan.start_date} today={plan.today} busy={busy}
        onChange={(session, status) => void run(async () => { await learnApi.updateSession(token, session.id, status); await refresh(); })}/>
    </div>
  </>;
}
