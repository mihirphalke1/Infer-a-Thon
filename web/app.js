import { resultBadge, runPanel, sourceView } from "./evidence.js";
import { action, element, icon, modeLabels, statusLabels, timeElement } from "./ui.js";
import { numberTicker } from "./motion.js";
import { showMetrics } from "./metrics.js";

const MISLEADING_REPORT = "Screen reader users cannot find the main title of this page when jumping by headings.";
const workspace = document.querySelector("#workspace");
const workArea = document.querySelector("#work-area");
const caseList = document.querySelector("#case-list");
const caseSelect = document.querySelector("#case-select");
const caseCount = document.querySelector("#case-count");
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
  // Runs started in this visit. Older saved runs stay in History, so each case opens ready to try.
  fresh: new Set(),
  siteDraft: "",
  checkDraft: { title: "My page", html: "", filename: "page.html" },
};

const viewLabels = { review: "Review", source: "Source", history: "History" };
const CHECK_PAGE = "check-page";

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
  const howModel = document.querySelector("#how-model");
  if (howModel && state.engine) {
    howModel.textContent = state.engine.model
      ? `${engineLabel.textContent}, ${state.engine.model}`
      : engineLabel.textContent;
  }
}

// "What you just watched": each run from this session, newest first, in plain words.
function renderSessionProof() {
  const list = document.querySelector("#session-runs");
  if (!list) return;
  const outcomes = {
    verified: (run) => (run.upstream?.identical ? "Fixed and proven, same as Bootstrap’s fix" : "Fixed and proven"),
    proposed: () => "Fix ready for approval",
    blocked: () => "Stopped and asked a person",
    failed: () => "Fix didn’t pass the recheck",
  };
  const sorted = [...state.runs].sort((a, b) => String(b.createdAt).localeCompare(String(a.createdAt)));
  const groups = [];
  for (const run of sorted) {
    const title = state.cases.find((entry) => entry.id === run.caseId)?.title || "Imported page";
    const outcome = run.mode === "scan" ? scanOutcome(run) : (outcomes[run.status] || (() => run.status))(run);
    const last = groups.at(-1);
    if (last && last.title === title && last.outcome === outcome) last.count += 1;
    else groups.push({ title, outcome, status: run.status, count: 1 });
  }
  const runs = groups.slice(0, 6);
  list.replaceChildren(...runs.map((group, index) => {
    const item = element("li");
    item.dataset.status = group.status;
    item.style.setProperty("--i", index);
    const text = element("span", "activity-text");
    text.append(element("strong", "", group.title), element("span", "activity-outcome", group.outcome));
    item.append(element("span", "activity-dot"), text);
    if (group.count > 1) item.append(element("span", "activity-count", `${group.count} times`));
    return item;
  }));
  document.querySelector("#session-empty").hidden = runs.length > 0;
}

function scanOutcome(run) {
  const findings = run.findings || [];
  const fixed = findings.filter((finding) => finding.fix).length;
  const person = findings.length - fixed;
  const plural = (count, word) => `${count} ${word}${count === 1 ? "" : "s"}`;
  if (run.status === "verified") return `Fixed ${plural(fixed, "problem")} and proved it${person ? `, ${person} left for a person` : ""}`;
  if (run.status === "proposed") return `${plural(fixed, "fix")} ready for approval`;
  if (run.status === "clean") return "Checked the page: no problems found";
  if (run.status === "reported") return `Reported ${plural(findings.length, "problem")}`;
  if (run.status === "failed") return "A fix didn’t pass the recheck";
  return `Found ${plural(findings.length, "problem")} that need a person`;
}

