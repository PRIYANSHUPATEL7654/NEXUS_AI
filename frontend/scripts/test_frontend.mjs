import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { pathToFileURL } from "node:url";

import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { build } from "vite";


const projectRoot = process.cwd();
const outputRoot = fs.mkdtempSync(path.join(projectRoot, ".nexus-frontend-tests-"));

async function bundle(entry, name) {
  const outDir = path.join(outputRoot, name);
  await build({
    root: projectRoot,
    configFile: false,
    logLevel: "silent",
    build: {
      ssr: path.join(projectRoot, entry),
      outDir,
      emptyOutDir: true,
      rollupOptions: { output: { entryFileNames: "entry.mjs" } },
    },
  });
  return import(`${pathToFileURL(path.join(outDir, "entry.mjs")).href}?v=${Date.now()}`);
}

async function testApiClient() {
  const client = await bundle("src/api/client.ts", "client");
  let captured;
  globalThis.fetch = async (url, options) => {
    captured = { url: String(url), options };
    return new Response(JSON.stringify({ id: 1, timezone: "UTC" }), {
      status: 200, headers: { "Content-Type": "application/json" },
    });
  };
  await client.request("/profile/me", {}, "private-token");
  assert.equal(captured.options.headers.get("Authorization"), "Bearer private-token");
  assert.equal(captured.options.headers.get("Content-Type"), "application/json");

  await client.api.search("private-token", "Atlas plan", 12);
  assert.match(captured.url, /\/intelligence\/search\?q=Atlas%20plan&limit=12$/);
  await client.api.updateProfile("private-token", { preferred_currency: "INR" });
  assert.equal(captured.options.method, "PATCH");
  assert.equal(JSON.parse(captured.options.body).preferred_currency, "INR");

  await client.api.register({ name: "Synthetic", email: "a@example.com", age: 30, password: "synthetic-password" });
  assert.equal(typeof JSON.parse(captured.options.body).timezone, "string", "registration sends the browser timezone");

  globalThis.fetch = async () => new Response(JSON.stringify({ detail: "Validation failed" }), {
    status: 422, headers: { "Content-Type": "application/json" },
  });
  await assert.rejects(() => client.request("/profile/me"), (error) => error instanceof client.ApiError && error.status === 422 && error.message === "Validation failed");
}

async function testLocalAi() {
  const { aiApi } = await bundle("src/api/ai.ts", "ai");
  const calls = [];
  globalThis.fetch = async (url, options) => {
    calls.push([options.method || "GET", new URL(url).pathname, options.body, options.headers.get("Authorization")]);
    return new Response(null, { status: 204 });
  };
  await aiApi.giveConsent("private-token", "2026-12");
  await aiApi.withdrawConsent("private-token");
  await aiApi.startCheck("private-token");
  await aiApi.askDocuments("private-token", "When does it end?");
  assert.deepEqual(calls, [
    ["PUT", "/ai/consent", JSON.stringify({ version: "2026-12" }), "Bearer private-token"],
    ["DELETE", "/ai/consent", undefined, "Bearer private-token"],
    ["POST", "/ai/check", undefined, "Bearer private-token"],
    ["POST", "/ai/documents/ask", JSON.stringify({ question: "When does it end?" }), "Bearer private-token"],
  ]);

  const { LocalAiPanel } = await bundle("src/components/LocalAiPanel.tsx", "local-ai");
  const markup = renderToStaticMarkup(React.createElement(LocalAiPanel, { token: "private-token" }));
  assert.match(markup, /Checking local AI/);
  assert.doesNotMatch(markup, /Allow local AI/, "consent is not offered before its details are shown");
}

async function testDocumentAnswers() {
  const { AskDocuments, DocumentAnswerView } = await bundle("src/components/AskDocuments.tsx", "ask-documents");
  const render = (answer) => renderToStaticMarkup(React.createElement(DocumentAnswerView, { answer }));
  const point = { statement: "It ends in May.", quote: "<img src=x onerror=alert(1)> ends in May", document_id: 7, title: "Warranty", page_number: 3, section: null };

  const found = render({ answered: true, message: "", removed: 1, search: "words", points: [point, { ...point, page_number: null, section: "Plan" }] });
  assert.match(found, /href="#\/knowledge\/documents\/7\?page=3">Warranty, page 3</);
  assert.match(found, /Warranty, sheet Plan</);
  assert.match(found, /Only word search was used/);
  assert.match(found, /1 more point was hidden/);
  assert.doesNotMatch(found, /<img/, "document text is shown as text, never as a page element");

  const declined = render({ answered: false, message: "I could not find the answer in your documents.", removed: 0, search: "words", points: [] });
  assert.match(declined, /could not find the answer/);
  assert.doesNotMatch(declined, /blockquote|hid/);

  assert.doesNotMatch(renderToStaticMarkup(React.createElement(AskDocuments, { token: "private-token" })), /<form/, "no question box before AI is checked");
}

