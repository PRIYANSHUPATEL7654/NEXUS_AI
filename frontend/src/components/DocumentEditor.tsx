import { useState, type FormEvent } from "react";

import { knowledgeApi } from "../api/modules";
import type { DocumentCollection, KnowledgeDocument } from "../module-types";
import { FieldError } from "./ModuleUi";

type Props = {
  token: string; document: KnowledgeDocument; collections: DocumentCollection[];
  onSaved: () => Promise<void>; onClose: () => void;
};

export function DocumentEditor({ token, document, collections, onSaved, onClose }: Props) {
  const [title, setTitle] = useState(document.title);
  const [description, setDescription] = useState(document.description ?? "");
  const [tags, setTags] = useState(document.tags.join(", "));
  const [chosen, setChosen] = useState(() => new Set(collections.filter((item) => item.document_ids.includes(document.id)).map((item) => item.id)));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  function toggle(id: number) {
    const next = new Set(chosen);
    if (!next.delete(id)) next.add(id);
    setChosen(next);
  }

  async function save(event: FormEvent) {
    event.preventDefault();
    setBusy(true); setError("");
    try {
      await knowledgeApi.update(token, document.id, {
        title, description: description.trim() || null, tags: tags.split(",").map((tag) => tag.trim()).filter(Boolean),
      });
      for (const item of collections) {
        const inside = item.document_ids.includes(document.id);
        if (inside !== chosen.has(item.id)) await knowledgeApi.setInCollection(token, item.id, document.id, !inside);
      }
      await onSaved();
      onClose();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "The document could not be saved.");
      setBusy(false);
    }
  }

  return <form className="module-form mini-form" onSubmit={save} aria-label="Edit document">
    <FieldError message={error}/>
    <label><span>Title</span><input value={title} required maxLength={255} onChange={(event) => setTitle(event.target.value)}/></label>
    <label><span>Description</span><textarea value={description} maxLength={2000} rows={2} onChange={(event) => setDescription(event.target.value)}/></label>
    <label><span>Tags, separated by commas</span><input value={tags} onChange={(event) => setTags(event.target.value)}/></label>
    {collections.length > 0 && <fieldset className="check-list"><legend>Collections</legend>{collections.map((item) =>
      <label key={item.id}><input type="checkbox" checked={chosen.has(item.id)} onChange={() => toggle(item.id)}/>{item.name}</label>)}</fieldset>}
    <div className="action-row"><button className="primary-button" disabled={busy}>Save</button><button type="button" className="secondary-button" disabled={busy} onClick={onClose}>Cancel</button></div>
  </form>;
}
