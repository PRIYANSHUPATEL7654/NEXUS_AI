import type { AssistantAction } from "./assistant";
import { download, request } from "./client";

export type McpScope = "read" | "propose";
export type McpKey = {
  id: number; name: string; prefix: string; scope: McpScope; created_at: string; expires_at: string;
  last_used_at: string | null; revoked_at: string | null;
};
/** Returned once, when the key is made. NEXUS keeps only a hash of the token. */
export type McpKeyCreated = McpKey & { token: string };
export type McpCall = { id: number; operation: "mcp" | "mcp_propose"; tool_name: string | null; status: "completed" | "failed"; key_id: number | null; created_at: string };

const json = (method: string, body?: unknown): RequestInit => ({ method, body: body === undefined ? undefined : JSON.stringify(body) });

export const integrationsApi = {
  keys: (token: string) => request<McpKey[]>("/integrations/mcp-keys", {}, token),
  createKey: (token: string, name: string, scope: McpScope, days: number) =>
    request<McpKeyCreated>("/integrations/mcp-keys", json("POST", { name, scope, days }), token),
  revokeKey: (token: string, id: number) => request<McpKey>(`/integrations/mcp-keys/${id}/revoke`, json("POST"), token),
  activity: (token: string) => request<McpCall[]>("/integrations/mcp-activity?limit=20", {}, token),
  proposals: (token: string) => request<AssistantAction[]>("/assistant/actions?source=mcp&limit=20", {}, token),
  calendar: (token: string) => download("/integrations/calendar.ics", token, "nexus.ics"),
};
