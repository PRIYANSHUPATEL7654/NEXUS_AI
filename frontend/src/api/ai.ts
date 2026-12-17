import type { Comparison, Difficulty, QuestionKind, SourcePoint, SuggestedCategory, SuggestedTopic, TutorAction } from "../module-types";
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
export type QuizOutcome = { added: number; asked: number; removed: number; skipped: number; no_code: boolean };
export type TutorRequest = { action: TutorAction; message?: string; question_id?: number };
export type MoneyAnswer = { answered: boolean; title: string; lines: string[]; explanation: string[]; removed: number };
/** An import is filled directly. For saved transactions, the items wait for the owner. */
export type CategoryOutcome = { looked_at: number; suggested: number; left: number; items?: SuggestedCategory[] };
type AiUsageSummary = { requests: number; failed: number; input_tokens: number; output_tokens: number; seconds: number };
export type AiUsage = { today: AiUsageSummary; last_seven_days: AiUsageSummary };

export type WorkAnswer = { answered: boolean; title: string; lines: string[] };
export type WorkPlanRequest = { objective?: string; document_id?: number; project_id?: number | null; target_date?: string | null; minutes_per_day: number };
export type PlanOutcome = { plan_id: number; tasks: number };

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
  writeQuiz: (token: string, topic: number, question_count: number, difficulty: Difficulty, kinds: QuestionKind[]) =>
    request<AiJob<QuizOutcome>>(`/ai/topics/${topic}/quiz`, { method: "POST", body: JSON.stringify({ question_count, difficulty, kinds }) }, token),
  askTutor: (token: string, topic: number, payload: TutorRequest) =>
    request<AiJob<{ message_id: number }>>(`/ai/topics/${topic}/tutor`, { method: "POST", body: JSON.stringify(payload) }, token),
  suggestPlan: (token: string, goal: number, text: string, days: number) =>
    request<AiJob<{ topics: SuggestedTopic[]; label: string }>>(`/ai/goals/${goal}/plan`, { method: "POST", body: JSON.stringify({ request: text, days }) }, token),
  suggestCategories: (token: string, batch_id: number | null) =>
    request<AiJob<CategoryOutcome>>("/ai/money/categories", { method: "POST", body: JSON.stringify({ batch_id }) }, token),
  askMoney: (token: string, question: string, currency: string) =>
    request<AiJob<MoneyAnswer>>("/ai/money/ask", { method: "POST", body: JSON.stringify({ question, currency }) }, token),
  explainMonth: (token: string, year: number, month: number, currency: string) =>
    request<AiJob<MoneyAnswer>>("/ai/money/explain", { method: "POST", body: JSON.stringify({ year, month, currency }) }, token),
  planWork: (token: string, payload: WorkPlanRequest) =>
    request<AiJob<PlanOutcome>>("/ai/work/plan", { method: "POST", body: JSON.stringify(payload) }, token),
  splitTask: (token: string, task: number) => request<AiJob<PlanOutcome>>(`/ai/work/tasks/${task}/steps`, { method: "POST" }, token),
  askWork: (token: string, question: string, minutes_per_day: number) =>
    request<AiJob<WorkAnswer>>("/ai/work/ask", { method: "POST", body: JSON.stringify({ question, minutes_per_day }) }, token),
  cancel: (token: string, id: number) => request<AiJob<unknown>>(`/ai/jobs/${id}/cancel`, { method: "POST" }, token),
  job: <Result>(token: string, id: number) => request<AiJob<Result>>(`/ai/jobs/${id}`, {}, token),
};
