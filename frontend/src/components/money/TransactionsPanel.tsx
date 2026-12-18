import { useEffect, useState, type FormEvent } from "react";

import { aiApi, type CategoryOutcome } from "../../api/ai";
import { moneyApi } from "../../api/modules";
import { localDateString } from "../../lib/dates";
import { useAction } from "../../lib/useAction";
import { useAiJob } from "../../lib/useAiJob";
import type { MerchantRule, MoneyTransaction, SuggestedCategory } from "../../module-types";
import { AiProgress } from "../AiProgress";
import { Busy, Empty, FieldError, Notice, money, readableDate } from "../ModuleUi";
import { categoryNote, categoryProgress } from "./ImportPanel";
import { CATEGORIES, TransactionFields, categoryOrigin, valuesOf, type TransactionValues } from "./TransactionFields";

const PAGE = 50;
const LARGEST_PAGE = 200;
const newEntry = (): TransactionValues => ({ transaction_date: localDateString(), description: "", amount: "", transaction_type: "expense", category: "Other" });
const payloadOf = (values: TransactionValues) => ({ ...values, amount: Number(values.amount) });

export function AddTransaction({ token, currency, onChanged }: { token: string; currency: string; onChanged: () => void }) {
  const [values, setValues] = useState(newEntry);
  const [saved, setSaved] = useState(false);
  const { busy, error, run } = useAction("The transaction could not be saved.");
  function save(event: FormEvent) {
    event.preventDefault();
    setSaved(false);
    void run(async () => { await moneyApi.createTransaction(token, { ...payloadOf(values), currency }); setValues({ ...newEntry(), transaction_date: values.transaction_date }); setSaved(true); onChanged(); });
  }
  return <form className="panel module-form" onSubmit={save}><div className="panel-heading"><h2>Add transaction</h2><span>{currency}</span></div>
    <FieldError message={error}/>{saved && <Notice kind="success">Transaction saved.</Notice>}
    <div className="editable-grid"><TransactionFields values={values} onChange={(next) => { setValues(next); setSaved(false); }}/></div>
    <div className="action-row"><button className="primary-button" disabled={busy}>Save transaction</button></div></form>;
}

/** Suggestions for saved transactions. Only the chosen ones are saved. */
export function SuggestionList({ items, busy, onAccept }: { items: SuggestedCategory[]; busy: boolean; onAccept: (items: SuggestedCategory[]) => void }) {
  const [left, setLeft] = useState<number[]>([]);
  const chosen = items.filter((item) => !left.includes(item.transaction_id));
  return <div className="approval-bar">
    {items.map((item) => <label className="check-label" key={item.transaction_id}><input type="checkbox" checked={!left.includes(item.transaction_id)}
      onChange={(event) => setLeft(event.target.checked ? left.filter((id) => id !== item.transaction_id) : [...left, item.transaction_id])}/>
      <span>{item.description} → <strong>{item.category}</strong></span></label>)}
    <div className="action-row"><button type="button" className="primary-button" disabled={busy || !chosen.length} onClick={() => onAccept(chosen)}>Use {chosen.length} {chosen.length === 1 ? "category" : "categories"}</button>
      <small>NEXUS also uses them for the same names later.</small></div>
  </div>;
}

type Filters = { q: string; transaction_type: string; category: string; date_from: string; date_to: string; to_check: string };
const NO_FILTERS: Filters = { q: "", transaction_type: "", category: "", date_from: "", date_to: "", to_check: "" };
type Props = { token: string; version: number; aiReady: boolean; onChanged: () => void };

