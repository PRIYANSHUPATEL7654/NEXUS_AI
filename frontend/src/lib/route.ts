export const routeKeys = ["dashboard", "knowledge", "learn", "money", "work", "intelligence", "search", "profile"] as const;
export type RouteKey = (typeof routeKeys)[number];

/** Returns null for hashes that are page anchors rather than app routes. */
export function routeFromHash(hash: string): RouteKey | null {
  if (hash && !hash.startsWith("#/")) return null;
  const value = hash.replace(/^#\//, "").split(/[/?]/)[0];
  return routeKeys.find((key) => key === value) ?? "dashboard";
}

export function documentIdFromHash(hash: string): number | null {
  const match = hash.match(/^#\/knowledge\/documents\/(\d+)$/);
  return match ? Number(match[1]) : null;
}

export function searchQueryFromHash(hash: string): string {
  return new URLSearchParams(hash.split("?")[1] || "").get("q")?.trim() || "";
}