async function testDocumentLibrary() {
  const calls = [];
  globalThis.fetch = async (url, options) => {
    const address = new URL(url);
    calls.push([options.method || "GET", address.pathname + address.search, options.body && JSON.parse(options.body)]);
    return new Response(JSON.stringify({}), { status: 200 });
  };
  const { knowledgeApi } = await bundle("src/api/modules.ts", "modules");
  const { aiApi } = await bundle("src/api/ai.ts", "ai-library");
  await knowledgeApi.list("t", " lease ", 4);
  await knowledgeApi.setInCollection("t", 4, 7, false);
  await knowledgeApi.updateDetail("t", 5, { status: "accepted", due_date: "2027-03-05" });
  await aiApi.summarise("t", 7, "short");
  await aiApi.compare("t", 7, 8);
  await aiApi.cancel("t", 3);
  assert.deepEqual(calls, [
    ["GET", "/knowledge/documents?search=lease&collection_id=4&limit=100", undefined],
    ["DELETE", "/knowledge/collections/4/documents/7", undefined],
    ["PATCH", "/knowledge/details/5", { status: "accepted", due_date: "2027-03-05" }],
    ["POST", "/ai/documents/7/summary", { summary_type: "short" }],
    ["POST", "/ai/documents/compare", { first_id: 7, second_id: 8 }],
    ["POST", "/ai/jobs/3/cancel", undefined],
  ]);

  const element = (component, props) => renderToStaticMarkup(React.createElement(component, props));
  const { SummaryCard, coverageNote } = await bundle("src/components/DocumentSummaries.tsx", "summaries");
  const summary = { id: 1, document_id: 7, summary_type: "short", content: "• Rent", generation_method: "local_extractive_v1", created_at: "2026-12-13", details: null };
  const actions = { onDownload() {}, onDelete() {} };
  assert.match(element(SummaryCard, { summary, ...actions }), /Basic, without AI/);
  const details = { points: [{ statement: "Rent is 5.", quote: "<b>rent</b> is 5", page_number: 2, section: null }], removed: 1, more_deadlines: 2, skipped: 1, parts: 30, parts_read: 19, parts_failed: 1, last_page: 40 };
  const written = element(SummaryCard, { summary: { ...summary, details }, ...actions });
  assert.match(written, /Written by local AI/);
  assert.match(written, /href="#\/knowledge\/documents\/7\?page=2">Open page 2</);
  assert.doesNotMatch(written, /<b>/);
  assert.equal(coverageNote(details), "Only 19 of 30 parts were read, up to page 40. 1 could not be read by the model. 1 point was hidden because the document did not support it. 2 more deadlines did not fit. Use Find details to see every deadline found. 1 sentence looks written for an AI, not for you, and was skipped. Read the document to check.");

  const { DetailRow } = await bundle("src/components/DocumentDetails.tsx", "details");
  const deadline = { id: 1, document_id: 7, kind: "deadline", value: "03/04/2027", about: "", quote: "by 03/04/2027", page_number: null, section: null, due_date: null, status: "suggested" };
  const row = (change) => element(DetailRow, { detail: { ...deadline, ...change }, busy: false, onChange() {} });
  assert.match(row({}), /not clear/);
  assert.match(row({}), /disabled=""[^>]*>Keep</, "an unclear deadline cannot be kept without a date");
  assert.doesNotMatch(row({ due_date: "2027-04-03" }), /disabled|not clear/);
  assert.doesNotMatch(row({ due_date: "2027-04-03", status: "accepted" }), />Keep</);

  const { ComparisonView } = await bundle("src/components/DocumentCompare.tsx", "compare");
  const text = (quote) => ({ quote, page_number: null, section: null });
  const result = { first_title: "Old", second_title: "New", complete: false, only_in_first: [text("Gone")], only_in_second: [], differences: [{ kind: "numbers", first: text("Rent 5"), second: text("Rent 6"), explanation: null }] };
  const compared = element(ComparisonView, { result, firstId: 7, secondId: 8 });
  assert.match(compared, /1 changed sentence, 1 with a different number or date/);
  assert.match(compared, /Only in Old \(1\)/);
  assert.match(compared, /not complete/);
  assert.doesNotMatch(compared, /Explained by local AI/);
}