export function TransactionsPanel({ token, version, aiReady, onChanged }: Props) {
  const [items, setItems] = useState<MoneyTransaction[] | null>(null);
  const [more, setMore] = useState(false);
  const [rules, setRules] = useState<MerchantRule[]>([]);
  const [filters, setFilters] = useState(NO_FILTERS);
  const [editing, setEditing] = useState<{ id: number; values: TransactionValues } | null>(null);
  const { busy, error, setError, showError, run } = useAction("The transactions could not be loaded.");
  const { job, setJob, active } = useAiJob<CategoryOutcome>(token, (finished, caught) => { if (caught) showError(caught); else if (finished?.status === "failed") setError(finished.error ?? "The categories could not be suggested."); });

  async function page(skip: number, limit: number) {
    const found = await moneyApi.transactions(token, { ...filters, skip, limit: limit + 1 });
    return { found: found.slice(0, limit), more: found.length > limit };
  }
  // Waits a moment while the person types, and ignores an answer for older filters.
  useEffect(() => {
    let current = true;
    const timer = window.setTimeout(() => {
      const count = Math.min(Math.max(items?.length ?? 0, PAGE), LARGEST_PAGE - 1);
      Promise.all([page(0, count), moneyApi.rules(token)])
        .then(([next, nextRules]) => { if (current) { setItems(next.found); setMore(next.more); setRules(nextRules); } })
        .catch((caught) => current && showError(caught));
    }, 250);
    return () => { current = false; window.clearTimeout(timer); };
  }, [token, version, filters]);

  const set = (change: Partial<Filters>) => { setFilters({ ...filters, ...change }); setItems(null); setEditing(null); };
  const showMore = () => void run(async () => { const next = await page(items?.length ?? 0, PAGE); setItems([...items ?? [], ...next.found]); setMore(next.more); });
  function save(event: FormEvent) {
    event.preventDefault();
    if (editing) void run(async () => { await moneyApi.updateTransaction(token, editing.id, payloadOf(editing.values)); setEditing(null); onChanged(); });
  }
  function remove(item: MoneyTransaction) {
    if (window.confirm(`Delete “${item.description}” (${money(item.amount, item.currency)})? This cannot be undone.`)) void run(async () => { await moneyApi.deleteTransaction(token, item.id); onChanged(); });
  }
  const suggestions = job?.status === "succeeded" ? job.result?.items ?? [] : [];

  return <section className="panel">
    <div className="panel-heading"><h2>Transactions</h2><button type="button" className="secondary-button" onClick={() => void run(() => moneyApi.export(token, filters.date_from, filters.date_to))}>Export CSV</button></div>
    <FieldError message={error}/>
    <div className="filter-row">
      <input type="search" aria-label="Search transactions" placeholder="Search" maxLength={100} value={filters.q} onChange={(event) => set({ q: event.target.value })}/>
      <select aria-label="Type" value={filters.transaction_type} onChange={(event) => set({ transaction_type: event.target.value })}><option value="">In and out</option><option value="expense">Money out</option><option value="income">Money in</option></select>
      <select aria-label="Category" value={filters.category} onChange={(event) => set({ category: event.target.value })}><option value="">All categories</option>{CATEGORIES.map((name) => <option key={name}>{name}</option>)}</select>
      <input type="date" aria-label="From date" value={filters.date_from} onChange={(event) => set({ date_from: event.target.value })}/>
      <input type="date" aria-label="To date" value={filters.date_to} onChange={(event) => set({ date_to: event.target.value })}/>
      <label className="check-label"><input type="checkbox" checked={!!filters.to_check} onChange={(event) => set({ to_check: event.target.checked ? "true" : "" })}/><span>Only records to check</span></label>
    </div>
    {filters.to_check && <p className="muted">These have a date in the future or a very large amount. Older imports could also swap day and month, for example 12 May for 5 December. That cannot be seen afterwards.</p>}
    {aiReady && <div className="action-row"><button type="button" className="secondary-button" disabled={busy || active} onClick={() => void run(async () => setJob(await aiApi.suggestCategories(token, null)))}>Suggest categories for unsure transactions</button></div>}
    {job && active && <AiProgress token={token} job={job} onChange={setJob} onError={showError} describe={categoryProgress}/>}
    {job?.status === "succeeded" && job.result && <Notice>{categoryNote(job.result)}</Notice>}
    {suggestions.length > 0 && <SuggestionList key={job?.id} items={suggestions} busy={busy} onAccept={(chosen) => void run(async () => {
      await moneyApi.acceptCategories(token, chosen.map(({ transaction_id, category, merchant }) => ({ transaction_id, category, merchant })));
      setJob(null);
      onChanged();
    })}/>}
    {!items ? !error && <Busy/> : items.length === 0 ? <Empty>No transactions match these filters.</Empty> : <div className="transaction-list">{items.map((item) => editing?.id === item.id
      ? <div className="transaction-edit" key={item.id}><form onSubmit={save}><div className="editable-grid"><TransactionFields values={editing.values} onChange={(values) => setEditing({ id: item.id, values })}/></div>
        <div className="action-row"><button className="primary-button" disabled={busy}>Save</button><button type="button" className="secondary-button" onClick={() => setEditing(null)}>Keep as it was</button><small>A category you change is remembered for this name.</small></div></form></div>
      : <div key={item.id}><span className={`money-icon ${item.transaction_type}`}>{item.transaction_type === "income" ? "+" : "−"}</span>
        <div><strong>{item.description}</strong><small>{[readableDate(item.transaction_date), categoryOrigin(item.category, item.category_source), item.merchant, item.updated_at && "edited"].filter(Boolean).join(" · ")}</small></div>
        <b>{item.transaction_type === "expense" ? "−" : "+"}{money(item.amount, item.currency)}</b>
        <div className="transaction-actions"><button type="button" className="icon-button" aria-label={`Edit ${item.description}`} onClick={() => setEditing({ id: item.id, values: valuesOf(item) })}>Edit</button><button type="button" className="icon-button danger" aria-label={`Delete ${item.description}`} disabled={busy} onClick={() => remove(item)}>×</button></div></div>)}</div>}
    {items && more && <div className="action-row"><button type="button" className="secondary-button" disabled={busy} onClick={showMore}>Show more</button><small>{items.length} shown</small></div>}
    {rules.length > 0 && <details><summary>Names NEXUS remembers ({rules.length})</summary><div className="compact-list">{rules.map((rule) => <div key={rule.id}><div><strong>{rule.name}</strong><small>{[rule.category, rule.repeats === true && "repeated payment", rule.repeats === false && "not a repeated payment"].filter(Boolean).join(" · ")}</small></div>
      <button type="button" className="danger-button" disabled={busy} onClick={() => void run(async () => { await moneyApi.deleteRule(token, rule.id); onChanged(); })}>Forget</button></div>)}</div></details>}
  </section>;
}
