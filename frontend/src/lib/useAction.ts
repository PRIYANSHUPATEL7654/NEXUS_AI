import { useState } from "react";

/** Runs a request while remembering whether it is busy and why it failed. */
export function useAction(fallback = "The request failed.") {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const showError = (caught: unknown) => setError(caught instanceof Error ? caught.message : fallback);

  async function run(action: () => Promise<unknown>) {
    setBusy(true);
    setError("");
    try { await action(); } catch (caught) { showError(caught); } finally { setBusy(false); }
  }

  return { busy, error, setError, showError, run };
}
