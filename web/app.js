import { markupMap, resultBadge, runPanel, sourceView } from "./evidence.js";
import { initCaseIntake } from "./intake.js";
import { action, element, icon, modeLabels, statusLabels, timeElement } from "./ui.js";

const workspace = document.querySelector("#workspace");
const workArea = document.querySelector("#work-area");
const caseList = document.querySelector("#case-list");
const caseSelect = document.querySelector("#case-select");
const caseCount = document.querySelector("#case-count");
const railFoot = document.querySelector("#rail-foot");
const addCaseButton = document.querySelector("#add-case-button");
const engineBadge = document.querySelector("#engine-badge");
const engineLabel = document.querySelector("#engine-label");
const workflowSteps = Array.from(document.querySelectorAll("#workflow-steps li"));
const announcer = document.querySelector("#announcer");

const state = {
  cases: [],
  runs: [],
  engine: null,
  caseId: null,
  runId: null,
  view: "review",
  drafts: new Map(),
  openEditors: new Set(),
  pending: null,
  error: null,
};

const viewLabels = { review: "Review", source: "Source", history: "History" };

function liveMessage(message) {
  announcer.textContent = message;
}

function runForCase(caseId) {
  return state.runs.find((run) => run.caseId === caseId);
}

function replaceRun(run) {
  const index = state.runs.findIndex((savedRun) => savedRun.id === run.id);
  if (index === -1) state.runs.unshift(run);
  else state.runs[index] = run;
}

