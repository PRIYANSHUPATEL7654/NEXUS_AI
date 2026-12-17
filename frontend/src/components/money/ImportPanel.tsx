import { useEffect, useState, type FormEvent } from "react";

import { aiApi, type CategoryOutcome } from "../../api/ai";
import { createImport, listImports, moneyApi, uploadFile, waitForImport } from "../../api/modules";
import { useAction } from "../../lib/useAction";
import { useAiJob } from "../../lib/useAiJob";
import type { MoneyBatch, MoneyBatchDetail, MoneyDraft } from "../../module-types";
import { AiProgress } from "../AiProgress";
import { Busy, Empty, FieldError, Notice, Status, readableDate } from "../ModuleUi";
import { TransactionFields, categoryOrigin, sameValues, valuesOf, type TransactionValues } from "./TransactionFields";

export function categoryNote({ looked_at, suggested, left }: CategoryOutcome): string {
  if (!looked_at) return "Every transaction already has a category.";
  const rest = looked_at - suggested - left;
  return [
    `AI suggested a category for ${suggested} of ${looked_at} unsure ${looked_at === 1 ? "entry" : "entries"}.`,
    rest > 0 && `${rest} stayed unsure.`, left > 0 && `${left} are left for the next request.`,
  ].filter(Boolean).join(" ");
}

export const categoryProgress = (done: number, total: number) => `Sorting group ${Math.min(done + 1, total)} of ${total} on this computer.`;

export function DraftEditor({ draft, onSave, onDelete, onEdited }: {
  draft: MoneyDraft; onSave: (values: TransactionValues) => void; onDelete: () => void; onEdited: (edited: boolean) => void;
}) {
  const [values, setValues] = useState(() => valuesOf(draft));
  const edited = !sameValues(values, draft);
  function change(next: TransactionValues) { setValues(next); onEdited(!sameValues(next, draft)); }
  return <form className={draft.possible_duplicate ? "draft-card duplicate" : "draft-card"} onSubmit={(event) => { event.preventDefault(); onSave(values); }}>
    <div className="draft-head"><div><strong>{draft.description}</strong><small>{[draft.source_location, categoryOrigin(draft.category, draft.category_source), draft.merchant].filter(Boolean).join(" · ")}</small></div>
      {draft.possible_duplicate && <span className="warning-chip">Possible duplicate</span>}</div>
    {draft.warnings.map((warning) => <Notice kind="warning" key={warning}>{warning}</Notice>)}
    <div className="editable-grid"><TransactionFields values={values} onChange={change}/></div>
    <div className="action-row"><button className="secondary-button" disabled={!edited}>Save correction</button><button type="button" className="danger-button" onClick={onDelete}>Remove draft</button>{edited && <small>Not saved yet</small>}</div>
  </form>;
}

type Props = { token: string; currency: string; aiReady: boolean; onChanged: () => void };

