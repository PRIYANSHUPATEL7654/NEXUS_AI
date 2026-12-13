import { useEffect, useState } from "react";

import { aiApi, type AiStatus, type AiUsage, type CheckResult } from "../api/ai";
import { ApiError } from "../api/client";
import { useAiJob } from "../lib/useAiJob";

function countCalls(count: number) {
  return `${count} ${count === 1 ? "model call" : "model calls"}`;
}

export function LocalAiPanel({ token }: { token: string }) {
  const [status, setStatus] = useState<AiStatus | null>(null);
  const [usage, setUsage] = useState<AiUsage | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  function showError(caught: unknown) {
    setError(caught instanceof ApiError ? caught.message : "Could not reach the local AI settings.");
  }

  async function refresh() {
    const [nextStatus, nextUsage] = await Promise.all([aiApi.status(token), aiApi.usage(token)]);
    setStatus(nextStatus);
    setUsage(nextUsage);
  }

  useEffect(() => { refresh().catch(showError); }, [token]);

  const { job, setJob, active } = useAiJob<CheckResult>(token, (_, caught) => {
    if (caught) showError(caught); else refresh().catch(showError);
  });

  async function run(action: () => Promise<unknown>) {
    setBusy(true);
    setError("");
    try {
      await action();
      await refresh();
    } catch (caught) {
      showError(caught);
    } finally {
      setBusy(false);
    }
  }

  const outcome = job?.status === "succeeded" ? job.result?.message : job?.status === "cancelled" ? "The test was cancelled." : job?.error;

  return <section className="panel local-ai" aria-labelledby="local-ai-title">
    <div className="panel-heading"><h2 id="local-ai-title">Local AI</h2>{status && <span className="status-pill">{status.consented ? "Allowed by you" : "Not allowed"}</span>}</div>
    {error && <div className="notice error" role="alert">{error}</div>}
    {!status ? !error && <p>Checking local AI…</p> : <>
      <p role="status"><strong>{status.message}</strong>{status.model && ` Model: ${status.model}.`}</p>
      <ul>
        <li>AI runs only on the computer that runs NEXUS. Nothing is sent to an outside AI company.</li>
        <li>If you allow it, AI reads your saved documents to answer questions, write summaries, find details such as dates and amounts, and explain differences. It prepares search data from each document, now and when you add more.</li>
        <li>Summaries and details that you ask for are saved in your account. Answers are saved only when you choose to keep one. You can delete all of them.</li>
        <li>If you stop allowing it, running requests stop and the search data is deleted. Your documents, summaries, details and saved answers stay until you delete them.</li>
        <li>Your text and the answers are never written to usage records.</li>
        <li>AI can be wrong. It never changes your records by itself.</li>
        <li>Everything else in NEXUS works without AI.</li>
      </ul>
      <div className="local-ai-actions">
        {status.consented
          ? <button type="button" className="secondary-button" disabled={busy} onClick={() => run(() => aiApi.withdrawConsent(token))}>Stop allowing AI</button>
          : <button type="button" className="primary-button" disabled={busy} onClick={() => run(() => aiApi.giveConsent(token, status.consent_version))}>Allow local AI</button>}
        {status.consented && status.available && <button type="button" className="secondary-button" disabled={busy || active} onClick={() => run(async () => setJob(await aiApi.startCheck(token)))}>{active ? "Testing…" : "Test local AI"}</button>}
      </div>
      {outcome && <p role="status">{outcome}</p>}
      {usage && <dl className="connection-list">
        <div><dt>Today</dt><dd>{countCalls(usage.today.requests)}, {usage.today.failed} failed</dd></div>
        <div><dt>Last 7 days</dt><dd>{countCalls(usage.last_seven_days.requests)}, {usage.last_seven_days.input_tokens + usage.last_seven_days.output_tokens} tokens, {usage.last_seven_days.seconds} seconds</dd></div>
      </dl>}
    </>}
  </section>;
}
