import { useState, type FormEvent } from "react";

import { assistantApi, type AssistantAction } from "../../api/assistant";
import { useAction } from "../../lib/useAction";
import { FieldError } from "../ModuleUi";

const OUTCOME: Record<Exclude<AssistantAction["status"], "proposed">, string> = {
  done: "Done.", rejected: "You rejected this. Nothing changed.", failed: "Nothing was changed.", expired: "This proposal expired. Nothing changed.",
};

/** A change the assistant proposed. Approving runs it; deleting asks for the title to be typed first. */
export function ActionCard({ token, action, onDecided }: { token: string; action: AssistantAction; onDecided: (action: AssistantAction) => void }) {
  const [confirm, setConfirm] = useState("");
  const { busy, error, run } = useAction("The decision could not be saved.");
  const destructive = action.access === "delete";
  const approve = (event: FormEvent) => { event.preventDefault(); void run(async () => onDecided(await assistantApi.approve(token, action.id, destructive ? confirm : undefined))); };
  const reject = () => void run(async () => onDecided(await assistantApi.reject(token, action.id)));

  if (action.status !== "proposed") {
    const failure = typeof action.result.error === "string" ? ` ${action.result.error}` : "";
    return <p className={`action-outcome outcome-${action.status}`} role="status">{OUTCOME[action.status]}{action.status === "failed" ? failure : ""}</p>;
  }
  return <form className={destructive ? "action-card destructive" : "action-card"} onSubmit={approve}>
    <FieldError message={error}/>
    {destructive && <><label htmlFor={`confirm-${action.id}`}>Type “{action.before.title}” to delete it</label>
      <input id={`confirm-${action.id}`} autoComplete="off" value={confirm} onChange={(event) => setConfirm(event.target.value)}/></>}
    <div className="action-row">
      <button className={destructive ? "danger-button" : "primary-button"} disabled={busy || (destructive && confirm.trim().toLowerCase() !== (action.before.title ?? "").trim().toLowerCase())}>
        {destructive ? "Delete" : "Approve"}</button>
      <button type="button" className="secondary-button" disabled={busy} onClick={reject}>Reject</button>
    </div>
  </form>;
}
