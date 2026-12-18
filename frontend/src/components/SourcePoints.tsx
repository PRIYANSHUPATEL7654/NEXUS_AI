import type { SourcePoint } from "../module-types";
import { rememberQuote, sameWords, sourceHref } from "../lib/route";

/** Opens the document at the page of a quote. The quote itself never goes into the address. */
export function SourceLink({ documentId, page, quote, children }: {
  documentId: number; page: number | null; quote: string | null; children: string;
}) {
  const href = sourceHref(documentId, page);
  function open() {
    rememberQuote(href, quote);
    // The same address again would not open anything, for example after turning the page.
    if (window.location.hash === href) window.dispatchEvent(new HashChangeEvent("hashchange"));
  }
  return <a href={href} onClick={open}>{children}</a>;
}

export function placeOf(source: { page_number: number | null; section: string | null }): string {
  return source.page_number ? `page ${source.page_number}` : source.section ? `sheet ${source.section}` : "";
}

/** Shows statements, each with the words that support it and a link to their place. */
export function SourcePoints({ points, documentId }: { points: SourcePoint[]; documentId?: number }) {
  return <ol className="source-points">{points.map((point, index) => {
    const place = placeOf(point);
    const label = point.title ? `${point.title}${place && `, ${place}`}` : place ? `Open ${place}` : "Open in the document";
    const target = point.document_id ?? documentId;
    return <li key={index}>
      <p>{point.statement}</p>
      {!sameWords(point.statement, point.quote) && <blockquote>{point.quote}</blockquote>}
      {target !== undefined && <SourceLink documentId={target} page={point.page_number} quote={point.quote}>{label}</SourceLink>}
    </li>;
  })}</ol>;
}