async function request(path, body) {
  const response = await fetch(path, body === undefined ? { cache: "no-store" } : {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  let payload;
  try {
    payload = await response.json();
  } catch {
    throw new Error("The workspace server returned an unreadable response.");
  }
  if (!response.ok) throw new Error(payload.error || `Workspace request failed (${response.status}).`);
  return payload;
}

function renderEngine() {
  const mode = state.engine?.mode;
  engineBadge.dataset.mode = mode || "unavailable";
  engineLabel.textContent = state.engine?.label || modeLabels[mode] || "Workspace offline";
  engineBadge.title = state.engine?.model || "";
}

function renderCaseList() {
  caseCount.textContent = state.cases.length ? String(state.cases.length) : "";
  railFoot.hidden = !state.cases.length;
  const list = element("ul", "case-list");
  const choices = [];
  for (const [index, item] of state.cases.entries()) {
    const wrapper = element("li");
    const button = action("", "case-option", () => {
      selectCase(item.id);
      document.querySelector(`[data-case-index="${index}"]`)?.focus({ preventScroll: true });
    });
    const label = element("span", "case-option-label");
    label.append(element("strong", "", item.title));
    label.append(element("small", "", item.component));
    button.append(label, icon("arrow"));
    button.dataset.caseIndex = index;
    if (item.id === state.caseId) button.setAttribute("aria-current", "true");
    wrapper.append(button);
    list.append(wrapper);
    const option = element("option", "", item.title);
    option.value = item.id;
    choices.push(option);
  }
  caseList.replaceChildren(list);
  caseSelect.replaceChildren(...choices);
  caseSelect.disabled = !choices.length;
  if (state.caseId) caseSelect.value = state.caseId;
}

function selectCase(caseId) {
  state.caseId = caseId;
  state.runId = runForCase(caseId)?.id ?? null;
  state.view = "review";
  render();
}

function renderWorkflow(run, pending) {
  const stepStates = ["", "", ""];
  if (run?.before?.length) stepStates[0] = "complete";
  if (!run) stepStates[0] = "active";
  if (run?.status === "proposed") stepStates[1] = "active";
  if (run?.status === "blocked") stepStates[1] = "stopped";
  if (run?.status === "verified" || run?.status === "failed") {
    if (run.events.some((event) => event.tool === "Approval")) {
      stepStates[1] = "complete";
      stepStates[2] = run.status === "verified" ? "complete" : "stopped";
    } else {
      stepStates[0] = "stopped";
    }
  }
  if (pending?.type === "analyze") stepStates.splice(0, 3, "active", "", "");
  if (pending?.type === "approve") stepStates.splice(0, 3, "complete", "complete", "active");

  for (const [index, step] of workflowSteps.entries()) {
    const value = stepStates[index];
    step.dataset.state = value;
    if (value === "active") step.setAttribute("aria-current", "step");
    else step.removeAttribute("aria-current");
    const badge = step.querySelector(".step-icon");
    badge.replaceChildren(value === "complete" ? icon("check") : String(index + 1).padStart(2, "0"));
    step.querySelector(".step-status")?.remove();
    if (value === "complete" || value === "stopped") {
      const note = element("span", "visually-hidden step-status", value === "complete" ? ", complete" : ", stopped");
      step.append(note);
    }
  }
}

function caseHeader(item) {
  const header = element("header", "case-header");
  const heading = element("div", "case-heading");
  const metadata = element("p", "case-metadata");
  const kindLabels = { challenge: "Challenge case", historical: "Historical case", local: "Local case" };
  metadata.append(element("span", "eyebrow", kindLabels[item.kind] || "Case"));
  if (item.pr != null && item.url) {
    try {
      const url = new URL(item.url);
      if (url.protocol === "https:" || url.protocol === "http:") {
        const link = element("a", "pr-link", `PR #${item.pr}`);
        link.href = url.href;
        link.append(icon("external"));
        metadata.append(link);
      }
    } catch {
      // A case can still be inspected without an upstream link.
    }
  }
  const title = element("h2", "case-title", item.title);
  title.id = "case-title";
  title.tabIndex = -1;
  heading.append(metadata, title);
  const nav = element("nav", "view-switcher");
  nav.setAttribute("aria-label", "Case views");
  for (const [view, label] of Object.entries(viewLabels)) {
    const button = action(label, "view-button", () => switchView(view));
    button.dataset.view = view;
    if (state.view === view) button.setAttribute("aria-current", "page");
    if (view === "history" && state.runs.length) {
      button.append(element("span", "history-count", String(state.runs.length)));
    }
    nav.append(button);
  }
  header.append(heading, nav);
  return header;
}

function switchView(view) {
  state.view = view;
  render();
  document.querySelector(`[data-view="${view}"]`)?.focus({ preventScroll: true });
}

function reportCard(item, pending) {
  const card = element("section", "report-card");
  const heading = element("h3", "panel-label");
  heading.append(icon("clipboard"), "Reported defect");
  const report = element("p", "report-text", item.report);
  const options = element("details", "report-editor");
  const summary = element("summary", "", "Use a custom report");
  const label = element("label", "field-label", "Defect report for the next run");
  label.htmlFor = "custom-report";
  const input = element("textarea", "report-input");
  input.id = "custom-report";
  input.name = "report";
  input.rows = 3;
  input.value = state.drafts.get(item.id) || "";
  input.placeholder = "Describe what happens and what you expected.";
  input.setAttribute("aria-describedby", "report-hint");
  input.addEventListener("input", () => state.drafts.set(item.id, input.value));
  const hint = element("p", "field-hint", "Leave blank to use the case report.");
  hint.id = "report-hint";
  options.open = state.openEditors.has(item.id);
  options.addEventListener("toggle", () => {
    if (options.open) state.openEditors.add(item.id);
    else state.openEditors.delete(item.id);
  });
  options.append(summary, label, input, hint);

  const labelText = pending?.type === "analyze" ? "Analyzing case…" : "Analyze case";
  const analyze = action(labelText, "button button-primary", () => analyzeCase(item), pending?.type === "analyze" ? undefined : "arrow");
  analyze.id = "analyze-case";
  analyze.disabled = Boolean(state.pending);
  if (pending?.type === "analyze") analyze.prepend(element("span", "spinner"));
  const buttonRow = element("div", "analyze-row");
  buttonRow.append(analyze);
  if (state.pending && !pending) buttonRow.append(element("small", "muted", "Another case is running."));
  card.append(heading, report, options);
  if (item.kind === "local" && state.engine?.mode !== "live") {
    card.append(element("p", "local-note", "A new report needs live SIE. Exact recorded reports can be replayed."));
  }
  card.append(buttonRow);
  return card;
}

function historyView() {
  const panel = element("section", "history-panel");
  panel.append(element("h3", "panel-label", "Workspace history"));
  if (!state.runs.length) {
    const empty = element("div", "history-empty");
    empty.append(element("p", "", "No runs yet."), element("p", "muted", "Analyze a case to save its report, decision, and browser evidence here."));
    empty.append(action("Return to review", "text-action", () => switchView("review"), "arrow"));
    panel.append(empty);
    return panel;
  }
  const list = element("ul", "history-list");
  for (const run of state.runs) {
    const item = state.cases.find((entry) => entry.id === run.caseId);
    if (!item) continue;
    const row = element("li");
    const open = action("", "history-item", () => {
      state.caseId = run.caseId;
      state.runId = run.id;
      state.view = "review";
      render();
      document.querySelector("#run-title")?.focus();
    });
    const information = element("span", "history-info");
    const meta = element("small");
    meta.append(timeElement(run.createdAt, true), element("span", "", modeLabels[run.engine] || run.engine));
    information.append(element("strong", "", item.title), meta);
    open.append(information, resultBadge(run), icon("arrow"));
    row.append(open);
    list.append(row);
  }
  panel.append(list);
  return panel;
}

function render() {
  try {
    sessionStorage.setItem("landmark.selection", JSON.stringify({
      caseId: state.caseId, runId: state.runId, view: state.view,
    }));
  } catch { /* Storage can be disabled by the browser. */ }
  renderEngine();
  renderCaseList();
  const item = state.cases.find((entry) => entry.id === state.caseId);
  const run = state.runs.find((entry) => entry.id === state.runId);
  const pending = state.pending?.caseId === state.caseId &&
    (state.pending.type === "analyze" || state.pending.runId === run?.id) ? state.pending : null;
  renderWorkflow(run, pending);
  if (!item) {
    const empty = element("div", "loading-surface");
    empty.append(element("h2", "", "No cases available"), element("p", "muted", "The workspace did not return any case excerpts."));
    workArea.replaceChildren(empty);
    return;
  }
  const children = [caseHeader(item)];
  if (state.error?.caseId === item.id) {
    const message = element("p", "error-banner", state.error.message);
    children.push(message);
  }
  if (state.view === "review") {
    const intake = element("div", "intake-grid");
    intake.append(reportCard(item, pending), markupMap(item, () => switchView("source")));
    children.push(intake);
    if (pending?.type === "analyze") {
      const progress = element("div", "progress-surface");
      progress.append(element("span", "spinner"), element("p", "", "Inspecting source, running the failing check, and ranking playbooks…"));
      children.push(progress);
    } else if (run) {
      children.push(runPanel(item, run, { pending, busy: Boolean(state.pending), onApprove: approveRun }));
    }
  } else if (state.view === "source") {
    children.push(sourceView(item));
  } else {
    children.push(historyView());
  }
  workArea.replaceChildren(...children);
}

function focusLost() {
  return document.activeElement === document.body;
}

async function analyzeCase(item) {
  if (state.pending) return;
  const report = state.openEditors.has(item.id) ? state.drafts.get(item.id)?.trim() : undefined;
  state.pending = { type: "analyze", caseId: item.id };
  state.error = null;
  render();
  liveMessage(`Analyzing ${item.title}.`);
  let success = false;
  try {
    const run = await request("/api/runs", { caseId: item.id, ...(report && { report }) });
    replaceRun(run);
    if (state.caseId === item.id) state.runId = run.id;
    liveMessage(`Analysis complete. ${statusLabels[run.status] || run.status}.`);
    success = true;
  } catch (error) {
    state.error = { caseId: item.id, message: `Analysis could not start. ${error.message}` };
    liveMessage(state.error.message);
  } finally {
    const returnFocus = focusLost() && state.caseId === item.id && state.view === "review";
    state.pending = null;
    renderKeepingFocus();
    if (returnFocus) document.querySelector(success ? "#run-title" : "#analyze-case")?.focus();
  }
}

async function approveRun(run) {
  if (state.pending || !run.digest || run.status !== "proposed") return;
  state.pending = { type: "approve", caseId: run.caseId, runId: run.id };
  state.error = null;
  render();
  liveMessage("Diff approved. Verifying in a fresh Chromium session.");
  let success = false;
  try {
    const verified = await request(`/api/runs/${encodeURIComponent(run.id)}/approve`, { digest: run.digest });
    replaceRun(verified);
    liveMessage(statusLabels[verified.status] || verified.status);
    success = true;
  } catch (error) {
    state.error = { caseId: run.caseId, message: `Approval could not be confirmed. ${error.message}` };
    try {
      replaceRun(await request(`/api/runs/${encodeURIComponent(run.id)}`));
    } catch {
      // Preserve the evidence already loaded when the refresh also fails.
    }
    liveMessage(state.error.message);
  } finally {
    const returnFocus = focusLost() && state.runId === run.id && state.view === "review";
    state.pending = null;
    renderKeepingFocus();
    if (returnFocus) (document.querySelector(success ? "#run-title" : "#approve-run") || document.querySelector("#run-title"))?.focus();
  }
}

function renderKeepingFocus() {
  const active = document.activeElement;
  const view = active?.dataset.view;
  const caseIndex = active?.dataset.caseIndex;
  const id = active?.id;
  const selection = active instanceof HTMLTextAreaElement ? [active.selectionStart, active.selectionEnd] : null;
  render();
  const next = id ? document.getElementById(id) : view ? document.querySelector(`[data-view="${view}"]`)
    : caseIndex !== undefined ? document.querySelector(`[data-case-index="${caseIndex}"]`) : null;
  next?.focus({ preventScroll: true });
  if (selection && next instanceof HTMLTextAreaElement) next.setSelectionRange(...selection);
}

async function loadWorkspace() {
  workspace.setAttribute("aria-busy", "true");
  const loading = element("div", "loading-surface");
  loading.append(element("p", "", "Loading the case library…"));
  workArea.replaceChildren(loading);
  try {
    const data = await request("/api/workspace");
    state.cases = data.cases;
    state.runs = data.runs;
    state.engine = data.engine;
    let saved;
    try { saved = JSON.parse(sessionStorage.getItem("landmark.selection")); } catch { /* Ignore stale data. */ }
    state.caseId = data.cases.find((item) => item.id === saved?.caseId)?.id ?? data.cases[0]?.id ?? null;
    state.runId = data.runs.find((run) => run.caseId === state.caseId && run.id === saved?.runId)?.id
      ?? runForCase(state.caseId)?.id ?? null;
    state.view = Object.hasOwn(viewLabels, saved?.view) ? saved.view : "review";
    addCaseButton.disabled = false;
    render();
  } catch (error) {
    const panel = element("section", "loading-surface");
    panel.append(element("h2", "", "Could not load the workspace"), element("p", "muted", error.message));
    panel.append(action("Try again", "button button-primary", loadWorkspace, "arrow"));
    workArea.replaceChildren(panel);
    engineBadge.dataset.mode = "unavailable";
    engineLabel.textContent = "Workspace offline";
    liveMessage("Could not load the workspace.");
  } finally {
    workspace.removeAttribute("aria-busy");
  }
}

caseSelect.addEventListener("change", () => selectCase(caseSelect.value));

initCaseIntake({
  createCase: (payload) => request("/api/cases", payload),
  onCreated(item) {
    if (!state.cases.some((entry) => entry.id === item.id)) state.cases.push(item);
    selectCase(item.id);
    document.querySelector("#case-title")?.focus();
    liveMessage(`Added ${item.title} to the case library.`);
  },
});

loadWorkspace();
