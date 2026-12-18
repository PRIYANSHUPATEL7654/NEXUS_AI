import { useState } from "react";

import { aiApi, type AiJob } from "../api/ai";

type Props = { token: string; job: AiJob<unknown>; onChange: (job: AiJob<never>) => void; onError: (error: unknown) => void;
  /** Says what a step means. Without it, steps are parts of a document. */
  describe?: (done: number, total: number) => string };

/** Shows how far a waiting or running AI request is, and lets the person stop it. */
export function AiProgress({ token, job, onChange, onError, describe }: Props) {
  const [stopping, setStopping] = useState(false);
  const progress = job.status === "running" ? job.result as { done?: number; total?: number } | null : null;

  async function stop() {
    setStopping(true);
    try { onChange(await aiApi.cancel(token, job.id) as AiJob<never>); } catch (caught) { onError(caught); } finally { setStopping(false); }
  }

  return <div className="inline-busy ai-progress" role="status">
    <span className="loader"/>
    <span>{job.status === "queued" ? "Waiting for local AI…"
      : progress?.total && describe ? describe(progress.done ?? 0, progress.total)
      : progress?.total ? `Reading part ${Math.min((progress.done ?? 0) + 1, progress.total)} of ${progress.total} on this computer. A long document can take several minutes.`
      : "Working on this computer. This can take a minute."}</span>
    <button type="button" className="secondary-button" disabled={stopping} onClick={() => void stop()}>Stop</button>
  </div>;
}
