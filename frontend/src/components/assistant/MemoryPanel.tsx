import { useEffect, useState, type FormEvent } from "react";

import { assistantApi, type MemoryEntry } from "../../api/assistant";
import { useAction } from "../../lib/useAction";
import { Empty, FieldError } from "../ModuleUi";

/** Everything the assistant keeps in mind. The owner adds, changes and deletes every entry. */
export function MemoryPanel({ token, refresh }: { token: string; refresh: number }) {
  const [entries, setEntries] = useState<MemoryEntry[]>([]);
  const [text, setText] = useState("");
  const [editing, setEditing] = useState<{ id: number; text: string } | null>(null);
  const { busy, error, run } = useAction("Memory could not be changed.");
  const load = () => run(async () => setEntries(await assistantApi.memory(token)));
  useEffect(() => { void load(); }, [token, refresh]);

  const add = (event: FormEvent) => { event.preventDefault(); void run(async () => { await assistantApi.addMemory(token, text); setText(""); setEntries(await assistantApi.memory(token)); }); };
  const save = (event: FormEvent) => {
    event.preventDefault();
    if (editing) void run(async () => { await assistantApi.updateMemory(token, editing.id, editing.text); setEditing(null); setEntries(await assistantApi.memory(token)); });
  };
  const remove = (entry: MemoryEntry) => {
    if (window.confirm(`Delete “${entry.text}” from Memory?`)) void run(async () => { await assistantApi.removeMemory(token, entry.id); setEntries(await assistantApi.memory(token)); });
  };

  return <section className="panel memory-panel"><div className="panel-heading"><h2>Memory</h2></div>
    <p className="muted">The assistant keeps these in mind in every conversation. Write “Remember that …” in a conversation, or add one here. Passwords, card, account and phone numbers and email addresses are never kept.</p>
    <FieldError message={error}/>
    {entries.length ? <ul className="memory-list">{entries.map((entry) => <li key={entry.id}>
      {editing?.id === entry.id
        ? <form onSubmit={save}><label className="sr-only" htmlFor={`memory-${entry.id}`}>Change this entry</label>
          <input id={`memory-${entry.id}`} required minLength={3} maxLength={300} value={editing.text} onChange={(event) => setEditing({ id: entry.id, text: event.target.value })}/>
          <button className="primary-button" disabled={busy}>Save</button><button type="button" className="secondary-button" onClick={() => setEditing(null)}>Cancel</button></form>
        : <><span>{entry.text}</span><span className="action-row">
          <button type="button" className="secondary-button" onClick={() => setEditing({ id: entry.id, text: entry.text })}>Change</button>
          <button type="button" className="danger-button" disabled={busy} onClick={() => remove(entry)}>Delete</button></span></>}
    </li>)}</ul> : <Empty>Nothing is kept yet.</Empty>}
    <form className="memory-add" onSubmit={add}>
      <label htmlFor="memory-new">Add something to keep in mind</label>
      <div><input id="memory-new" required minLength={3} maxLength={300} value={text} placeholder="For example: I prefer short answers" onChange={(event) => setText(event.target.value)}/>
        <button className="primary-button" disabled={busy}>Add</button></div>
    </form>
  </section>;
}
