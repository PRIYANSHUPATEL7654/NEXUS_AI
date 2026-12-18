export const routeKeys = ["dashboard", "knowledge", "learn", "money", "work", "intelligence", "search", "profile"] as const;
export type RouteKey = (typeof routeKeys)[number];

/** Returns null for hashes that are page anchors rather than app routes. */
export function routeFromHash(hash: string): RouteKey | null {
  if (hash && !hash.startsWith("#/")) return null;
  const value = hash.replace(/^#\//, "").split(/[/?]/)[0];
  return routeKeys.find((key) => key === value) ?? "dashboard";
}

export function documentIdFromHash(hash: string): number | null {
  const match = hash.match(/^#\/knowledge\/documents\/(\d+)(?:\?.*)?$/);
  return match ? Number(match[1]) : null;
}

export function pageFromHash(hash: string): number | null {
  const page = new URLSearchParams(hash.split("?")[1] || "").get("page");
  return page && /^\d+$/.test(page) ? Number(page) : null;
}

export function sourceHref(documentId: number, page: number | null): string {
  return `#/knowledge/documents/${documentId}${page ? `?page=${page}` : ""}`;
}

// A quote is private text, so it stays in memory and out of the address and browser history.
let opened = { href: "", quote: null as string | null };
export function rememberQuote(href: string, quote: string | null) { opened = { href, quote }; }
export function quoteFor(hash: string): string | null { return opened.href === hash ? opened.quote : null; }

/** Finds a quote even when line breaks or spaces differ. Returns its start and end. */
export function findQuote(text: string, quote: string): [number, number] | null {
  const words = quote.split(/\s+/).filter(Boolean).map((word) => word.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  const match = words.length ? new RegExp(words.join("\\s+")).exec(text) : null;
  return match ? [match.index, match.index + match[0].length] : null;
}

/** Reports whether a statement only repeats its quote, so it need not be shown twice. */
export function sameWords(statement: string, quote: string): boolean {
  const plain = (text: string) => text.split(/\s+/).filter(Boolean).join(" ").replace(/[.।]$/, "");
  return plain(statement) === plain(quote);
}

export function searchQueryFromHash(hash: string): string {
  return new URLSearchParams(hash.split("?")[1] || "").get("q")?.trim() || "";
}