function renderCaseList() {
  caseCount.textContent = state.cases.length ? String(state.cases.length) : "";
  const list = element("ul", "case-list");
  const choices = [];
  const checkItem = element("li", "check-entry");
  const check = action("", "case-option check-option", () => {
    selectCase(CHECK_PAGE);
    document.querySelector("[data-check-page]")?.focus({ preventScroll: true });
  });
  check.dataset.checkPage = "true";
  const checkLabel = element("span", "case-option-label");
  checkLabel.append(element("strong", "", "Check a page or website"), element("small", "", "No bug report needed"));
  check.append(checkLabel, icon("arrow"));
  if (state.caseId === CHECK_PAGE) check.setAttribute("aria-current", "true");
  checkItem.append(check);
  list.append(checkItem);
  const checkChoice = element("option", "", "Check a page or website");
  checkChoice.value = CHECK_PAGE;
  choices.push(checkChoice);
  for (const [index, item] of state.cases.entries()) {
    const wrapper = element("li");
    const button = action("", "case-option", () => {
      selectCase(item.id);
      document.querySelector(`[data-case-index="${index}"]`)?.focus({ preventScroll: true });
    });
    const label = element("span", "case-option-label");
    label.append(element("strong", "", item.title));
    label.append(element("small", "", item.component));
    label.append(element("small", "case-page", `Page: ${item.page || item.sourcePath?.split("/").pop() || "unnamed"}`));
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
  state.runId = state.runs.find((run) => run.caseId === caseId && state.fresh.has(run.id))?.id ?? null;
  state.view = "review";
  render();
}

function renderWorkflow(run, pending) {
  const stepStates = ["", "", ""];
  if (run?.before?.length) stepStates[0] = "complete";
  if (!run) stepStates[0] = "active";
  if (run?.status === "proposed") stepStates[1] = "active";
  if (run?.status === "blocked" || run?.status === "reported") stepStates[1] = "stopped";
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
  const kindLabels = { challenge: "Challenge case", historical: "Historical case", local: "Local case", page: "Your page", site: "Report only" };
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

function pageCard(item, pending) {
  const card = element("section", "report-card");
  const heading = element("h3", "panel-label");
  const site = item.kind === "site";
  heading.append(icon("code"), site ? item.component : "Your page");
  card.append(heading, element("p", "report-text", site
    ? "Landmark checked a copy of this page with its code removed. It reports what it finds and never changes a live site."
    : "Landmark checks the whole page on its own. No bug report needed."));
  const busy = pending?.type === "scan";
  const run = action(busy ? "Checking the page…" : item.kind === "site" ? "Check this copy again" : "Check this page again", "button button-primary",
    () => scanCase(item), busy ? undefined : "arrow");
  run.id = "analyze-case";
  run.disabled = Boolean(state.pending);
  if (busy) run.prepend(element("span", "spinner"));
  const row = element("div", "analyze-row");
  row.append(run);
  card.append(row);
  return card;
}

function checkPageView() {
  const panel = element("section", "check-panel");
  panel.setAttribute("aria-labelledby", "check-title");
  const title = element("h2", "case-title", "Check a page or website");
  title.id = "check-title";
  title.tabIndex = -1;
  panel.append(title, element("p", "check-lead",
    "Landmark finds the accessibility problems on its own. Give it a web address for a report, or a page’s HTML to get fixes you can approve."));
  panel.append(siteForm());
  const form = element("form", "check-form");
  form.id = "check-form";
  form.noValidate = true;
  const nameLabel = element("label", "field-label", "Page name");
  nameLabel.htmlFor = "check-name";
  const name = element("input", "text-input");
  name.id = "check-name";
  name.name = "title";
  name.value = state.checkDraft.title;
  name.autocomplete = "off";
  name.addEventListener("input", () => { state.checkDraft.title = name.value; });
  const htmlLabel = element("label", "field-label", "The page’s HTML");
  htmlLabel.htmlFor = "check-html";
  const html = element("textarea", "report-input check-html");
  html.id = "check-html";
  html.name = "html";
  html.rows = 10;
  html.spellcheck = false;
  html.placeholder = "<!doctype html> …";
  html.value = state.checkDraft.html;
  html.setAttribute("aria-describedby", "check-hint");
  html.addEventListener("input", () => { state.checkDraft.html = html.value; });
  const hint = element("p", "field-hint", "Paste a page, choose an .html file, or use a sample, up to 5 MB. If the page contains scripts, Landmark checks a copy without them and gives you a report instead of a fixed file.");
  hint.id = "check-hint";
  const fileLabel = element("label", "file-pick");
  fileLabel.htmlFor = "check-file";
  fileLabel.append(icon("download"), element("span", "", "Choose an .html file"));
  const file = element("input", "visually-hidden");
  file.type = "file";
  file.id = "check-file";
  file.accept = ".html,.htm,text/html";
  file.addEventListener("change", async () => {
    const chosen = file.files?.[0];
    if (!chosen) return;
    state.checkDraft = { title: chosen.name.replace(/\.html?$/i, ""), html: await chosen.text(), filename: chosen.name };
    render();
    document.querySelector("#check-page")?.focus();
  });
  const loadSample = (filename, pageTitle, loaded) => async () => {
    try {
      const response = await fetch(`/samples/${filename}`, { cache: "no-store" });
      if (!response.ok) throw new Error(String(response.status));
      state.checkDraft = { title: pageTitle, html: await response.text(), filename };
      render();
      liveMessage(`Loaded ${loaded}. Press Check my page.`);
      document.querySelector("#check-page")?.focus();
    } catch {
      liveMessage("The sample page could not be loaded.");
    }
  };
  const sample = action("Use a sample page", "button button-outline", loadSample("newsletter.html", "Library newsletter signup", "the sample page"));
  sample.id = "load-sample";
  const real = element("div", "real-sites");
  real.append(element("p", "real-sites-lead", "Or try a real website, saved as it was served on 12 December 2026, with its scripts removed:"));
  const sites = element("div", "real-sites-buttons");
  for (const [filename, pageTitle, note, url, host] of [
    ["bootstrap-checkout.html", "Bootstrap checkout example", "Bootstrap’s official v5.2 checkout page",
      "https://getbootstrap.com/docs/5.2/examples/checkout/", "getbootstrap.com"],
    ["gov-uk.html", "GOV.UK home page", "The UK government’s main website", "https://www.gov.uk/", "www.gov.uk"],
    ["aakanksha-portfolio.html", "Aakanksha’s portfolio", "A personal site built with React", "https://www.aakankshasingh.tech/", "aakankshasingh.tech"],
  ]) {
    const site = element("div", "real-site-item");
    const button = action("", "real-site", loadSample(filename, pageTitle, `the ${pageTitle}`));
    button.dataset.sample = filename;
    button.append(element("strong", "", pageTitle), element("small", "", note));
    const link = element("a", "real-site-link", `Visit ${host}`);
    link.href = url;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.append(element("span", "visually-hidden", " (opens in a new tab)"));
    site.append(button, link);
    sites.append(site);
  }
  real.append(sites);
  const busy = state.pending?.type === "scan" && !state.pending.site;
  const submit = element("button", "button button-primary", busy ? "Checking the page…" : "Check my page");
  submit.type = "submit";
  submit.id = "check-page";
  submit.disabled = Boolean(state.pending);
  if (busy) submit.prepend(element("span", "spinner"));
  else submit.append(icon("arrow"));
  const actions = element("div", "check-actions");
  actions.append(submit, sample, fileLabel, file);
  form.append(nameLabel, name, htmlLabel, html, hint, actions, real);
  if (state.error?.caseId === CHECK_PAGE && !state.error.site) form.append(element("p", "error-banner", state.error.message));
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    checkPage();
  });
  panel.append(form);
  const what = element("ul", "check-list-what");
  for (const text of ["Form fields with no name", "Images with no description", "Links and buttons with no name",
    "Text that’s hard to read", "A missing page title or language", "A missing main heading"]) {
    what.append(element("li", "", text));
  }
  const aside = element("section", "next-card");
  aside.append(element("h3", "panel-label", "What it looks for"), what,
    element("p", "muted", "It connects form labels and sets the main title itself. For the rest it recommends a fix, and you decide."));
  panel.append(aside);
  return panel;
}

