import { useEffect, useState } from "react";

import { aiApi } from "../api/ai";
import { knowledgeApi } from "../api/modules";
import { useAiJob } from "../lib/useAiJob";
import type { ComparedText, Comparison, KnowledgeDocument, RelatedDocument } from "../module-types";
import { AiProgress } from "./AiProgress";
import { FieldError } from "./ModuleUi";
import { SourceLink, placeOf } from "./SourcePoints";

function Side({ title, documentId, text }: { title: string; documentId: number; text: ComparedText }) {
  return <div><small>{title}</small><blockquote>{text.quote}</blockquote>
    <SourceLink documentId={documentId} page={text.page_number} quote={text.quote}>{`Open ${placeOf(text) || "in the document"}`}</SourceLink></div>;
}

export function ComparisonView({ result, firstId, secondId }: { result: Comparison; firstId: number; secondId: number }) {
  const numbers = result.differences.filter((item) => item.kind === "numbers").length;
  const same = !result.differences.length && !result.only_in_first.length && !result.only_in_second.length;
  return <div className="comparison" aria-live="polite">
    <p><strong>{same ? "No differences were found in the text." : `${result.differences.length} changed ${result.differences.length === 1 ? "sentence" : "sentences"}, ${numbers} with a different number or date.`}</strong></p>
    <ol>{result.differences.map((item, index) => <li key={index}>
      {item.explanation && <p>{item.explanation} <small>Explained by local AI</small></p>}
      <div className="two-panel"><Side title={result.first_title} documentId={firstId} text={item.first}/><Side title={result.second_title} documentId={secondId} text={item.second}/></div>
    </li>)}</ol>
    {([[result.first_title, result.only_in_first, firstId], [result.second_title, result.only_in_second, secondId]] as const).map(([title, texts, id], index) =>
      texts.length > 0 && <details key={index}><summary>Only in {title} ({texts.length})</summary><ul>{texts.map((text, place) => <li key={place}>
        {text.quote} <SourceLink documentId={id} page={text.page_number} quote={text.quote}>{`Open ${placeOf(text) || "in the document"}`}</SourceLink></li>)}</ul></details>)}
    {!result.complete && <p>These documents differ a lot or are long, so this list is not complete.</p>}
  </div>;
}

/** Shows the closest documents and compares the open one with another. */
export function DocumentCompare({ token, documentId, aiReady }: { token: string; documentId: number; aiReady: boolean }) {
  const [related, setRelated] = useState<RelatedDocument[]>([]);
  const [others, setOthers] = useState<KnowledgeDocument[]>([]);
  const [otherId, setOtherId] = useState<number | "">("");
  const [shown, setShown] = useState<{ result: Comparison; otherId: number } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const showError = (caught: unknown) => setError(caught instanceof Error ? caught.message : "The documents could not be compared.");

  useEffect(() => {
    let current = true;
    Promise.all([knowledgeApi.related(token, documentId), knowledgeApi.list(token)])
      .then(([nearest, all]) => { if (current) { setRelated(nearest); setOthers(all.filter((item) => item.id !== documentId)); } })
      .catch((caught) => current && showError(caught));
    return () => { current = false; };
  }, [token, documentId]);

  const { job, setJob, active } = useAiJob<Comparison>(token, (finished, caught) => {
    if (caught) showError(caught);
    else if (finished?.status === "succeeded" && finished.result) {
      const result = finished.result;
      setShown((current) => current && { ...current, result });
      if (!result.differences.some((item) => item.explanation)) setError("Local AI gave no explanation that the documents support.");
    } else if (finished?.error) setError(finished.error);
  });

  async function compare(id: number) {
    setBusy(true); setError(""); setJob(null); setShown(null); setOtherId(id);
    try { setShown({ result: await knowledgeApi.compare(token, documentId, id), otherId: id }); } catch (caught) { showError(caught); } finally { setBusy(false); }
  }

  async function explain(id: number) {
    setBusy(true); setError("");
    try { setJob(await aiApi.compare(token, documentId, id)); } catch (caught) { showError(caught); } finally { setBusy(false); }
  }

  if (others.length === 0 && !error) return null;
  const explained = shown?.result.differences.some((item) => item.explanation);
  return <section className="document-section" aria-labelledby="compare-title">
    <h3 id="compare-title">Closest documents and comparison</h3>
    <FieldError message={error}/>
    {related.length > 0 && <ul className="related-list">{related.map((item) => <li key={item.document_id}>
      <a href={`#/knowledge/documents/${item.document_id}`}>{item.title}</a>
      <button type="button" className="secondary-button" disabled={busy || active} aria-label={`Compare with ${item.title}`} onClick={() => void compare(item.document_id)}>Compare</button>
    </li>)}</ul>}
    {related.length > 0 && <small>Chosen by {related[0].method === "meaning" ? "similar meaning" : "shared words"}. The closest document may still be about something else.</small>}
    <div className="summary-controls">
      <label><span>Compare with</span><select value={otherId} onChange={(event) => setOtherId(Number(event.target.value) || "")}>
        <option value="">Choose a document</option>{others.map((item) => <option key={item.id} value={item.id}>{item.title}</option>)}
      </select></label>
      <button type="button" className="primary-button" disabled={!otherId || busy || active} onClick={() => otherId && void compare(otherId)}>Compare</button>
    </div>
    {shown && <ComparisonView result={shown.result} firstId={documentId} secondId={shown.otherId}/>}
    {shown && aiReady && !explained && !active && shown.result.differences.length > 0 && <button type="button" className="secondary-button" disabled={busy} onClick={() => void explain(shown.otherId)}>Explain the first changes with AI</button>}
    {job && active && <AiProgress token={token} job={job} onChange={setJob} onError={showError}/>}
  </section>;
}
