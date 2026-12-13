import type { Comparison, SourcePoint } from "../module-types";
import { request } from "./client";

export type AiStatus = {
  code: string; available: boolean; message: string; model: string | null;
  consented: boolean; consent_version: string;
};
export type CheckResult = { correct: boolean; message: string };
export type DocumentAnswer = {
  answered: boolean; message: string; removed: number; search: "words" | "words_and_meaning";
  points: SourcePoint[];
};
export type DocumentIndex = { documents: number; passages: number; prepared_passages: number };
export type AiJob<Result> = {
  id: number; kind: string; status: "queued" | "running" | "succeeded" | "failed" | "cancelled";
  result: Result | null; error: string | null; created_at: string;
};
type AiUsageSummary = { requests: number; failed: number; input_tokens: number; output_tokens: number; seconds: number };
export type AiUsage = { today: AiUsageSummary; last_seven_days: AiUsageSummary };

export const aiApi = {
  status: (token: string) => request<AiStatus>("/ai/status", {}, token),
  usage: (token: string) => request<AiUsage>("/ai/usage", {}, token),
  giveConsent: (token: string, version: string) =>
    request<void>("/ai/consent", { method: "PUT", body: JSON.stringify({ version }) }, token),
  withdrawConsent: (token: string) => request<void>("/ai/consent", { method: "DELETE" }, token),
  startCheck: (token: string) => request<AiJob<CheckResult>>("/ai/check", { method: "POST" }, token),
  documents: (token: string) => request<DocumentIndex>("/ai/documents", {}, token),
  askDocuments: (token: string, question: string) =>
    request<AiJob<DocumentAnswer>>("/ai/documents/ask", { method: "POST", body: JSON.stringify({ question }) }, token),
  summarise: (token: string, id: number, summary_type: string) =>
    request<AiJob<{ summary_id: number }>>(`/ai/documents/${id}/summary`, { method: "POST", body: JSON.stringify({ summary_type }) }, token),
  findDetails: (token: string, id: number) =>
    request<AiJob<{ found: number; left_out?: number; skipped?: number; parts: number; parts_read: number }>>(`/ai/documents/${id}/details`, { method: "POST" }, token),
  compare: (token: string, first_id: number, second_id: number) =>
    request<AiJob<Comparison>>("/ai/documents/compare", { method: "POST", body: JSON.stringify({ first_id, second_id }) }, token),
  cancel: (token: string, id: number) => request<AiJob<unknown>>(`/ai/jobs/${id}/cancel`, { method: "POST" }, token),
  job: <Result>(token: string, id: number) => request<AiJob<Result>>(`/ai/jobs/${id}`, {}, token),
};