function reportCard(item, pending) {
  if (item.kind === "page" || item.kind === "site") return pageCard(item, pending);
  const card = element("section", "report-card");
  const heading = element("h3", "panel-label");
  heading.append(icon("clipboard"), "The bug, as someone reported it");
  const report = element("p", "report-text", item.report);
  const options = element("details", "report-editor");
  const summary = element("summary", "", "Describe the bug in your own words");
  const intro = element("p", "field-intro", "Replace the report above with your own. Landmark still checks your words against the real page: if they don’t match what the browser and the code find, it refuses to change anything.");
  const label = element("label", "field-label", "Your report");
  label.htmlFor = "custom-report";
  const input = element("textarea", "report-input");
  input.id = "custom-report";
  input.name = "report";
  input.rows = 3;
  input.value = state.drafts.get(item.id) || "";
  input.placeholder = "Describe what happens and what you expected.";
  input.setAttribute("aria-describedby", "report-hint");
  input.addEventListener("input", () => state.drafts.set(item.id, input.value));
  const hint = element("p", "field-hint", "Leave blank to use the report above.");
  hint.id = "report-hint";
  options.open = state.openEditors.has(item.id);
  options.addEventListener("toggle", () => {
    if (options.open) state.openEditors.add(item.id);
    else state.openEditors.delete(item.id);
  });
  options.append(summary, intro, label, input, hint);
  if (item.kind === "historical" && item.id !== "checkout") {
    const lie = element("button", "button button-outline lie-button", "Try a misleading report");
    lie.type = "button";
    lie.addEventListener("click", () => {
      input.value = MISLEADING_REPORT;
      state.drafts.set(item.id, input.value);
      input.focus();
    });
    options.append(lie, element("p", "field-hint", "It describes a different bug, a missing main title, so you can watch Landmark refuse to be fooled."));
  }

  const labelText = pending?.type === "analyze" ? "Working on it…" : "Find and fix this bug";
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

function nextSteps() {
  const card = element("section", "next-card");
  card.append(element("h3", "panel-label", "What happens when you press the button"));
  const list = element("ol", "next-steps");
  for (const [title, text] of [
    ["It finds the bug", "Landmark opens the page in a real browser and confirms the problem."],
    ["Three checks must agree", "If they don’t, it stops and asks a person."],
    ["You approve the change", "You see the exact lines first. Nothing changes without you."],
    ["It proves the fix", "A fresh browser checks the page again before anything is saved."],
  ]) {
    const row = element("li");
    row.append(element("strong", "", title), element("span", "", text));
    list.append(row);
  }
  card.append(list);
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
      state.fresh.add(run.id);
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
  renderSessionProof();
  renderCaseList();
  if (state.caseId === CHECK_PAGE) {
    renderWorkflow(null, null);
    const children = [checkPageView()];
    if (state.pending?.type === "scan" && state.pending.caseId === CHECK_PAGE) children.push(scanProgress(state.pending.site));
    workArea.replaceChildren(...children);
    return;
  }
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
    intake.append(reportCard(item, pending));
    if (run || pending) intake.classList.add("is-compact");
    else intake.append(nextSteps());
    children.push(intake);
    if (pending?.type === "scan") {
      children.push(scanProgress());
    } else if (pending?.type === "analyze") {
      const progress = element("div", "progress-surface");
      const steps = element("ol", "progress-steps");
      for (const text of ["Opening the page in a real browser", "Checking that the bug is really there", "Choosing a fix and asking the other checks"]) {
        steps.append(element("li", "", text));
      }
      progress.append(element("span", "spinner"), steps);
      children.push(progress);
    } else if (run) {
      children.push(runPanel(item, run, { pending, busy: Boolean(state.pending), onApprove: approveRun, onApply: applySuggestions }));
    }
  } else if (state.view === "source") {
    children.push(sourceView(item));
  } else {
    children.push(historyView());
  }
  workArea.replaceChildren(...children);
}

