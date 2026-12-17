import { useEffect, useState, type FormEvent } from "react";

import { moneyApi } from "../../api/modules";
import { useAction } from "../../lib/useAction";
import type { MoneyBudget, SavingsGoal } from "../../module-types";
import { Busy, Empty, FieldError, money, readableDate } from "../ModuleUi";
import { CATEGORIES } from "./TransactionFields";

const LIMITED = CATEGORIES.filter((name) => name !== "Transfer" && name !== "Salary");
const STATES: Record<MoneyBudget["state"], string> = { fine: "On track", nearly_used: "Nearly used", heading_over: "Likely to go over", over: "Over the limit" };

export function BudgetCard({ budget }: { budget: MoneyBudget }) {
  const show = (value: string) => money(value, budget.currency);
  const left = Number(budget.remaining);
  return <>
    <header><strong>{budget.category === "All" ? "All spending" : budget.category}</strong><span className={`record-status status-${budget.state}`}>{STATES[budget.state]}</span></header>
    <div className={`meter ${budget.state}`} role="img" aria-label={`${budget.percent}% used`}><i style={{ width: `${Math.min(100, budget.percent)}%` }}/></div>
    <p>{show(budget.spent)} of {show(budget.amount)} spent ({budget.percent}%). {left >= 0 ? `${show(budget.remaining)} left.` : `${show(String(-left))} over the limit.`}</p>
    {budget.estimate && <small>Estimate for the end of the month: {show(budget.estimate.low)} to {show(budget.estimate.high)}, from your last {budget.estimate.months.length} finished months.</small>}
    {budget.pace && <small>At the pace so far: {show(budget.pace)} by the end of the month.</small>}
  </>;
}

export function GoalCard({ goal }: { goal: SavingsGoal }) {
  const show = (value: string) => money(value, goal.currency);
  return <>
    <header><strong>{goal.name}</strong><span>{goal.percent}%</span></header>
    <div className="meter" role="img" aria-label={`${goal.percent}% saved`}><i style={{ width: `${goal.percent}%` }}/></div>
    <p>{show(goal.saved_amount)} of {show(goal.target_amount)} saved.{goal.target_date && ` Until ${readableDate(goal.target_date)}.`}</p>
    {Number(goal.remaining) === 0 ? <small>You reached this goal.</small>
      : goal.per_month ? <small>{show(goal.per_month)} a month is needed ({goal.months_left} {goal.months_left === 1 ? "month" : "months"} left).</small>
      : goal.months_left === 0 && <small>The date has passed. {show(goal.remaining)} is still missing.</small>}
  </>;
}

type Props = { token: string; currency: string; version: number };

export function BudgetsPanel({ token, currency, version }: Props) {
  const [budgets, setBudgets] = useState<MoneyBudget[] | null>(null);
  const [goals, setGoals] = useState<SavingsGoal[]>([]);
  const [category, setCategory] = useState("All");
  const [amount, setAmount] = useState("");
  const [goal, setGoal] = useState({ name: "", target_amount: "", target_date: "" });
  const [saved, setSaved] = useState<{ id: number; amount: string } | null>(null);
  const { busy, error, showError, run } = useAction("The budget could not be changed.");

  async function refresh() { const [nextBudgets, nextGoals] = await Promise.all([moneyApi.budgets(token, currency), moneyApi.goals(token)]); setBudgets(nextBudgets); setGoals(nextGoals); }
  useEffect(() => { refresh().catch(showError); }, [token, currency, version]);

  function saveBudget(event: FormEvent) {
    event.preventDefault();
    void run(async () => { setBudgets(await moneyApi.setBudget(token, category, Number(amount), currency)); setAmount(""); });
  }
  function saveGoal(event: FormEvent) {
    event.preventDefault();
    void run(async () => { await moneyApi.createGoal(token, { name: goal.name, target_amount: Number(goal.target_amount), target_date: goal.target_date || null, currency }); setGoal({ name: "", target_amount: "", target_date: "" }); await refresh(); });
  }
  function saveAmount(event: FormEvent) {
    event.preventDefault();
    if (saved) void run(async () => { await moneyApi.updateGoal(token, saved.id, { saved_amount: Number(saved.amount) }); setSaved(null); await refresh(); });
  }

  return <>
    <FieldError message={error}/>
    <div className="two-panel">
      <section className="panel"><div className="panel-heading"><h2>Monthly budgets</h2><span>{currency}</span></div>
        <p className="muted">A limit counts for every month until you change it. Transfers are not counted.</p>
        {!budgets ? !error && <Busy/> : budgets.length === 0 ? <Empty>No budget yet. Set the first one below.</Empty> : <div className="budget-list">{budgets.map((item) => <article key={item.id}><BudgetCard budget={item}/>
          <div className="action-row"><button type="button" className="secondary-button" onClick={() => { setCategory(item.category); setAmount(String(Number(item.amount))); }}>Change</button>
            <button type="button" className="danger-button" disabled={busy} onClick={() => window.confirm("Delete this budget?") && void run(async () => { await moneyApi.deleteBudget(token, item.id); await refresh(); })}>Delete</button></div></article>)}</div>}
        <form className="mini-form" onSubmit={saveBudget}><h3>Set a budget</h3><div className="form-grid two">
          <label><span>For</span><select value={category} onChange={(event) => setCategory(event.target.value)}><option value="All">All spending</option>{LIMITED.map((name) => <option key={name}>{name}</option>)}</select></label>
          <label><span>Limit per month ({currency})</span><input type="number" required min="0.01" step="0.01" value={amount} onChange={(event) => setAmount(event.target.value)}/></label></div>
          <button className="primary-button" disabled={busy}>Save budget</button></form></section>
      <section className="panel"><div className="panel-heading"><h2>Savings goals</h2></div>
        <p className="muted">You enter what you have saved. NEXUS moves no money.</p>
        {goals.length === 0 ? <Empty>No savings goal yet.</Empty> : <div className="budget-list">{goals.map((item) => <article key={item.id}><GoalCard goal={item}/>
          {saved?.id === item.id ? <form className="action-row" onSubmit={saveAmount}><input type="number" required min="0" step="0.01" aria-label={`Saved so far for ${item.name}`} value={saved.amount} onChange={(event) => setSaved({ id: item.id, amount: event.target.value })}/><button className="primary-button" disabled={busy}>Save</button><button type="button" className="secondary-button" onClick={() => setSaved(null)}>Keep as it was</button></form>
            : <div className="action-row"><button type="button" className="secondary-button" onClick={() => setSaved({ id: item.id, amount: String(Number(item.saved_amount)) })}>Update saved amount</button>
              <button type="button" className="danger-button" disabled={busy} onClick={() => window.confirm(`Delete the goal “${item.name}”?`) && void run(async () => { await moneyApi.deleteGoal(token, item.id); await refresh(); })}>Delete</button></div>}</article>)}</div>}
        <form className="mini-form" onSubmit={saveGoal}><h3>New goal</h3>
          <label><span>Name</span><input required minLength={2} maxLength={120} value={goal.name} onChange={(event) => setGoal({ ...goal, name: event.target.value })}/></label>
          <div className="form-grid two"><label><span>Target ({currency})</span><input type="number" required min="0.01" step="0.01" value={goal.target_amount} onChange={(event) => setGoal({ ...goal, target_amount: event.target.value })}/></label>
            <label><span>Until (optional)</span><input type="date" value={goal.target_date} onChange={(event) => setGoal({ ...goal, target_date: event.target.value })}/></label></div>
          <button className="primary-button" disabled={busy}>Save goal</button></form></section>
    </div>
  </>;
}
