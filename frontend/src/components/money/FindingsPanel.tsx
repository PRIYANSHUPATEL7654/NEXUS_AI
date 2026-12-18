import { useEffect, useState } from "react";

import { moneyApi } from "../../api/modules";
import { useAction } from "../../lib/useAction";
import type { MoneyEstimate, MoneyFindings } from "../../module-types";
import { Busy, Empty, FieldError, money, readableDate } from "../ModuleUi";

const FULL_MONTHS = 3;

function Change({ name, before, now, currency }: { name: string; before: string; now: string; currency: string }) {
  const difference = Number(now) - Number(before);
  return <div><div><strong>{name}</strong><small>{money(before, currency)} → {money(now, currency)}</small></div><b>{difference > 0 ? "+" : ""}{money(difference, currency)}</b></div>;
}

function Range({ name, estimate, currency }: { name: string; estimate: MoneyEstimate; currency: string }) {
  return <div><div><strong>{name}</strong><small>Middle: {money(estimate.middle, currency)}</small></div><b>{money(estimate.low, currency)} to {money(estimate.high, currency)}</b></div>;
}

export function FindingsView({ findings, busy, onDecide }: { findings: MoneyFindings; busy: boolean; onDecide: (key: string, repeats: boolean) => void }) {
  const { currency, comparison, repeated, unusual, rising, saving } = findings;
  const missing = FULL_MONTHS - findings.full_months;
  const tooShort = <Empty>Not enough history yet. {missing} more finished {missing === 1 ? "month is" : "months are"} needed.</Empty>;
  return <>
    <div className="two-panel">
      <section className="panel"><div className="panel-heading"><h2>Changes</h2></div>
        {!comparison.comparable ? <Empty>This month and the month before both need records.</Empty> : <>
          <p className="muted">{comparison.same_days ? `The first ${Number(comparison.last.slice(8))} days of this month, compared with the same days of the month before.` : "This month compared with the month before."}</p>
          <div className="compact-list"><Change name="All spending" before={comparison.spent_before} now={comparison.spent_now} currency={currency}/>{comparison.changes.map((item) => <Change key={item.category} name={item.category} {...item} currency={currency}/>)}</div></>}
        {rising.map((item) => <p key={item.category}>{item.category} grew three months in a row: {item.amounts.map((amount) => money(amount, currency)).join(" → ")}.</p>)}</section>
      <section className="panel"><div className="panel-heading"><h2>Estimate</h2></div>
        {!findings.this_month || !findings.next_month ? tooShort : <>
          <p className="muted">A range from your last {findings.this_month.months.length} finished months, not a promise. New or one-time costs are not in it.</p>
          <div className="compact-list"><Range name="Spending at the end of this month" estimate={findings.this_month} currency={currency}/><Range name="Spending next month" estimate={findings.next_month} currency={currency}/>
            {saving && <div><div><strong>Left over in a middle month</strong><small>{money(saving.income, currency)} in, {money(saving.expenses, currency)} out</small></div><b>{money(saving.left, currency)}</b></div>}</div></>}</section>
    </div>
    <div className="two-panel">
      <section className="panel"><div className="panel-heading"><h2>Repeated payments</h2>{repeated.length > 0 && <span>about {money(findings.repeated_per_month, currency)} a month</span>}</div>
        <p className="muted">The same name, a similar amount and a regular gap, at least three times.</p>
        {repeated.length === 0 ? <Empty>None found.</Empty> : <div className="compact-list">{repeated.map((item) => <div key={item.key}>
          <div><strong>{item.name}</strong><small>{money(item.amount, currency)} {item.rhythm} · {item.stopped ? `stopped, last paid ${readableDate(item.last_paid)}` : `next expected ${readableDate(item.next_expected)}`}{item.confirmed && " · confirmed by you"}</small></div>
          <div className="transaction-actions">{!item.confirmed && <button type="button" className="icon-button" disabled={busy} aria-label={`Yes, ${item.name} repeats`} onClick={() => onDecide(item.key, true)}>Yes</button>}<button type="button" className="icon-button danger" disabled={busy} aria-label={`No, ${item.name} does not repeat`} onClick={() => onDecide(item.key, false)}>No</button></div></div>)}</div>}</section>
      <section className="panel"><div className="panel-heading"><h2>Unusual payments this month</h2></div>
        <p className="muted">More than three times the middle of at least five earlier payments in the same category.</p>
        {unusual.length === 0 ? <Empty>No payment stands out.</Empty> : <div className="compact-list">{unusual.map((item) => <div key={item.transaction_id}><div><strong>{item.description}</strong><small>{readableDate(item.day)} · {item.times} times your usual {item.category} payment of {money(item.usual, currency)}</small></div><b>{money(item.amount, currency)}</b></div>)}</div>}</section>
    </div>
  </>;
}

export function FindingsPanel({ token, currency, version }: { token: string; currency: string; version: number }) {
  const [findings, setFindings] = useState<MoneyFindings | null>(null);
  const { busy, error, showError, run } = useAction("The findings could not be loaded.");
  const refresh = async () => setFindings(await moneyApi.findings(token, currency));
  useEffect(() => { refresh().catch(showError); }, [token, currency, version]);
  return <><FieldError message={error}/>{findings ? <FindingsView findings={findings} busy={busy} onDecide={(key, repeats) => void run(async () => { await moneyApi.decideRepeated(token, key, repeats); await refresh(); })}/> : !error && <Busy/>}</>;
}