function scanProgress(site = false) {
  const progress = element("div", "progress-surface");
  const steps = element("ol", "progress-steps");
  for (const text of [...(site ? ["Opening the website in a locked-down browser", "Saving a copy with all its code removed"] : ["Opening the page in a real browser"]), "Looking for common accessibility problems", site ? "Recommending a fix for each one" : "Writing safe fixes for the ones it can fix"]) {
    steps.append(element("li", "", text));
  }
  progress.append(element("span", "spinner"), steps);
  return progress;
}

function siteForm() {
  const form = element("form", "check-form site-form");
  form.id = "site-form";
  form.noValidate = true;
  const label = element("label", "field-label", "A website’s address");
  label.htmlFor = "site-url";
  const row = element("div", "site-row");
  const input = element("input", "text-input");
  input.id = "site-url";
  input.name = "url";
  input.type = "url";
  input.inputMode = "url";
  input.placeholder = "https://example.com";
  input.autocomplete = "off";
  input.value = state.siteDraft;
  input.setAttribute("aria-describedby", "site-hint");
  input.addEventListener("input", () => { state.siteDraft = input.value; });
  const busy = Boolean(state.pending?.site);
  const submit = element("button", "button button-primary", busy ? "Checking the website…" : "Check this website");
  submit.type = "submit";
  submit.id = "check-site";
  submit.disabled = Boolean(state.pending);
  if (busy) submit.prepend(element("span", "spinner"));
  else submit.append(icon("arrow"));
  row.append(input, submit);
  const hint = element("p", "field-hint", "Any public page. You get a report; the website is never changed. It opens in a throwaway browser with no access to your files, logins or network. Some sites turn robots away, and Landmark doesn’t try to get round that.");
  hint.id = "site-hint";
  form.append(label, row, hint);
  if (state.error?.site) {
    const banner = element("p", "error-banner", state.error.message);
    banner.id = "site-error";
    input.setAttribute("aria-invalid", "true");
    input.setAttribute("aria-describedby", "site-hint site-error");
    form.append(banner);
  }
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    checkSite();
  });
  return form;
}