async function testLearn() {
  const calls = [];
  let status = 200;
  globalThis.fetch = async (url, options) => {
    const address = new URL(url);
    calls.push([options.method || "GET", address.pathname + address.search, options.body && JSON.parse(options.body)]);
    return new Response(JSON.stringify({ detail: "Not here" }), { status });
  };
  const { learnApi } = await bundle("src/api/modules.ts", "learn-modules");
  const { aiApi } = await bundle("src/api/ai.ts", "learn-ai");
  await learnApi.answer("t", 4, { answer_text: "thick stem" });
  await learnApi.markAnswer("t", 9, true);
  await learnApi.planChange("t", 2, "2027-04-30");
  await aiApi.writeQuiz("t", 3, 5, "hard", ["true_false"]);
  await aiApi.askTutor("t", 3, { action: "explain_mistake", question_id: 4 });
  status = 404;
  assert.equal(await learnApi.plan("t", 2), null, "a goal without a plan is not an error");
  status = 500;
  await assert.rejects(() => learnApi.plan("t", 2));
  assert.deepEqual(calls.slice(0, 5), [
    ["POST", "/learn/quiz/questions/4/answer", { answer_text: "thick stem" }],
    ["PATCH", "/learn/quiz/attempts/9", { is_correct: true }],
    ["GET", "/learn/goals/2/plan/change?end_date=2027-04-30", undefined],
    ["POST", "/ai/topics/3/quiz", { question_count: 5, difficulty: "hard", kinds: ["true_false"] }],
    ["POST", "/ai/topics/3/tutor", { action: "explain_mistake", question_id: 4 }],
  ]);

  const element = (component, props) => renderToStaticMarkup(React.createElement(component, props));
  const { QuestionCard, outcomeNote } = await bundle("src/components/learn/TopicQuiz.tsx", "learn-quiz");
  const question = { id: 1, topic_id: 3, kind: "multiple_choice", difficulty: "easy", question: "What is <b>green</b>?", options: ["Moss", "Sand"], generation_method: "local_ai:x", created_at: "2027-03-01", last_answer: null };
  const answer = { attempt_id: 1, question_id: 1, selected_option_index: 1, answer_text: null, correct_option_index: 0, right_answer: null, is_correct: false, self_marked: false, counts: true, explanation: "Because.", quote: "Moss is green.", document_id: 7, page_number: 2, section: null, attempted_at: "2027-03-01" };
  const card = (change, more) => element(QuestionCard, { question: { ...question, ...change }, number: 1, busy: false, onAnswer() {}, onMark() {}, onDelete() {}, ...more });
  assert.doesNotMatch(card({}), /correct|wrong|disabled|<b>/, "nothing is given away before an answer");
  const wrong = card({ last_answer: answer }, { onExplain() {} });
  assert.match(wrong, /class="correct"[^>]*>Moss</);
  assert.match(wrong, /class="wrong"[^>]*>Sand</);
  assert.match(wrong, /page=2">Open page 2</);
  assert.match(wrong, /Explain my mistake/);
  assert.doesNotMatch(card({ last_answer: answer }), /Explain my mistake/, "not offered without AI");
  const words = { kind: "short_answer", options: [] };
  assert.match(card(words), /<textarea/);
  const waiting = card({ ...words, last_answer: { ...answer, selected_option_index: null, correct_option_index: null, answer_text: "stem", right_answer: "thick stem", is_correct: null } });
  assert.match(waiting, /mark it yourself/);
  assert.match(waiting, /I was right/);
  assert.match(card({ last_answer: { ...answer, is_correct: true, counts: false } }), /does not change your score/);
  assert.equal(outcomeNote({ added: 1, asked: 5, removed: 2, skipped: 0, no_code: true }), "1 of 5 questions were added. 2 drafts were dropped because a check failed. The document has no code, so no coding questions were made.");

  const { MessageView } = await bundle("src/components/learn/TopicTutor.tsx", "learn-tutor");
  const details = { action: "ask", points: [], general: "<i>Mars</i> is red.", exercise: null, sample_answer: null, label: "General knowledge, not checked", skipped: 0, not_in_documents: true };
  const message = { id: 1, topic_id: 3, role: "tutor", content: "x", details, created_at: "2027-03-01" };
  const general = element(MessageView, { message });
  assert.match(general, /Your documents do not answer this/);
  assert.match(general, /class="unchecked"><strong>General knowledge, not checked<\/strong>/);
  assert.doesNotMatch(general, /<i>/);
  const sourced = element(MessageView, { message: { ...message, details: { ...details, general: null, label: null, not_in_documents: false, points: [{ statement: "Moss is green.", quote: "Moss is green", page_number: 2, section: null, document_id: 7, title: "Plants" }] } } });
  assert.match(sourced, /From your documents/);
  assert.doesNotMatch(sourced, /unchecked/);

  const { byWeek, Calendar, ChangeNotice } = await bundle("src/components/learn/StudyPlanPanel.tsx", "learn-plan");
  const session = (day, more) => ({ day, kind: "study", title: "Learn: Roots", minutes: 60, ...more });
  assert.deepEqual(byWeek([session("2027-03-03"), session("2027-03-09"), session("2027-03-10")], "2027-03-03").map((item) => [item.week, item.sessions.length]), [[1, 2], [2, 1]]);
  const calendar = element(Calendar, { sessions: [session("2027-03-03", { id: 1, topic_id: 1, status: "done", completed_at: "x" }), session("2027-03-04", { id: 2, topic_id: 1, status: "planned", completed_at: null })], start: "2027-03-03", today: "2027-03-04", onChange() {} });
  assert.match(calendar, /Week 1 · 1 of 2 done/);
  assert.match(calendar, /aria-label="Undo: /);
  assert.match(calendar, /aria-label="Skip: /);
  const change = { needed: true, reasons: ["2 sessions were missed."], end_date: "2027-03-20", problem: "There are too many topics", signature: null, sessions: [] };
  const problem = element(ChangeNotice, { change, busy: false, onEnd() {}, onAccept() {} });
  assert.match(problem, /too many topics/);
  assert.doesNotMatch(problem, /Use the new calendar/, "a plan that does not fit cannot be accepted");
  assert.equal(element(ChangeNotice, { change: { ...change, needed: false }, busy: false, onEnd() {}, onAccept() {} }), "");

  const { nested } = await bundle("src/components/learn/TopicPanel.tsx", "learn-topics");
  assert.deepEqual(nested([{ id: 1, parent_topic_id: null }, { id: 2, parent_topic_id: null }, { id: 3, parent_topic_id: 1 }]).map((item) => item.id), [1, 3, 2]);
}

async function testReusableUiStates() {
  const components = await bundle("src/components/ModuleUi.tsx", "components");
  const errorMarkup = renderToStaticMarkup(React.createElement(components.Notice, { kind: "error" }, "Could not save"));
  assert.match(errorMarkup, /role="alert"/);
  assert.match(errorMarkup, /Could not save/);
  const statusMarkup = renderToStaticMarkup(React.createElement(components.Status, { value: "awaiting_review" }));
  assert.match(statusMarkup, /awaiting review/);
  assert.match(components.monthLabel("2026-12"), /December.*2026|2026.*December/);
  assert.equal(components.monthLabel("not a month"), "not a month");
  const emptyMarkup = renderToStaticMarkup(React.createElement(components.Empty, null, "Nothing here"));
  assert.match(emptyMarkup, /empty-state/);
}

async function testRoutesAndDates() {
  const route = await bundle("src/lib/route.ts", "route");
  assert.equal(route.routeFromHash("#/money"), "money");
  assert.equal(route.routeFromHash("#/search?q=atlas"), "search");
  assert.equal(route.routeFromHash("#/unknown"), "dashboard");
  assert.equal(route.routeFromHash(""), "dashboard");
  assert.equal(route.routeFromHash("#main-content"), null, "page anchors must not change the route");
  assert.equal(route.routeFromHash("#/knowledge/documents/12"), "knowledge");
  assert.equal(route.documentIdFromHash("#/knowledge/documents/12"), 12);
  assert.equal(route.documentIdFromHash("#/knowledge"), null);
  const link = route.sourceHref(12, 3);
  assert.deepEqual([link, route.documentIdFromHash(link), route.pageFromHash(link)], ["#/knowledge/documents/12?page=3", 12, 3]);
  assert.equal(route.pageFromHash("#/knowledge/documents/12?page=x"), null);
  route.rememberQuote(link, "private words");
  assert.equal(route.quoteFor(link), "private words");
  assert.equal(route.quoteFor("#/knowledge/documents/13"), null, "a quote is only used for its own link");
  assert.deepEqual(route.findQuote("The rent\nis (₹5) a day", "rent is (₹5)"), [4, 16]);
  assert.equal(route.findQuote("The rent", ".*"), null);
  assert.equal(route.findQuote("The rent", "  "), null);
  assert.equal(route.sameWords("The rent is ₹5.", "The rent\nis ₹5"), true);
  assert.equal(route.sameWords("किराया ₹5 है।", "किराया ₹5 है"), true);
  assert.equal(route.sameWords("The rent is ₹5.", "The rent is ₹50"), false);
  assert.equal(route.searchQueryFromHash("#/search?q=Atlas%20plan"), "Atlas plan");

  const dates = await bundle("src/lib/dates.ts", "dates");
  const originalZone = process.env.TZ;
  try {
    process.env.TZ = "Asia/Kolkata";
    const earlyMorning = new Date("2026-12-11T20:00:00Z");
    assert.equal(dates.localDateString(earlyMorning), "2026-12-12", "early morning in India is already the next day");
    assert.equal(dates.browserTimezone(), "Asia/Kolkata", "the older name Asia/Calcutta is normalized");
    process.env.TZ = "America/New_York";
    assert.equal(dates.parseDate("2026-12-12").getDate(), 12);
  } finally {
    if (originalZone === undefined) delete process.env.TZ; else process.env.TZ = originalZone;
  }
}

async function testMoney() {
  const calls = [];
  globalThis.fetch = async (url, options) => {
    const address = new URL(url);
    calls.push([options.method || "GET", address.pathname + address.search, options.body && JSON.parse(options.body)]);
    return new Response(JSON.stringify({}), { status: 200 });
  };
  const { moneyApi } = await bundle("src/api/modules.ts", "money-modules");
  const { aiApi } = await bundle("src/api/ai.ts", "money-ai");
  await moneyApi.transactions("t", { q: "दूध", category: "", skip: 50, limit: 51 });
  await moneyApi.updateTransaction("t", 4, { category: "Food" });
  await moneyApi.setBudget("t", "All", 500, "INR");
  await moneyApi.decideRepeated("t", "netflix", false);
  await aiApi.suggestCategories("t", null);
  await aiApi.askMoney("t", "What did I spend?", "INR");
  assert.deepEqual(calls, [
    ["GET", `/money/transactions?q=${encodeURIComponent("दूध")}&skip=50&limit=51`, undefined],
    ["PATCH", "/money/transactions/4", { category: "Food" }],
    ["PUT", "/money/budgets", { category: "All", amount: 500, currency: "INR" }],
    ["PUT", "/money/repeated", { key: "netflix", repeats: false }],
    ["POST", "/ai/money/categories", { batch_id: null }],
    ["POST", "/ai/money/ask", { question: "What did I spend?", currency: "INR" }],
  ]);

  const render = (component, props) => renderToStaticMarkup(React.createElement(component, props));
  const { categoryOrigin, sameValues } = await bundle("src/components/money/TransactionFields.tsx", "money-fields");
  assert.equal(categoryOrigin("Food", "ai"), "Food (AI suggestion)");
  assert.equal(categoryOrigin("Other", null), "Other (unsure)");
  assert.equal(categoryOrigin("Other", "user"), "Other");
  const draft = { id: 1, transaction_date: "2026-12-05", description: "<b>Tea</b>", amount: "5.00", transaction_type: "expense", category: "Food", category_source: "word", merchant: null, warnings: ["Check it"], source_location: "row 4", possible_duplicate: true };
  assert.equal(sameValues({ ...draft, amount: "5" }, draft), true);
  assert.equal(sameValues({ ...draft, amount: "6" }, draft), false);

  const { DraftEditor, categoryNote } = await bundle("src/components/money/ImportPanel.tsx", "money-import");
  const editor = render(DraftEditor, { draft });
  assert.match(editor, /row 4 · Food \(known word\)/);
  assert.match(editor, /Possible duplicate/);
  assert.match(editor, /disabled=""[^>]*>Save correction/);
  assert.doesNotMatch(editor, /<b>Tea|%/);
  assert.equal(categoryNote({ looked_at: 5, suggested: 2, left: 1 }), "AI suggested a category for 2 of 5 unsure entries. 2 stayed unsure. 1 are left for the next request.");

  const { BudgetCard, GoalCard } = await bundle("src/components/money/BudgetsPanel.tsx", "money-budgets");
  const budget = { id: 1, category: "Food", currency: "INR", amount: "100.00", spent: "130.00", remaining: "-30.00", percent: 130, state: "over", estimate: null, pace: null };
  assert.match(render(BudgetCard, { budget }), /₹30\.00 over the limit/);
  assert.match(render(BudgetCard, { budget }), /width:100%/);
  const goal = { id: 1, name: "Laptop", currency: "INR", target_amount: "1000.00", saved_amount: "0.00", target_date: "2027-02-28", remaining: "1000.00", percent: 0, months_left: 3, per_month: "333.34" };
  assert.match(render(GoalCard, { goal }), /₹333\.34 a month is needed \(3 months left\)/);
  assert.match(render(GoalCard, { goal: { ...goal, months_left: 0, per_month: null } }), /date has passed/);

  const { FindingsView } = await bundle("src/components/money/FindingsPanel.tsx", "money-findings");
  const empty = { currency: "INR", today: "2026-12-14", full_months: 1, repeated: [], repeated_per_month: "0", unusual: [], rising: [], this_month: null, next_month: null, saving: null,
    comparison: { first: "2026-12-01", last: "2026-12-14", earlier_first: "2026-11-01", earlier_last: "2026-11-14", same_days: true, comparable: false, spent_before: "0", spent_now: "0", changes: [] } };
  assert.match(render(FindingsView, { findings: empty }), /Not enough history yet\. 2 more finished months are needed/);
  const full = render(FindingsView, { findings: { ...empty, comparison: { ...empty.comparison, comparable: true, spent_before: "100", spent_now: "150", changes: [{ category: "Food", before: "100", now: "150" }] } } });
  assert.match(full, /first 14 days of this month/);
  assert.match(full, /\+₹50\.00/);

  const { MoneyAnswerView, AskMoney } = await bundle("src/components/money/AskMoney.tsx", "money-ask");
  const answer = { answered: true, title: "Spending", lines: ["<i>x</i>: ₹5"], explanation: ["Food rose by ₹5."], removed: 1 };
  assert.match(render(MoneyAnswerView, { answer }), /calculated every amount.*Local AI wrote.*1 more sentence was hidden/s);
  assert.doesNotMatch(render(MoneyAnswerView, { answer }), /<i>x/);
  assert.doesNotMatch(render(MoneyAnswerView, { answer: { ...answer, answered: false } }), /calculated every amount/);
  assert.match(render(AskMoney, { token: "t", currency: "INR", ai: { available: true, consented: false } }), /needs your permission/);
  assert.doesNotMatch(render(AskMoney, { token: "t", currency: "INR", ai: null }), /<form/);

  const { Overview } = await bundle("src/pages/MoneyPage.tsx", "money-page");
  const analytics = { currency: "INR", income_total: "10", expense_total: "5", net_total: "5", transfers_in: "0", transfers_out: "7", transaction_count: 3, category_breakdown: [], monthly_trend: [], largest_expenses: [] };
  assert.match(render(Overview, { analytics }), /Transfers are not counted as income or expenses: ₹7\.00 out/);
}

async function testWork() {
  const calls = [];
  globalThis.fetch = async (url, options) => {
    const address = new URL(url);
    calls.push([options.method || "GET", address.pathname + address.search, options.body && JSON.parse(options.body)]);
    return new Response(JSON.stringify({}), { status: 200 });
  };
  const { workApi } = await bundle("src/api/modules.ts", "work-modules");
  const { aiApi } = await bundle("src/api/ai.ts", "work-ai");
  await workApi.insights("t", 180);
  await aiApi.planWork("t", { objective: "Build a portfolio website", project_id: null, target_date: "2027-01-31", minutes_per_day: 180 });
  await aiApi.splitTask("t", 9);
  await aiApi.askWork("t", "What is blocking me?", 120);
  assert.deepEqual(calls, [
    ["GET", "/work/insights?minutes_per_day=180", undefined],
    ["POST", "/ai/work/plan", { objective: "Build a portfolio website", project_id: null, target_date: "2027-01-31", minutes_per_day: 180 }],
    ["POST", "/ai/work/tasks/9/steps", undefined],
    ["POST", "/ai/work/ask", { question: "What is blocking me?", minutes_per_day: 120 }],
  ]);

  const render = (component, props) => renderToStaticMarkup(React.createElement(component, props));
  const { PlanReview } = await bundle("src/components/work/PlanReview.tsx", "work-review");
  const draft = (position, more) => ({
    id: position + 1, plan_import_id: 1, title: `Task ${position}`, description: null, priority: 3, complexity: 2, due_date: "2027-01-05",
    estimated_minutes_low: 30, estimated_minutes_high: 60, confidence: "0.5", source_location: null, warnings: [], position,
    milestone: "Design", depends_on: [], source_quote: null, due_date_source: "schedule", created_at: "2027-01-01", ...more,
  });
  const plan = {
    id: 1, project_id: null, file_id: null, import_job_id: null, status: "awaiting_review", proposed_project_title: "Bakery <b>site</b>",
    extraction_method: "local_ai_plan_v1", estimated_minutes_low: 90, estimated_minutes_high: 180, estimate_confidence: "low", assumptions: ["Dates are recommended by NEXUS.", "Deliverable: Order page"], warnings: [],
    source: "ai_document", objective: null, risks: ["Photos arrive late"], parent_task_id: null, approved_at: null, created_at: "2027-01-01",
    drafts: [draft(0, { source_quote: "The menu must be ready by 5 January 2027.", due_date_source: "document" }), draft(1, { depends_on: [0], milestone: "Build", warnings: ["Suggested by AI; the document does not say this"] })],
  };
  const review = render(PlanReview, { plan, onSave() {}, onDelete() {}, onApprove() {}, onCancel() {}, onClose() {} });
  assert.match(review, /Planned by local AI from a document/);
  assert.match(review, /<h3>Design<\/h3>.*<h3>Build<\/h3>/s);
  assert.match(review, /Date from the document/);
  assert.match(review, /Date recommended by NEXUS · After: Task 0/);
  assert.match(review, /“The menu must be ready by 5 January 2027\.”/);
  assert.match(review, /Photos arrive late/);
  assert.match(review, /<h3>Deliverables<\/h3><ul class="plain-list"><li>Order page<\/li>/);
  assert.doesNotMatch(review, /Deliverable: /);
  assert.match(review, /Approve and create tasks/);
  assert.doesNotMatch(review, /<b>/);
  const approved = render(PlanReview, { plan: { ...plan, status: "approved", source: "ai_steps" }, onSave() {}, onDelete() {}, onApprove() {}, onCancel() {}, onClose() {} });
  assert.doesNotMatch(approved, /Approve|Save draft/, "a finished plan cannot be changed");
}

async function testAssistant() {
  const calls = [];
  globalThis.fetch = async (url, options) => {
    const address = new URL(url);
    calls.push([options.method || "GET", address.pathname + address.search, options.body && JSON.parse(options.body)]);
    return new Response(options.method === "DELETE" ? null : JSON.stringify({}), { status: options.method === "DELETE" ? 204 : 200 });
  };
  const { assistantApi } = await bundle("src/api/assistant.ts", "assistant-api");
  await assistantApi.conversations("t", "rent & pets");
  await assistantApi.create("t");
  await assistantApi.send("t", 4, "And last month?");
  await assistantApi.rename("t", 4, "Spending");
  await assistantApi.remove("t", 4);
  await assistantApi.addMemory("t", "I prefer short answers");
  await assistantApi.updateMemory("t", 2, "I prefer examples");
  await assistantApi.removeMemory("t", 2);
  await assistantApi.actions("t", 4);
  await assistantApi.approve("t", 7);
  await assistantApi.approve("t", 8, "Write the outline");
  await assistantApi.reject("t", 9);
  assert.deepEqual(calls, [
    ["GET", "/assistant/conversations?q=rent%20%26%20pets", undefined],
    ["POST", "/assistant/conversations", {}],
    ["POST", "/assistant/conversations/4/messages", { message: "And last month?" }],
    ["PATCH", "/assistant/conversations/4", { title: "Spending" }],
    ["DELETE", "/assistant/conversations/4", undefined],
    ["POST", "/assistant/memory", { text: "I prefer short answers" }],
    ["PATCH", "/assistant/memory/2", { text: "I prefer examples" }],
    ["DELETE", "/assistant/memory/2", undefined],
    ["GET", "/assistant/actions?conversation_id=4", undefined],
    ["POST", "/assistant/actions/7/approve", { confirm: null }],
    ["POST", "/assistant/actions/8/approve", { confirm: "Write the outline" }],
    ["POST", "/assistant/actions/9/reject", undefined],
  ]);

  const render = (component, props) => renderToStaticMarkup(React.createElement(component, props));
  const { AssistantMessage } = await bundle("src/components/assistant/AssistantMessage.tsx", "assistant-message");
  const message = (details, content = "text") => ({ id: 2, role: "assistant", content, details, created_at: "2027-01-01" });
  const work = render(AssistantMessage, { message: message({ area: "work", understood: "What about Garden?", result: { answered: true, title: "Today", lines: ["Plant <b>seeds</b>", "Water"] } }), previous: "and Garden?" });
  assert.match(work, /Answered from your tasks · understood as “What about Garden\?”/);
  assert.match(work, /<li>Plant &lt;b&gt;seeds&lt;\/b&gt;<\/li>/);
  const same = render(AssistantMessage, { message: message({ area: "work", understood: "Today?", result: { answered: true, lines: ["One"] } }), previous: "Today?" });
  assert.doesNotMatch(same, /understood as/, "a question read as written is not repeated");
  const general = render(AssistantMessage, { message: message({ area: "general", result: { answered: true, lines: ["A function that calls itself."], label: "General answer from local AI, not from your records. It can be wrong." } }) });
  assert.match(general, /General answer<\/p><p>A function that calls itself\.<\/p>.*It can be wrong/s);
  const sources = render(AssistantMessage, { message: message({ area: "documents", result: { answered: true, points: [{ statement: "Pets are allowed.", quote: "pets are allowed", page_number: 2, section: null, document_id: 3, title: "Lease" }] } }) });
  assert.match(sources, /Pets are allowed\./);
  assert.match(sources, /Lease/);
  const remembered = render(AssistantMessage, { message: message({ area: "memory", memory: { saved: true, entry_id: 1, text: "x" }, result: { answered: true, title: "", lines: ["Noted: “x”."] } }) });
  assert.match(remembered, /<p class="chat-source">Memory<\/p><p>Noted: “x”\.<\/p>/);
  const parts = render(AssistantMessage, { message: message({ area: "work", result: { answered: true, lines: [], parts: [
    { area: "work", question: "Today?", result: { answered: true, title: "Work for today", lines: ["Outline", "Photos"] } },
    { area: "money", question: "Food?", result: { answered: true, title: "Spending", lines: ["₹450"] } },
  ] } }) });
  assert.match(parts, /Answered from your tasks · Today\?.*Answered from your money records · Food\?.*₹450/s);
  const action = (more) => ({ id: 3, conversation_id: 1, tool: "delete_task", access: "delete", summary: "Delete", changes: [], before: { title: "Write the outline" },
    status: "proposed", result: {}, created_at: "2027-01-01", decided_at: null, ...more });
  const proposal = message({ area: "action", result: { answered: true, title: "Delete the task “Write the outline”", lines: ["Cannot be undone"], action_id: 3, access: "delete" } });
  const destructive = render(AssistantMessage, { message: proposal, token: "t", action: action(), onDecided() {} });
  assert.match(destructive, /Proposed change/);
  assert.match(destructive, /Type “Write the outline” to delete it/);
  assert.match(destructive, /<button class="danger-button" disabled="">Delete<\/button>/, "deleting waits for the typed title");
  const write = render(AssistantMessage, { message: proposal, token: "t", action: action({ access: "write" }), onDecided() {} });
  assert.match(write, /<button class="primary-button">Approve<\/button>/);
  assert.doesNotMatch(write, /Type “/);
  const done = render(AssistantMessage, { message: proposal, token: "t", action: action({ status: "failed", result: { error: "The task changed." } }), onDecided() {} });
  assert.match(done, /Nothing was changed\. The task changed\./);
  assert.doesNotMatch(done, /Approve|Delete<\/button>/);
  const mine = render(AssistantMessage, { message: { id: 1, role: "user", content: "Hi <script>", details: {}, created_at: "2027-01-01" } });
  assert.match(mine, /class="chat-turn mine"><p>Hi &lt;script&gt;<\/p>/);
}

async function testConnections() {
  const calls = [];
  globalThis.fetch = async (url, options = {}) => {
    const address = new URL(url);
    calls.push([options.method || "GET", address.pathname + address.search, options.body && JSON.parse(options.body)]);
    return new Response(JSON.stringify([]), { status: 200 });
  };
  const { integrationsApi } = await bundle("src/api/integrations.ts", "integrations-api");
  await integrationsApi.keys("t");
  await integrationsApi.createKey("t", "Desktop app", "propose", 30);
  await integrationsApi.revokeKey("t", 3);
  await integrationsApi.activity("t");
  await integrationsApi.proposals("t");
  assert.deepEqual(calls, [
    ["GET", "/integrations/mcp-keys", undefined],
    ["POST", "/integrations/mcp-keys", { name: "Desktop app", scope: "propose", days: 30 }],
    ["POST", "/integrations/mcp-keys/3/revoke", undefined],
    ["GET", "/integrations/mcp-activity?limit=20", undefined],
    ["GET", "/assistant/actions?source=mcp&limit=20", undefined],
  ]);
  const { ConnectionsPanel } = await bundle("src/components/ConnectionsPanel.tsx", "connections-panel");
  const html = renderToStaticMarkup(React.createElement(ConnectionsPanel, { token: "t" }));
  assert.match(html, /Download calendar file \(\.ics\)/);
  assert.match(html, /Nothing changes until you approve it below/);
  assert.match(html, /<option value="read" selected="">Read only<\/option>/);
  assert.match(html, /The app can look up your records\./);
  assert.doesNotMatch(html, /nxk_/, "no key is shown before one is made");
}

try {
  await testApiClient();
  console.log("PASS frontend API client contracts and validation errors");
  await testReusableUiStates();
  console.log("PASS frontend reusable loading/error/empty/status components");
  await testRoutesAndDates();
  console.log("PASS frontend routes and local dates");
  await testLocalAi();
  console.log("PASS frontend local AI consent requests");
  await testDocumentAnswers();
  console.log("PASS frontend document answers with sources");
  await testDocumentLibrary();
  console.log("PASS frontend summaries, details, collections and comparison");
  await testLearn();
  console.log("PASS frontend quizzes, tutor and study plans");
  await testMoney();
  console.log("PASS frontend money review, budgets, findings and answers");
  await testWork();
  console.log("PASS frontend work insights, AI plans and plan review");
  await testAssistant();
  console.log("PASS frontend assistant conversations, memory, answers and approvals");
  await testConnections();
  console.log("PASS frontend connections: MCP keys, app proposals and the calendar file");
  console.log("11 frontend test groups passed");
} finally {
  fs.rmSync(outputRoot, { recursive: true, force: true });
}
