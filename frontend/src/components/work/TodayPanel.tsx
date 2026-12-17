import { useEffect, useState } from "react";

import { workApi } from "../../api/modules";
import type { WorkInsights } from "../../module-types";
import { Empty, FieldError, minutes, readableDate } from "../ModuleUi";

const RISK_LABELS = { overdue: "Overdue", too_little_time: "Too little time", waits_for_later_task: "Waits for later work", blocked: "Blocked" };

/** Today's plan, risks, blockers and the week. NEXUS works all of it out from the tasks; no AI is used here. */
export function TodayPanel({ token, minutesPerDay, onMinutes, version }: { token: string; minutesPerDay: number; onMinutes: (value: number) => void; version: number }) {
  const [insights, setInsights] = useState<WorkInsights | null>(null);
  const [error, setError] = useState("");
  const [written, setWritten] = useState(String(minutesPerDay / 60));

  useEffect(() => {
    let current = true;
    workApi.insights(token, minutesPerDay).then((next) => { if (current) { setInsights(next); setError(""); } })
      .catch((caught) => current && setError(caught instanceof Error ? caught.message : "Today's plan could not be loaded."));
    return () => { current = false; };
  }, [token, minutesPerDay, version]);

  function chooseHours(value: string) {
    setWritten(value);
    const wanted = Math.round(Number(value) * 60);
    if (wanted >= 15 && wanted <= 960) onMinutes(wanted);
  }

  if (!insights) return <><FieldError message={error}/>{!error && <p className="muted">Loading…</p>}</>;
  const { week, load } = insights;
  return <div className="work-stack">
    <FieldError message={error}/>
    <div className="filter-row"><label><span>Hours of work a day, Monday to Friday</span><input type="number" min="0.25" max="16" step="0.25" value={written} onChange={(event) => chooseHours(event.target.value)}/></label></div>
    <section className="metric-grid">
      <div className="metric-card"><small>Open work</small><strong>{minutes(load.remaining_minutes)}</strong></div>
      <div className={load.due_this_week_minutes > load.capacity_this_week_minutes ? "metric-card expense" : "metric-card"}><small>Due in 7 days, overdue included / your time</small><strong>{minutes(load.due_this_week_minutes)} / {minutes(load.capacity_this_week_minutes)}</strong></div>
      <div className="metric-card expense"><small>At risk</small><strong>{insights.risks.length}</strong></div>
      <div className="metric-card"><small>Finished this week</small><strong>{week.completed}</strong></div>
    </section>
    <div className="two-panel">
      <section className="panel"><div className="panel-heading"><h2>Work for today</h2><span>{minutes(insights.today_minutes)} of {minutes(insights.minutes_per_day)}</span></div>
        {insights.today.length === 0 ? <Empty>No open task is ready to start. Tasks that wait for others or are blocked are left out.</Empty>
          : <ol className="compact-list ranked-list">{insights.today.map((item) => <li key={item.task_id}><div><strong>{item.title}</strong><small>About {minutes(item.minutes)} · {item.reasons.join(" · ")}</small></div></li>)}</ol>}
        <small className="muted">Ranked by due date, priority, work already started and tasks that wait for it.{insights.delay_factor !== null && ` Estimates are multiplied by ${insights.delay_factor}, how long your finished tasks really took.`}</small>
      </section>
      <section className="panel"><div className="panel-heading"><h2>Deadline risks</h2></div>
        {insights.risks.length === 0 ? <Empty>No deadline is at risk at {minutes(insights.minutes_per_day)} a day.</Empty>
          : <div className="compact-list">{insights.risks.map((item) => <div key={item.task_id}><div><strong>{item.title}</strong><small>{item.kind === "overdue" ? item.reason : `${RISK_LABELS[item.kind]} · ${item.reason}`}</small></div><span>{readableDate(item.due_date)}</span></div>)}</div>}
      </section>
    </div>
    <div className="two-panel">
      <section className="panel"><div className="panel-heading"><h2>What holds work back</h2></div>
        {insights.blockers.length === 0 ? <Empty>Nothing is blocked, and no task waits for another.</Empty>
          : <div className="compact-list">{insights.blockers.map((item) => <div key={item.task_id}><div><strong>{item.title}</strong><small>{item.reason}{item.waiting.length > 0 && `: ${item.waiting.slice(0, 3).join(", ")}`}</small></div></div>)}</div>}
      </section>
      <section className="panel"><div className="panel-heading"><h2>Your week</h2><span>{readableDate(week.first_day)} – {readableDate(week.last_day)}</span></div>
        <ul className="plain-list">
          <li>{week.completed} {week.completed === 1 ? "task" : "tasks"} finished{week.completed_titles.length > 0 && `: ${week.completed_titles.join(", ")}`}.</li>
          {week.recorded_minutes > 0 && <li>Recorded time {minutes(week.recorded_minutes)}, against estimates of {minutes(week.estimated_minutes_of_timed)} for the same tasks.</li>}
          <li>{week.overdue} overdue now, {week.in_progress} in progress.</li>
          <li>Due in the next 7 days: {week.due_next_7_days} {week.due_next_7_days === 1 ? "task" : "tasks"}, about {minutes(week.minutes_due_next_7_days)}.</li>
          {insights.delay_factor === null && <li>Delays are predicted once 5 finished tasks have recorded time.</li>}
        </ul>
      </section>
    </div>
    <section className="panel"><div className="panel-heading"><h2>Project progress</h2></div>
      {insights.projects.length === 0 ? <Empty>No projects yet.</Empty>
        : <div className="bar-list">{insights.projects.map((item) => <div key={item.project_id}><span>{item.title}</span><i style={{ width: `${Math.max(item.percent, 2)}%` }}/><strong>{item.percent}% · {item.completed}/{item.tasks}</strong></div>)}</div>}
      <small className="muted">Progress counts finished tasks by their estimated minutes. A task with subtasks counts through its subtasks.</small>
    </section>
  </div>;
}
