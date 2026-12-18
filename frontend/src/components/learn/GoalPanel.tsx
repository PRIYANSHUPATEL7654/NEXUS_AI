import { useState, type FormEvent } from "react";

import { learnApi } from "../../api/modules";
import { useAction } from "../../lib/useAction";
import type { LearningGoal } from "../../module-types";
import { Busy, Empty, FieldError, Status, readableDate } from "../ModuleUi";

const PRIORITIES = [1, 2, 3, 4, 5];
type Values = { title: string; description: string; target_date: string; priority: number };
const EMPTY: Values = { title: "", description: "", target_date: "", priority: 3 };

function GoalFields({ values, onChange }: { values: Values; onChange: (values: Values) => void }) {
  const set = (change: Partial<Values>) => onChange({ ...values, ...change });
  return <>
    <label><span>Goal title</span><input required minLength={2} maxLength={200} value={values.title} onChange={(event) => set({ title: event.target.value })}/></label>
    <label><span>Description</span><textarea rows={2} maxLength={2000} value={values.description} onChange={(event) => set({ description: event.target.value })}/></label>
    <div className="form-grid two">
      <label><span>Target date</span><input type="date" value={values.target_date} onChange={(event) => set({ target_date: event.target.value })}/></label>
      <label><span>Priority (5 = highest)</span><select value={values.priority} onChange={(event) => set({ priority: Number(event.target.value) })}>{PRIORITIES.map((value) => <option key={value}>{value}</option>)}</select></label>
    </div>
  </>;
}

const payloadOf = (values: Values) => ({ ...values, description: values.description || null, target_date: values.target_date || null });

export function GoalList({ token, goals, selected, loading, onSelect, onReload }: {
  token: string; goals: LearningGoal[]; selected: number | null; loading: boolean; onSelect: (id: number) => void; onReload: () => Promise<void>;
}) {
  const [values, setValues] = useState(EMPTY);
  const { busy, error, run } = useAction("The goal could not be created.");

  function create(event: FormEvent) {
    event.preventDefault();
    void run(async () => {
      const goal = await learnApi.createGoal(token, payloadOf(values));
      setValues(EMPTY);
      await onReload();
      onSelect(goal.id);
    });
  }

  return <aside className="panel workspace-sidebar">
    <div className="panel-heading"><h2>Goals</h2><button type="button" className="icon-button" aria-label="Load goals again" onClick={() => void onReload()}>↻</button></div>
    {loading && goals.length === 0 ? <Busy/> : goals.length === 0 ? <Empty>Create your first learning goal.</Empty>
      : <div className="record-list">{goals.map((goal) => <button type="button" className={selected === goal.id ? "record-row active" : "record-row"} onClick={() => onSelect(goal.id)} key={goal.id}>
        <strong>{goal.title}</strong><small>Priority {goal.priority} · {goal.status}</small><span>{goal.target_date ? `Target ${readableDate(goal.target_date)}` : "No target date"}</span>
      </button>)}</div>}
    <form className="mini-form" onSubmit={create}><h3>New goal</h3><FieldError message={error}/>
      <GoalFields values={values} onChange={setValues}/><button className="primary-button full" disabled={busy}>Create goal</button>
    </form>
  </aside>;
}

export function GoalHeader({ token, goal, onReload }: { token: string; goal: LearningGoal; onReload: () => Promise<void> }) {
  const [values, setValues] = useState<Values | null>(null);
  const { busy, error, run } = useAction("The goal could not be changed.");
  const save = (payload: unknown) => run(async () => { await learnApi.updateGoal(token, goal.id, payload); setValues(null); await onReload(); });

  function remove() {
    if (window.confirm(`Delete “${goal.title}” with all its topics, progress, quizzes, tutor conversations and its study plan? This cannot be undone.`)) {
      void run(async () => { await learnApi.deleteGoal(token, goal.id); await onReload(); });
    }
  }

  return <div className="panel">
    <div className="detail-title"><div><p className="eyebrow">SELECTED GOAL</p><h2>{goal.title}</h2></div><Status value={goal.status}/></div>
    <FieldError message={error}/>
    {values ? <form className="module-form" onSubmit={(event) => { event.preventDefault(); void save(payloadOf(values)); }}>
      <GoalFields values={values} onChange={setValues}/>
      <div className="action-row"><button className="primary-button" disabled={busy}>Save goal</button><button type="button" className="secondary-button" onClick={() => setValues(null)}>Cancel</button></div>
    </form> : <>
      <p className="muted">{goal.description || "No description"}</p>
      <div className="action-row">
        <select aria-label="Goal status" value={goal.status} disabled={busy} onChange={(event) => void save({ status: event.target.value })}><option value="active">Active</option><option value="paused">Paused</option><option value="completed">Completed</option></select>
        <button type="button" className="secondary-button" onClick={() => setValues({ title: goal.title, description: goal.description ?? "", target_date: goal.target_date ?? "", priority: goal.priority })}>Edit goal</button>
        <button type="button" className="danger-button" disabled={busy} onClick={remove}>Delete goal</button>
      </div>
    </>}
  </div>;
}