async function checkSite() {
  if (state.pending) return;
  const url = state.siteDraft.trim();
  const fail = (message) => {
    state.pending = null;
    state.error = { caseId: CHECK_PAGE, site: true, message };
    render();
    liveMessage(message);
    document.querySelector("#site-url")?.focus();
  };
  if (!url) return fail("Enter a web address first, such as https://example.com.");
  state.pending = { type: "scan", caseId: CHECK_PAGE, site: true };
  state.error = null;
  render();
  liveMessage("Opening the website. This can take up to a minute.");
  try {
    showResult(await request("/api/sites", { url }));
  } catch (error) {
    fail(error.message);
  }
}

function showResult(result) {
  if (!state.cases.some((entry) => entry.id === result.case.id)) state.cases.push(result.case);
  replaceRun(result.run);
  state.fresh.add(result.run.id);
  state.pending = null;
  state.caseId = result.case.id;
  state.runId = result.run.id;
  state.view = "review";
  render();
  liveMessage(`Check complete. ${scanOutcome(result.run)}.`);
  document.querySelector("#run-title")?.focus();
}

async function applySuggestions(run, choices) {
  if (state.pending || !Object.keys(choices).length) return;
  state.pending = { type: "suggest", caseId: run.caseId, runId: run.id };
  state.error = null;
  render();
  liveMessage("Trying the chosen suggestions in a browser.");
  try {
    const next = await request(`/api/runs/${encodeURIComponent(run.id)}/suggestions`, { choices });
    replaceRun(next);
    state.fresh.add(next.id);
    state.runId = next.id;
    liveMessage(`${scanOutcome(next)}.`);
  } catch (error) {
    state.error = { caseId: run.caseId, message: `The suggestions could not be used. ${error.message}` };
    liveMessage(state.error.message);
  } finally {
    state.pending = null;
    render();
    document.querySelector("#run-title")?.focus();
  }
}

async function checkPage() {
  if (state.pending) return;
  const draft = state.checkDraft;
  if (!draft.html.trim()) {
    state.error = { caseId: CHECK_PAGE, message: "Paste the page’s HTML, choose a file, or use the sample page first." };
    render();
    document.querySelector("#check-html")?.focus();
    return;
  }
  const filename = /^[\w][\w .-]*\.html?$/i.test(draft.filename || "") ? draft.filename : "page.html";
  state.pending = { type: "scan", caseId: CHECK_PAGE };
  state.error = null;
  render();
  liveMessage("Checking the page.");
  try {
    const result = await request("/api/pages", { title: draft.title.trim() || "My page", filename, html: draft.html });
    showResult(result);
  } catch (error) {
    state.pending = null;
    state.error = { caseId: CHECK_PAGE, message: `The page could not be checked. ${error.message}` };
    render();
    liveMessage(state.error.message);
  }
}

