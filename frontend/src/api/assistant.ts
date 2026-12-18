import type { SourcePoint } from "../module-types";
import type { AiJob } from "./ai";
import { request } from "./client";

export type AssistantArea = "documents" | "money" | "work" | "learn" | "brief" | "general" | "action" | "not_possible" | "memory";
/** What one part of NEXUS answered. Documents give checked quotes; the other parts give lines that code wrote. */
export type AssistantResult = {
  answered: boolean; title?: string; lines?: string[]; explanation?: string[]; label?: string;
  points?: SourcePoint[]; message?: string; removed?: number;
  action_id?: number; access?: "write" | "delete";
  parts?: { area: AssistantArea; question: string; result: AssistantResult }[];
};
export type AssistantAction = {
  id: number; conversation_id: number | null; mcp_key_id?: number | null; tool: string; access: "write" | "delete"; summary: string; changes: string[];
  before: { title?: string }; status: "proposed" | "done" | "rejected" | "failed" | "expired"; result: Record<string, unknown>;
  created_at: string; decided_at: string | null;
};
export type AssistantDetails = {
  area?: AssistantArea; understood?: string; result?: AssistantResult;
  memory?: { saved: boolean; entry_id?: number; text?: string; reason?: string };
};
export type ConversationMessage = { id: number; role: "user" | "assistant"; content: string; details: AssistantDetails; created_at: string };
export type ConversationSummary = { id: number; title: string; created_at: string; updated_at: string; match: string | null };
export type Conversation = ConversationSummary & { messages: ConversationMessage[] };
export type MemoryEntry = { id: number; text: string; status: "active" | "suggested"; source: "user" | "assistant"; conversation_id: number | null; created_at: string; updated_at: string };

const json = (method: string, body?: unknown): RequestInit => ({ method, body: body === undefined ? undefined : JSON.stringify(body) });

export const assistantApi = {
  conversations: (token: string, q = "") => request<ConversationSummary[]>(`/assistant/conversations${q ? `?q=${encodeURIComponent(q)}` : ""}`, {}, token),
  create: (token: string) => request<Conversation>("/assistant/conversations", json("POST", {}), token),
  read: (token: string, id: number) => request<Conversation>(`/assistant/conversations/${id}`, {}, token),
  rename: (token: string, id: number, title: string) => request<Conversation>(`/assistant/conversations/${id}`, json("PATCH", { title }), token),
  remove: (token: string, id: number) => request<void>(`/assistant/conversations/${id}`, json("DELETE"), token),
  send: (token: string, id: number, message: string) =>
    request<AiJob<{ message_id: number; area: AssistantArea }>>(`/assistant/conversations/${id}/messages`, json("POST", { message }), token),
  memory: (token: string) => request<MemoryEntry[]>("/assistant/memory", {}, token),
  addMemory: (token: string, text: string) => request<MemoryEntry>("/assistant/memory", json("POST", { text }), token),
  updateMemory: (token: string, id: number, text: string) => request<MemoryEntry>(`/assistant/memory/${id}`, json("PATCH", { text }), token),
  removeMemory: (token: string, id: number) => request<void>(`/assistant/memory/${id}`, json("DELETE"), token),
  actions: (token: string, conversation_id?: number) =>
    request<AssistantAction[]>(`/assistant/actions${conversation_id ? `?conversation_id=${conversation_id}` : ""}`, {}, token),
  approve: (token: string, id: number, confirm?: string) => request<AssistantAction>(`/assistant/actions/${id}/approve`, json("POST", { confirm: confirm ?? null }), token),
  reject: (token: string, id: number) => request<AssistantAction>(`/assistant/actions/${id}/reject`, json("POST"), token),
};