export function ImportPanel({ token, currency, aiReady, onChanged }: Props) {
  const [batches, setBatches] = useState<MoneyBatch[]>([]);
  const [failed, setFailed] = useState(0);
  const [batch, setBatch] = useState<MoneyBatchDetail | null>(null);
  const [edited, setEdited] = useState<number[]>([]);
  const [pasted, setPasted] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [confirmDuplicates, setConfirmDuplicates] = useState(false);
  const [deleteRaw, setDeleteRaw] = useState(true);
  const [step, setStep] = useState("");
  const [done, setDone] = useState("");
  const { busy, error, setError, showError, run } = useAction("The import failed.");

  async function refresh() {
    const [nextBatches, jobs] = await Promise.all([moneyApi.batches(token), listImports(token, "money")]);
    setBatches(nextBatches);
    setFailed(jobs.filter((job) => job.status === "failed").length);
  }
  useEffect(() => { refresh().catch(showError); }, [token]);

  const { job, setJob, active } = useAiJob<CategoryOutcome>(token, (finished, caught) => {
    if (caught) showError(caught);
    else if (finished?.status === "failed") setError(finished.error ?? "The categories could not be suggested.");
    else if (batch) moneyApi.batch(token, batch.id).then(show).catch(showError);
  });

  function show(next: MoneyBatchDetail | null) { setBatch(next); setEdited([]); }
  function open(next: MoneyBatchDetail) { show(next); setConfirmDuplicates(false); setJob(null); }
  const start = (label: string, action: () => Promise<unknown>) => { setStep(label); setDone(""); return run(action); };

  function paste(event: FormEvent) {
    event.preventDefault();
    void start("Reading the pasted lines…", async () => { open(await moneyApi.paste(token, pasted, currency)); setPasted(""); await refresh(); });
  }
  function upload(event: FormEvent) {
    event.preventDefault();
    if (!file) return;
    void start("Uploading the file…", async () => {
      const stored = await uploadFile(token, file);
      const created = await createImport(token, stored.id, "money");
      const ready = await waitForImport(token, created.id, (value) => setStep(`Money import: ${value.status.replaceAll("_", " ")}…`));
      if (ready.status === "failed") throw new Error(ready.failure_reason || "The transactions could not be read.");
      open(await moneyApi.fromImport(token, ready.id, currency));
      setFile(null);
      await refresh();
    });
  }
  function changeDraft(action: () => Promise<unknown>) {
    // Duplicate warnings can change on other drafts, so the whole import is loaded again.
    void start("Saving…", async () => { await action(); if (batch) setBatch(await moneyApi.batch(token, batch.id)); });
  }
  function approve(current: MoneyBatchDetail) {
    void start("Saving the approved transactions…", async () => {
      const result = await moneyApi.approve(token, current.id, { delete_raw_text: deleteRaw, confirm_possible_duplicates: confirmDuplicates });
      show(null);
      setDone(`${result.transactions_created} ${result.transactions_created === 1 ? "transaction" : "transactions"} saved.`);
      onChanged();
      await refresh();
    });
  }
  function cancel(current: MoneyBatchDetail) {
    if (window.confirm("Cancel this import and discard all remaining drafts?")) void start("Cancelling…", async () => { await moneyApi.cancel(token, current.id); show(null); await refresh(); });
  }

  const reviewing = batch?.status === "awaiting_review";
  const duplicates = batch?.drafts.some((draft) => draft.possible_duplicate) ?? false;
  const unsure = batch?.drafts.filter((draft) => draft.category === "Other" && !draft.category_source).length ?? 0;
  return <>
    <FieldError message={error}/>{done && <Notice kind="success">{done}</Notice>}{busy && <Busy label={step}/>}
    <div className="two-panel">
      <div className="panel"><div className="panel-heading"><h2>Import transactions</h2></div>
        <p className="muted">Nothing is saved until you review the drafts and approve them. Days are read before months, so 05/12 is 5 December.</p>
        <form onSubmit={paste}><label><span>Paste messages or rows</span><textarea required minLength={3} maxLength={50000} rows={5} value={pasted} onChange={(event) => setPasted(event.target.value)} placeholder={"2026-12-05 Coffee 180\nकल दूध ₹60"}/></label><button className="secondary-button" disabled={busy}>Read pasted text</button></form>
        <div className="divider">or upload</div>
        <form onSubmit={upload}><label><span>CSV, XLSX, TXT or text-based PDF</span><input type="file" required accept=".csv,.xlsx,.txt,.pdf" onChange={(event) => setFile(event.target.files?.[0] || null)}/></label><button className="primary-button" disabled={!file || busy}>Upload and read file</button></form></div>
      <div className="panel"><div className="panel-heading"><h2>Earlier imports</h2><span>{batches.length}</span></div>
        {batches.length === 0 ? <Empty>No transaction imports yet.</Empty> : <div className="compact-list">{batches.map((item) => <button type="button" key={item.id} onClick={() => void start("Opening the import…", async () => open(await moneyApi.batch(token, item.id)))}>
          <div><strong>{item.source_type === "file" ? "Uploaded statement" : "Pasted transactions"}</strong><small>{readableDate(item.created_at)} · {item.default_currency}</small></div><Status value={item.status}/></button>)}</div>}
        {failed > 0 && <small className="muted">{failed} file {failed === 1 ? "import" : "imports"} failed.</small>}</div>
    </div>
    {batch && <section className="panel review-panel">
      <div className="detail-title"><div><p className="eyebrow">{reviewing ? "REVIEW BEFORE SAVE" : "IMPORT"}</p><h2>{batch.source_type === "file" ? "File import" : "Pasted text import"}</h2></div><Status value={batch.status}/></div>
      {batch.warnings.map((warning) => <Notice kind="warning" key={warning}>{warning}</Notice>)}
      {reviewing && <>
        {aiReady && unsure > 0 && <div className="action-row"><button type="button" className="secondary-button" disabled={busy || active || edited.length > 0} onClick={() => void start("Asking local AI…", async () => setJob(await aiApi.suggestCategories(token, batch.id)))}>Suggest categories with AI ({unsure} unsure)</button></div>}
        {job && active && <AiProgress token={token} job={job} onChange={setJob} onError={showError} describe={categoryProgress}/>}
        {job?.status === "succeeded" && job.result && <Notice>{categoryNote(job.result)} Check them before you approve.</Notice>}
        {batch.drafts.length === 0 ? <Empty>No drafts remain. Cancel this import or create another.</Empty> : <div className="draft-list">{batch.drafts.map((draft) => <DraftEditor draft={draft} key={`${draft.id}-${draft.category}-${draft.category_source}`}
          onEdited={(value) => setEdited((current) => value ? [...new Set([...current, draft.id])] : current.filter((id) => id !== draft.id))}
          onSave={(values) => changeDraft(async () => { await moneyApi.updateDraft(token, draft.id, { ...values, amount: Number(values.amount) }); setEdited((current) => current.filter((id) => id !== draft.id)); })}
          onDelete={() => window.confirm("Remove this proposed transaction from the import?") && changeDraft(async () => { await moneyApi.deleteDraft(token, draft.id); setEdited((current) => current.filter((id) => id !== draft.id)); })}/>)}</div>}
        <div className="approval-bar"><label className="check-label"><input type="checkbox" checked={deleteRaw} onChange={(event) => setDeleteRaw(event.target.checked)}/><span>Delete the raw pasted text after approval</span></label>
          {duplicates && <label className="check-label warning"><input type="checkbox" checked={confirmDuplicates} onChange={(event) => setConfirmDuplicates(event.target.checked)}/><span>I reviewed the possible duplicates and want to import them</span></label>}
          {edited.length > 0 && <Notice kind="warning">Save or undo your corrections before you approve.</Notice>}
          <div className="action-row"><button type="button" className="primary-button" disabled={busy || active || !batch.drafts.length || edited.length > 0 || duplicates && !confirmDuplicates} onClick={() => approve(batch)}>Approve reviewed drafts</button><button type="button" className="danger-button" disabled={busy} onClick={() => cancel(batch)}>Cancel import</button></div></div>
      </>}
    </section>}
  </>;
}
