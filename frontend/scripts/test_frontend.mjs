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
  assert.match(found, /href="#\/knowledge\/documents\/7">Warranty, page 3</);
  assert.match(found, /Warranty, sheet Plan</);
  assert.match(found, /Only word search was used/);
  assert.match(found, /1 more point was hidden/);
  assert.doesNotMatch(found, /<img/, "document text is shown as text, never as a page element");

  const declined = render({ answered: false, message: "I could not find the answer in your documents.", removed: 0, search: "words", points: [] });
  assert.match(declined, /could not find the answer/);
  assert.doesNotMatch(declined, /blockquote|hid/);

  assert.doesNotMatch(renderToStaticMarkup(React.createElement(AskDocuments, { token: "private-token" })), /<form/, "no question box before AI is checked");
}

async function testReusableUiStates() {
  const components = await bundle("src/components/ModuleUi.tsx", "components");
  const errorMarkup = renderToStaticMarkup(React.createElement(components.Notice, { kind: "error" }, "Could not save"));
  assert.match(errorMarkup, /role="alert"/);
  assert.match(errorMarkup, /Could not save/);
  const statusMarkup = renderToStaticMarkup(React.createElement(components.Status, { value: "awaiting_review" }));
  assert.match(statusMarkup, /awaiting review/);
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
  console.log("5 frontend test groups passed");
} finally {
  fs.rmSync(outputRoot, { recursive: true, force: true });
}