async function scanCase(item) {
  if (state.pending) return;
  state.pending = { type: "scan", caseId: item.id };
  state.error = null;
  render();
  liveMessage(`Checking ${item.title}.`);
  try {
    const run = await request("/api/scans", { caseId: item.id });
    replaceRun(run);
    state.fresh.add(run.id);
    if (state.caseId === item.id) state.runId = run.id;
    liveMessage(`Check complete. ${scanOutcome(run)}.`);
  } catch (error) {
    state.error = { caseId: item.id, message: `The page could not be checked. ${error.message}` };
    liveMessage(state.error.message);
  } finally {
    state.pending = null;
    renderKeepingFocus();
    if (focusLost()) document.querySelector("#run-title")?.focus();
  }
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
    state.fresh.add(run.id);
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
    state.runId = data.runs.find((run) => run.caseId === state.caseId && run.id === saved?.runId)?.id ?? null;
    if (state.runId) state.fresh.add(state.runId);
    state.view = Object.hasOwn(viewLabels, saved?.view) ? saved.view : "review";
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

const tabNames = ["problem", "how", "demo", "metrics", "proof", "impact"];
const tabTitles = { problem: "Problem", how: "How it works", demo: "Try it live", metrics: "Metrics", proof: "Does it work?", impact: "Why it matters" };
const tabVisits = new Map();
let activeTab = "problem";

function showTab(name, { moveFocus = false } = {}) {
  activeTab = name;
  try { sessionStorage.setItem("landmark.tab", name); } catch { /* Storage can be disabled. */ }
  for (const panel of document.querySelectorAll(".tab-panel")) panel.hidden = panel.dataset.tab !== name;
  for (const link of document.querySelectorAll("#pitch-tabs a")) {
    if (link.dataset.tab === name) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  document.title = `${tabTitles[name]} | Landmark`;
  const visit = (tabVisits.get(name) || 0) + 1;
  tabVisits.set(name, visit);
  if (name === "metrics") showMetrics();
  if (name === "proof") {
    for (const node of document.querySelectorAll(".stat-value")) {
      const count = Number(node.dataset.count);
      const of = node.dataset.of;
      const number = document.createElement("span");
      node.replaceChildren(number, of ? ` of ${of}` : "");
      numberTicker(number, count, { key: `stat:${node.parentElement.textContent}:${visit}` });
    }
  }
  window.scrollTo({ top: 0 });
  if (moveFocus) document.querySelector(`.tab-panel[data-tab="${name}"] h1`)?.focus({ preventScroll: true });
}

function currentTab() {
  const name = location.hash.slice(1);
  return tabNames.includes(name) ? name : null;
}

window.addEventListener("hashchange", () => {
  const name = currentTab();
  if (name) showTab(name, { moveFocus: true });
});

document.addEventListener("keydown", (event) => {
  if (event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
  if (event.key !== "ArrowRight" && event.key !== "ArrowLeft") return;
  const target = event.target;
  if (target.closest?.("input, textarea, select, pre, [contenteditable], dialog, .route, .segmented")) return;
  const index = tabNames.indexOf(activeTab);
  const next = index + (event.key === "ArrowRight" ? 1 : -1);
  if (next < 0 || next >= tabNames.length) return;
  event.preventDefault();
  location.hash = tabNames[next];
});

if ("scrollRestoration" in history) history.scrollRestoration = "manual";
let savedTab = null;
try { savedTab = sessionStorage.getItem("landmark.tab"); } catch { /* Storage can be disabled. */ }
showTab(currentTab() || (tabNames.includes(savedTab) ? savedTab : "problem"));

loadWorkspace();
