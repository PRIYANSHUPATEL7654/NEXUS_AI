import { useState, type FormEvent } from "react";

import { knowledgeApi } from "../api/modules";
import type { DocumentCollection } from "../module-types";
import { FieldError } from "./ModuleUi";

type Props = {
  token: string; collections: DocumentCollection[]; selected: number | null;
  onSelect: (id: number | null) => void; onChanged: () => Promise<void>;
};

/** Filters the library by collection, and creates, renames or deletes collections. */
export function CollectionPicker({ token, collections, selected, onSelect, onChanged }: Props) {
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const current = collections.find((item) => item.id === selected);

  async function run(action: () => Promise<unknown>) {
    setBusy(true); setError("");
    try { await action(); setName(""); await onChanged(); }
    catch (caught) { setError(caught instanceof Error ? caught.message : "The collection could not be changed."); }
    finally { setBusy(false); }
  }

  function save(event: FormEvent) {
    event.preventDefault();
    void run(() => current ? knowledgeApi.renameCollection(token, current.id, name) : knowledgeApi.createCollection(token, name));
  }

  function remove() {
    if (!current || !window.confirm(`Delete the collection “${current.name}”? Its documents stay.`)) return;
    void run(async () => { await knowledgeApi.removeCollection(token, current.id); onSelect(null); });
  }

  return <div className="collection-picker">
    <label><span>Collection</span><select value={selected ?? ""} onChange={(event) => { setName(""); setError(""); onSelect(Number(event.target.value) || null); }}>
      <option value="">All documents</option>{collections.map((item) => <option key={item.id} value={item.id}>{item.name} ({item.document_ids.length})</option>)}
    </select></label>
    <details><summary>{current ? "Rename or delete" : "New collection"}</summary>
      <FieldError message={error}/>
      <form onSubmit={save}><input aria-label={current ? "New name" : "Collection name"} placeholder={current ? current.name : "For example: Home papers"} required maxLength={100} value={name} onChange={(event) => { setName(event.target.value); setError(""); }}/>
        <button className="secondary-button" disabled={busy || !name.trim()}>{current ? "Rename" : "Create"}</button>
        {current && <button type="button" className="danger-button" disabled={busy} onClick={remove}>Delete</button>}</form>
    </details>
  </div>;
}
