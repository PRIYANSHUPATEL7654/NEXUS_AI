import { useEffect, useState, type FormEvent } from "react";

import { learnApi } from "../../api/modules";
import { useAction } from "../../lib/useAction";
import type { LearningTopic, ProgressEntry, QuizReadyDocument } from "../../module-types";
import { Empty, FieldError, Notice, Status, readableDate } from "../ModuleUi";

/** Puts each subtopic directly after its topic. */
export function nested(topics: LearningTopic[]): LearningTopic[] {
  const main = topics.filter((topic) => topic.parent_topic_id === null);
  return main.flatMap((topic) => [topic, ...topics.filter((other) => other.parent_topic_id === topic.id)]);
}

type Values = { title: string; description: string; source_document_id: string; parent_topic_id: string; target_level: number };
const EMPTY: Values = { title: "", description: "", source_document_id: "", parent_topic_id: "", target_level: 80 };
const payloadOf = (values: Values) => ({
  title: values.title, description: values.description || null, target_level: values.target_level,
  source_document_id: values.source_document_id ? Number(values.source_document_id) : null,
  parent_topic_id: values.parent_topic_id ? Number(values.parent_topic_id) : null,
});

function TopicFields({ values, onChange, documents, parents }: {
  values: Values; onChange: (values: Values) => void; documents: QuizReadyDocument[]; parents: LearningTopic[];
}) {
  const set = (change: Partial<Values>) => onChange({ ...values, ...change });
  return <>
    <div className="form-grid two">
      <label><span>Topic title</span><input required minLength={2} maxLength={200} value={values.title} onChange={(event) => set({ title: event.target.value })}/></label>
      <label><span>Part of</span><select value={values.parent_topic_id} onChange={(event) => set({ parent_topic_id: event.target.value })}>
        <option value="">A topic of its own</option>{parents.map((topic) => <option key={topic.id} value={topic.id}>{topic.title}</option>)}
      </select></label>
    </div>
    <label><span>Document to learn from</span><select value={values.source_document_id} onChange={(event) => set({ source_document_id: event.target.value })}>
      <option value="">No document yet</option>{documents.map((document) => <option key={document.document_id} value={document.document_id}>{document.title}</option>)}
    </select></label>
    <label><span>Description</span><textarea rows={2} maxLength={2000} value={values.description} onChange={(event) => set({ description: event.target.value })}/></label>
    <label><span>Target level: {values.target_level}%</span><input type="range" min="1" max="100" value={values.target_level} onChange={(event) => set({ target_level: Number(event.target.value) })}/></label>
  </>;
}

export function TopicList({ token, goalId, topics, documents, selected, onSelect, onReload }: {
  token: string; goalId: number; topics: LearningTopic[]; documents: QuizReadyDocument[]; selected: number | null;
  onSelect: (id: number) => void; onReload: () => Promise<void>;
}) {
  const [values, setValues] = useState(EMPTY);
  const { busy, error, run } = useAction("The topic could not be created.");

  function create(event: FormEvent) {
    event.preventDefault();
    void run(async () => {
      const topic = await learnApi.createTopic(token, goalId, payloadOf(values));
      setValues(EMPTY);
      await onReload();
      onSelect(topic.id);
    });
  }

  return <div className="panel">
    <div className="panel-heading"><h2>Topics</h2><span>{topics.length}</span></div>
    {topics.length === 0 ? <Empty>Add a topic, or make a study plan and its topics are added for you.</Empty>
      : <div className="record-list">{nested(topics).map((topic) => <button type="button" key={topic.id} onClick={() => onSelect(topic.id)}
        className={`record-row${selected === topic.id ? " active" : ""}${topic.parent_topic_id ? " subtopic" : ""}`}>
        <strong>{topic.title}</strong><small>{topic.current_level}% → {topic.target_level}%</small><Status value={topic.status}/>
      </button>)}</div>}
    <details className="mini-form" open={topics.length === 0}><summary>Add a topic</summary>
      <form className="module-form" onSubmit={create}><FieldError message={error}/>
        <TopicFields values={values} onChange={setValues} documents={documents} parents={topics.filter((topic) => topic.parent_topic_id === null)}/>
        <button className="primary-button" disabled={busy}>Add topic</button>
      </form>
    </details>
  </div>;
}

export function TopicProgress({ token, topic, topics, documents, onReload }: {
  token: string; topic: LearningTopic; topics: LearningTopic[]; documents: QuizReadyDocument[]; onReload: () => Promise<void>;
}) {
  const [values, setValues] = useState<Values>({
    title: topic.title, description: topic.description ?? "", target_level: topic.target_level,
    source_document_id: topic.source_document_id?.toString() ?? "", parent_topic_id: topic.parent_topic_id?.toString() ?? "",
  });
  const [level, setLevel] = useState(topic.current_level);
  const [minutes, setMinutes] = useState(30);
  const [notes, setNotes] = useState("");
  const [history, setHistory] = useState<ProgressEntry[]>([]);
  const [saved, setSaved] = useState("");
  const { busy, error, showError, run } = useAction("The topic could not be changed.");
  useEffect(() => { learnApi.progress(token, topic.id).then(setHistory).catch(showError); }, [token, topic.id]);

  const hasParts = topics.some((other) => other.parent_topic_id === topic.id);
  const parents = hasParts ? [] : topics.filter((other) => other.parent_topic_id === null && other.id !== topic.id);

  function record(event: FormEvent) {
    event.preventDefault();
    setSaved("");
    void run(async () => {
      await learnApi.addProgress(token, topic.id, { progress_percent: level, study_minutes: minutes, notes: notes || null });
      setNotes("");
      setHistory(await learnApi.progress(token, topic.id));
      await onReload();
      setSaved("Progress recorded.");
    });
  }

  function save(event: FormEvent) {
    event.preventDefault();
    setSaved("");
    void run(async () => { await learnApi.updateTopic(token, topic.id, payloadOf(values)); await onReload(); setSaved("Topic saved."); });
  }

  function remove() {
    if (window.confirm(`Delete “${topic.title}” with its progress, quiz, tutor conversation and planned sessions? This cannot be undone.`)) {
      void run(async () => { await learnApi.deleteTopic(token, topic.id); await onReload(); });
    }
  }

  return <div className="panel">
    <FieldError message={error}/>{saved && <Notice kind="success">{saved}</Notice>}
    <form className="progress-form" onSubmit={record}>
      <label><span>Your level now: {level}%</span><input type="range" min="0" max="100" value={level} onChange={(event) => setLevel(Number(event.target.value))}/></label>
      <label><span>Study minutes</span><input type="number" min="0" max="1440" value={minutes} onChange={(event) => setMinutes(Number(event.target.value))}/></label>
      <label><span>Note</span><input maxLength={2000} value={notes} onChange={(event) => setNotes(event.target.value)} placeholder="What changed?"/></label>
      <button className="primary-button" disabled={busy}>Record progress</button>
    </form>
    <div className="history-row">{history.slice(0, 6).map((item) => <div key={item.id}><strong>{item.progress_percent}%</strong><small>{item.study_minutes} min · {readableDate(item.recorded_at)}</small></div>)}</div>
    <form className="module-form mini-form" onSubmit={save}><h3>Edit topic</h3>
      <TopicFields values={values} onChange={setValues} documents={documents} parents={parents}/>
      <div className="action-row"><button className="secondary-button" disabled={busy}>Save topic</button><button type="button" className="danger-button" disabled={busy} onClick={remove}>Delete topic</button></div>
    </form>
  </div>;
}
