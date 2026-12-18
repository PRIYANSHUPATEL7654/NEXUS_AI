import { useCallback, useEffect, useState, type FormEvent } from "react";

import type { AssistantAction } from "../api/assistant";
import { integrationsApi, type McpCall, type McpKey, type McpKeyCreated, type McpScope } from "../api/integrations";
import { useAction } from "../lib/useAction";
import { ActionCard } from "./assistant/ActionCard";
import { Empty, FieldError, Notice } from "./ModuleUi";

const SCOPES: Record<McpScope, string> = { read: "Read only", propose: "Read and propose changes" };
const SCOPE_HINT: Record<McpScope, string> = {
  read: "The app can look up your records.",
  propose: "The app can also suggest changes. Each one waits here for you to approve.",
};

const when = (value: string | null) => value ? new Date(value).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "never";

function keyState(key: McpKey): "revoked" | "expired" | "active" {
  if (key.revoked_at) return "revoked";
  return new Date(key.expires_at) <= new Date() ? "expired" : "active";
}

/** Keys for outside apps such as an MCP client, what they did, the changes they proposed, and the calendar file. */
export function ConnectionsPanel({ token }: { token: string }) {
  const [keys, setKeys] = useState<McpKey[]>([]);
  const [calls, setCalls] = useState<McpCall[]>([]);
  const [proposals, setProposals] = useState<AssistantAction[]>([]);
  const [created, setCreated] = useState<McpKeyCreated | null>(null);
  const [copied, setCopied] = useState(false);
  const [name, setName] = useState("");
  const [scope, setScope] = useState<McpScope>("read");
  const [days, setDays] = useState(30);
  const { busy, error, run } = useAction("Connections could not be loaded.");

  const load = useCallback(() => run(async () => {
    const [found, activity, proposed] = await Promise.all([
      integrationsApi.keys(token), integrationsApi.activity(token), integrationsApi.proposals(token),
    ]);
    setKeys(found); setCalls(activity); setProposals(proposed);
  }), [token]); // run changes on every render; loading again only matters when the account changes.
  useEffect(() => { void load(); }, [load]);

  const create = (event: FormEvent) => {
    event.preventDefault();
    void run(async () => {
      const made = await integrationsApi.createKey(token, name, scope, days);
      setCreated(made); setCopied(false); setName("");
      setKeys(await integrationsApi.keys(token));
    });
  };
  const revoke = (key: McpKey) => {
    if (!window.confirm(`Stop the key “${key.name}” now? Apps using it lose access at once.`)) return;
    void run(async () => { await integrationsApi.revokeKey(token, key.id); setKeys(await integrationsApi.keys(token)); });
  };
  const copy = async () => {
    if (!created) return;
    try { await navigator.clipboard.writeText(created.token); setCopied(true); } catch { setCopied(false); }
  };
  const keyName = (id: number | null) => keys.find((key) => key.id === id)?.name ?? "a removed key";
  const decided = (action: AssistantAction) => setProposals((current) => current.map((item) => item.id === action.id ? action : item));

  return <section className="panel connections-panel" aria-labelledby="connections-title">
    <h2 id="connections-title">Connections</h2>
    <p>Let an app on your computer, such as an AI assistant that supports MCP, use your NEXUS records through a key. A key can read, or read and propose changes. Nothing changes until you approve it below, and you can stop a key at any time.</p>
    <FieldError message={error}/>

    <h3>Calendar</h3>
    <p>Download due dates, learning goals and planned study as a calendar file to import into Google, Outlook or Apple Calendar. It holds titles and dates only, no amounts or notes. Import a new file to update it.</p>
    <button type="button" className="secondary-button" disabled={busy} onClick={() => void run(() => integrationsApi.calendar(token))}>Download calendar file (.ics)</button>

    <h3>MCP keys</h3>
    {created && <Notice kind="warning">
      <strong>Copy this key now. NEXUS will not show it again.</strong>
      <code className="key-reveal">{created.token}</code>
      <span className="action-row">
        <button type="button" className="secondary-button" onClick={() => void copy()}>{copied ? "Copied" : "Copy key"}</button>
        <button type="button" className="text-button" onClick={() => setCreated(null)}>I have saved it</button>
      </span>
    </Notice>}
    <form className="key-form" onSubmit={create}>
      <label>Name<input value={name} onChange={(event) => setName(event.target.value)} maxLength={80} placeholder="Desktop assistant" required/></label>
      <label>Access<select value={scope} onChange={(event) => setScope(event.target.value as McpScope)}>
        {Object.entries(SCOPES).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
      </select><small>{SCOPE_HINT[scope]}</small></label>
      <label>Lasts<select value={days} onChange={(event) => setDays(Number(event.target.value))}>
        {[7, 30, 90].map((value) => <option key={value} value={value}>{value} days</option>)}
      </select></label>
      <button className="primary-button" disabled={busy || !name.trim()}>Create key</button>
    </form>
    {keys.length === 0 ? <Empty>No keys yet.</Empty> : <ul className="key-list">
      {keys.map((key) => {
        const state = keyState(key);
        return <li key={key.id} className={`key-item key-${state}`}>
          <div><strong>{key.name}</strong> <code>{key.prefix}…</code> <span className={`record-status status-${state}`}>{state}</span></div>
          <small>{key.scope === "propose" ? "Reads and proposes" : "Reads only"} · last used {when(key.last_used_at)} · {state === "active" ? `expires ${when(key.expires_at)}` : state === "revoked" ? `stopped ${when(key.revoked_at)}` : "expired"}</small>
          {state === "active" && <button type="button" className="text-button danger-text" disabled={busy} onClick={() => revoke(key)}>Stop this key</button>}
        </li>;
      })}
    </ul>}

    <h3>Proposed by apps</h3>
    {proposals.length === 0 ? <Empty>No app has proposed a change.</Empty> : <ul className="proposal-list">
      {proposals.map((action) => <li key={action.id}>
        <strong>{action.summary}</strong> <small>from {keyName(action.mcp_key_id ?? null)} · {when(action.created_at)}</small>
        <ul>{action.changes.map((change) => <li key={change}>{change}</li>)}</ul>
        <ActionCard token={token} action={action} onDecided={decided}/>
      </li>)}
    </ul>}

    <h3>Recent app activity</h3>
    {calls.length === 0 ? <Empty>No app has used a key yet.</Empty> : <ul className="activity-list">
      {calls.map((call) => <li key={call.id} className={call.status === "failed" ? "activity-failed" : undefined}>
        <span>{call.operation === "mcp_propose" ? "Proposed" : "Read"} <code>{call.tool_name ?? "unknown"}</code> with {keyName(call.key_id)}</span>
        <small>{call.status === "failed" ? "refused · " : ""}{when(call.created_at)}</small>
      </li>)}
    </ul>}
    <button type="button" className="text-button" disabled={busy} onClick={() => void load()}>Refresh</button>
  </section>;
}
