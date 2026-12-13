import { useEffect, useRef, useState } from "react";

import { knowledgeApi } from "../api/modules";
import { findQuote } from "../lib/route";
import type { DocumentPart } from "../module-types";
import { placeOf } from "./SourcePoints";

export type OpenSource = { page: number | null; quote: string | null };

/** Returns the part to open: the one that holds the quote, else the asked page, else the first. */
export function partToOpen(parts: DocumentPart[], source: OpenSource): number {
  const holds = (part: DocumentPart) => source.quote !== null && findQuote(part.text, source.quote) !== null;
  const samePage = parts.findIndex((part) => source.page !== null && part.page_number === source.page);
  if (samePage >= 0) return samePage;
  return Math.max(0, parts.findIndex(holds));
}

/** Shows the saved text of a document one page at a time and marks a quoted source. */
export function DocumentReader({ token, documentId, source }: { token: string; documentId: number; source: OpenSource | null }) {
  const [parts, setParts] = useState<DocumentPart[] | null>(null);
  const [position, setPosition] = useState(0);
  const [open, setOpen] = useState(source !== null);
  const [error, setError] = useState("");
  const mark = useRef<HTMLElement>(null);
  const box = useRef<HTMLDetailsElement>(null);

  useEffect(() => { if (source) setOpen(true); }, [source]);

  useEffect(() => {
    if (!open || parts) return;
    let current = true;
    knowledgeApi.parts(token, documentId)
      .then((next) => { if (current) setParts(next); })
      .catch((caught) => current && setError(caught instanceof Error ? caught.message : "The text could not be opened."));
    return () => { current = false; };
  }, [open, parts, token, documentId]);

  useEffect(() => { if (parts && source) setPosition(partToOpen(parts, source)); }, [parts, source]);

  const part = parts?.[position];
  const found = part && source?.quote && (source.page === null || part.page_number === source.page) ? findQuote(part.text, source.quote) : null;
  const marked = found !== null;

  useEffect(() => {
    if (source && parts) (mark.current ?? box.current)?.scrollIntoView({ block: "center" });
  }, [source, parts, marked]);

  return <details className="text-preview" ref={box} open={open} onToggle={(event) => setOpen(event.currentTarget.open)}>
    <summary>Read the document text</summary>
    {error && <p role="alert">{error}</p>}
    {!parts ? !error && <p>Opening…</p> : !part ? <p>This document has no text.</p> : <>
      {parts.length > 1 && <div className="page-controls">
        <button type="button" className="secondary-button" disabled={position === 0} onClick={() => setPosition(position - 1)}>Previous</button>
        <label>Go to<select value={position} onChange={(event) => setPosition(Number(event.target.value))}>
          {parts.map((item, index) => <option key={index} value={index}>{placeOf(item) || `part ${index + 1}`}</option>)}
        </select></label>
        <button type="button" className="secondary-button" disabled={position === parts.length - 1} onClick={() => setPosition(position + 1)}>Next</button>
      </div>}
      <pre tabIndex={0} aria-label="Document text">{found
        ? <>{part.text.slice(0, found[0])}<mark ref={mark}>{part.text.slice(found[0], found[1])}</mark>{part.text.slice(found[1])}</>
        : part.text}</pre>
    </>}
  </details>;
}
