import { useCallback, useEffect, useState } from "react";

import { aiApi, type AiStatus } from "../api/ai";
import { moneyApi } from "../api/modules";
import { useAuth } from "../auth/AuthContext";
import { AskMoney } from "../components/money/AskMoney";
import { BudgetsPanel } from "../components/money/BudgetsPanel";
import { FindingsPanel } from "../components/money/FindingsPanel";
import { ImportPanel } from "../components/money/ImportPanel";
import { AddTransaction, TransactionsPanel } from "../components/money/TransactionsPanel";
import { Empty, FieldError, Tabs, money, monthLabel, readableDate } from "../components/ModuleUi";
import type { MoneyAnalytics } from "../module-types";

type MoneyTab = "overview" | "transactions" | "import" | "budgets" | "findings" | "ask";
const TABS: [MoneyTab, string][] = [["overview", "Overview"], ["transactions", "Transactions"], ["import", "Import"], ["budgets", "Budgets and goals"], ["findings", "Findings"], ["ask", "Ask"]];

export function Overview({ analytics }: { analytics: MoneyAnalytics }) {
  const show = (value: string) => money(value, analytics.currency);
  const largest = Math.max(...analytics.category_breakdown.map((item) => Number(item.total)), 1);
  const transfers = Number(analytics.transfers_in) > 0 || Number(analytics.transfers_out) > 0;
  return <>
    <section className="metric-grid">
      <div className="metric-card income"><small>Income</small><strong>{show(analytics.income_total)}</strong></div>
      <div className="metric-card expense"><small>Expenses</small><strong>{show(analytics.expense_total)}</strong></div>
      <div className="metric-card"><small>Net</small><strong>{show(analytics.net_total)}</strong></div>
      <div className="metric-card"><small>Transactions</small><strong>{analytics.transaction_count}</strong></div>
    </section>
    {transfers && <p className="muted">Transfers are not counted as income or expenses: {show(analytics.transfers_out)} out, {show(analytics.transfers_in)} in.</p>}
    <div className="two-panel">
      <div className="panel"><div className="panel-heading"><h2>Spending by category</h2></div>
        {analytics.category_breakdown.length === 0 ? <Empty>Add expenses to see them by category.</Empty> : <div className="bar-list">{analytics.category_breakdown.map((item) => <div key={item.category}><span>{item.category}</span><i style={{ width: `${Math.max(4, Number(item.total) / largest * 100)}%` }}/><strong>{show(item.total)}</strong></div>)}</div>}</div>
      <div className="panel"><div className="panel-heading"><h2>Months</h2></div>
        {analytics.monthly_trend.length === 0 ? <Empty>No months with records yet.</Empty> : <div className="compact-list">{[...analytics.monthly_trend].reverse().map((item) => <div key={item.month}><div><strong>{monthLabel(item.month)}</strong><small>Income {show(item.income)} · Expenses {show(item.expenses)}</small></div><b>{show(item.net)}</b></div>)}</div>}</div>
    </div>
    <div className="panel"><div className="panel-heading"><h2>Largest expenses</h2></div>
      {analytics.largest_expenses.length === 0 ? <Empty>No recorded expenses yet.</Empty> : <div className="compact-list">{analytics.largest_expenses.map((item) => <div key={item.id}><div><strong>{item.description}</strong><small>{readableDate(item.transaction_date)} · {item.category}</small></div><b>{money(item.amount, item.currency)}</b></div>)}</div>}</div>
  </>;
}

export function MoneyPage() {
  const { token } = useAuth();
  const [tab, setTab] = useState<MoneyTab>("overview");
  const [written, setWritten] = useState("INR");
  const [currency, setCurrency] = useState("INR");
  const [version, setVersion] = useState(0);
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [analytics, setAnalytics] = useState<MoneyAnalytics | null>(null);
  const [ai, setAi] = useState<AiStatus | null>(null);
  const [error, setError] = useState("");
  const changed = useCallback(() => setVersion((value) => value + 1), []);

  useEffect(() => {
    if (!token) return;
    let current = true;
    moneyApi.analytics(token, currency, from, to).then((next) => { if (current) { setAnalytics(next); setError(""); } })
      .catch((caught) => current && setError(caught instanceof Error ? caught.message : "Money could not be loaded."));
    return () => { current = false; };
  }, [token, currency, from, to, version]);
  // Money works without AI, so a failed check only hides the AI parts.
  useEffect(() => { if (token) aiApi.status(token).then(setAi).catch(() => setAi(null)); }, [token]);
  if (!token) return null;
  const aiReady = !!ai?.available && ai.consented;

  function chooseCurrency(value: string) {
    const code = value.toUpperCase().replace(/[^A-Z]/g, "");
    setWritten(code);
    if (code.length === 3) setCurrency(code);
  }

  return <section className="module-workspace money-workspace">
    <header className="page-heading compact"><div><p className="eyebrow">NEXUS MONEY</p><h1>Private money review</h1><p>Only data you enter or upload is used. NEXUS never asks for bank, UPI, SMS or brokerage access, and moves no money.</p></div>
      <label className="currency-picker"><span>Currency</span><input maxLength={3} value={written} onChange={(event) => chooseCurrency(event.target.value)} onBlur={() => setWritten(currency)}/></label></header>
    <FieldError message={error}/>
    <Tabs tabs={TABS} selected={tab} onSelect={setTab}/>
    {tab === "overview" && <div className="money-stack">
      <div className="filter-row"><label><span>From</span><input type="date" value={from} onChange={(event) => setFrom(event.target.value)}/></label><label><span>To</span><input type="date" value={to} onChange={(event) => setTo(event.target.value)}/></label></div>
      {analytics && <Overview analytics={analytics}/>}
    </div>}
    {/* These stay loaded while hidden, so unsaved corrections and AI requests are kept. */}
    <div className="money-stack" hidden={tab !== "transactions"}><AddTransaction token={token} currency={currency} onChanged={changed}/><TransactionsPanel token={token} version={version} aiReady={aiReady} onChanged={changed}/></div>
    <div className="money-stack" hidden={tab !== "import"}><ImportPanel token={token} currency={currency} aiReady={aiReady} onChanged={changed}/></div>
    <div className="money-stack" hidden={tab !== "ask"}><AskMoney token={token} currency={currency} ai={ai}/></div>
    {tab === "budgets" && <div className="money-stack"><BudgetsPanel token={token} currency={currency} version={version}/></div>}
    {tab === "findings" && <div className="money-stack"><FindingsPanel token={token} currency={currency} version={version}/></div>}
  </section>;
}
