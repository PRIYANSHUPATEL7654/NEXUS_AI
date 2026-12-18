import { useEffect, useState } from "react";

import { aiApi, type AiJob } from "../api/ai";

const POLL_MILLISECONDS = 2000;

/** Follows one AI request until it finishes. onEnd receives the finished job, or the error that stopped it. */
export function useAiJob<Result>(token: string, onEnd: (job: AiJob<Result> | null, error?: unknown) => void) {
  const [job, setJob] = useState<AiJob<Result> | null>(null);
  const active = job?.status === "queued" || job?.status === "running";

  useEffect(() => {
    if (!job || !active) return;
    let stopped = false;
    const timer = window.setTimeout(async () => {
      try {
        const next = await aiApi.job<Result>(token, job.id);
        if (stopped) return;
        setJob(next);
        if (next.status !== "queued" && next.status !== "running") onEnd(next);
      } catch (caught) {
        if (stopped) return;
        setJob(null);
        onEnd(null, caught);
      }
    }, POLL_MILLISECONDS);
    return () => { stopped = true; window.clearTimeout(timer); };
  }, [job, token]);

  return { job, setJob, active };
}
