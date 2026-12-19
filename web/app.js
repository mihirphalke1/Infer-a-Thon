import { resultBadge, runPanel, sourceView } from "./evidence.js";
import { action, element, icon, modeLabels, statusLabels, timeElement } from "./ui.js";
import { numberTicker } from "./motion.js";
import { showMetrics } from "./metrics.js";
import { listenForCapture } from "./ownbrowser.js";
import { seeItView } from "./seeit.js";

let agentChoice = "claude"; // Claude Code or Codex, kept across re-renders

const MISLEADING_REPORT = "Screen reader users cannot find the main title of this page when jumping by headings.";
const workspace = document.querySelector("#workspace");
const workArea = document.querySelector("#work-area");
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
  checkDraft: { title: "My page", html: "", filename: "page.html" },
  // Which of the three ways in is open: "website", "file" or "terminal". None shows the choice.
  way: null,
  // A page sent from the person's own browser by the Check with Landmark bookmark.
  capture: null,
};
// This window was opened by the Check with Landmark bookmark, and the page will arrive by message.
const CAPTURE_WINDOW = new URLSearchParams(location.search).has("capture");

const viewLabels = { review: "Review", seeit: "See it", source: "Source", history: "History" };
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
  if (!response.ok) {
    const error = new Error(payload.error || `Workspace request failed (${response.status}).`);
    error.ownBrowser = Boolean(payload.ownBrowser);
    throw error;
  }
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
  const plural = (count, word) => `${count} ${word}${count === 1 ? "" : /(s|x|ch|sh)$/.test(word) ? "es" : "s"}`;
  if (run.status === "verified") return `Fixed ${plural(fixed, "problem")} and proved it${person ? `, ${person} left for a person` : ""}`;
  if (run.status === "proposed") return `${plural(fixed, "fix")} ready for approval`;
  if (run.status === "clean") return "Checked the page: no problems found";
  if (run.status === "reported") return `Reported ${plural(findings.length, "problem")}`;
  if (run.status === "failed") return "A fix didn’t pass the recheck";
  return `Found ${plural(findings.length, "problem")} that need a person`;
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
    ? "A copy with its code removed. Report only: the live site is never changed."
    : "Checks the whole page. No bug report needed."));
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

const WAYS = [
  ["website", "A website", "Use the Chrome extension on any site you have open.", "globe"],
  ["file", "An HTML file", "Upload a page. Landmark fixes it and proves the fix.", "file"],
  ["terminal", "Terminal, CI or agent", "Run it from the command line, GitHub pull requests, Claude Code or Codex.", "terminal"],
];

function openWay(way) {
  state.caseId = CHECK_PAGE;
  state.way = way;
  state.runId = null;
  state.error = null;
  state.view = "review";
  render();
  document.querySelector("#way-title")?.focus();
}

function allWays() {
  state.caseId = CHECK_PAGE;
  state.way = null;
  state.runId = null;
  state.error = null;
  state.view = "review";
  render();
  document.querySelector("#check-title")?.focus();
}

function backAction() {
  const back = action("", "text-action back-action", allWays);
  back.append(icon("back"), element("span", "", "All three ways"));
  return back;
}

function chooser() {
  const panel = element("section", "way-choice");
  panel.setAttribute("aria-labelledby", "check-title");
  const title = element("h2", "case-title", "How do you want to check a page?");
  title.id = "check-title";
  title.tabIndex = -1;
  const list = element("ul", "way-list");
  for (const [way, name, text, glyph] of WAYS) {
    const item = element("li");
    const button = action("", "way-option", () => openWay(way));
    button.id = `way-${way}`;
    const mark = element("span", "way-badge");
    mark.append(icon(glyph));
    button.append(mark, element("strong", "", name), element("span", "way-text", text));
    item.append(button);
    list.append(item);
  }
  panel.append(title, list);
  if (state.runs.length) {
    const past = element("details", "past-checks");
    past.append(element("summary", "", `Past checks (${state.runs.length})`), historyView({ bare: true }));
    panel.append(past);
  }
  return panel;
}

function wayPanel(way) {
  const [, name] = WAYS.find(([key]) => key === way);
  const panel = element("section", `way-panel way-${way}`);
  panel.setAttribute("aria-labelledby", "way-title");
  const title = element("h2", "case-title", name);
  title.id = "way-title";
  title.tabIndex = -1;
  panel.append(backAction(), title);
  if (way === "website") {
    const steps = element("ol", "way-steps");
    const copyable = (label, text) => {
      const box = element("div", "way-copy");
      const code = element("pre", "command-text");
      code.append(element("code", "", text));
      const copy = action("", "button button-outline copy-button", async () => {
        try {
          await navigator.clipboard.writeText(text);
          liveMessage("Copied.");
          copy.querySelector("span").textContent = "Copied";
        } catch {
          liveMessage("Copying isn’t allowed here. Select the text instead.");
        }
      });
      copy.append(icon("copy"), element("span", "", "Copy"));
      copy.setAttribute("aria-label", `Copy: ${label}`);
      box.append(code, copy);
      return box;
    };
    const zip = element("a", "command-link", "Download Landmark (.zip)");
    zip.href = "https://github.com/mihirphalke1/Infer-a-Thon/archive/refs/heads/mentoring-demo.zip";
    const repoLink = element("a", "command-link", "the repository on GitHub");
    repoLink.href = "https://github.com/mihirphalke1/Infer-a-Thon/tree/mentoring-demo#readme";
    repoLink.target = "_blank";
    repoLink.rel = "noopener noreferrer";
    repoLink.append(element("span", "visually-hidden", " (opens in a new tab)"));
    for (const parts of [
      [zip, " and unzip it. The code is also on ", repoLink, "."],
      ["Start Landmark on your computer: in the unzipped folder, run this. It needs Python 3.12. Skip it if this page is already open at 127.0.0.1:4173.",
        copyable("start Landmark", "make setup PYTHON=python3.12 && make dev")],
      ["Open chrome://extensions and turn on Developer mode."],
      ["Choose Load unpacked, then the extension folder inside the unzipped folder."],
      ["Open any website, sign in if you need to, click the Landmark icon, then Check this page."],
      ["The report opens here, in Landmark on 127.0.0.1:4173. The website is never changed."],
    ]) {
      const item = element("li");
      item.append(...parts);
      steps.append(item);
    }
    panel.append(element("p", "extension-note", "For now, add the extension by hand. It will be on the Chrome Web Store later."), steps,
      element("p", "field-hint way-limit", "The extension only reports. It sees the page as your browser shows it, not the code behind it, so it can’t write fixes. For fixes, give Landmark the page’s HTML file."));
  } else if (way === "file") {
    panel.append(fileForm());
  } else {
    const source = "git+https://github.com/mihirphalke1/Infer-a-Thon@mentoring-demo";
    const commandRow = (label, command, hint) => {
      const row = element("li", "command-step");
      const code = element("pre", "command-text");
      code.append(element("code", "", command));
      const copy = action("", "button button-outline copy-button", async () => {
        try {
          await navigator.clipboard.writeText(command);
          liveMessage("Copied.");
          copy.querySelector("span").textContent = "Copied";
        } catch {
          liveMessage("Copying isn’t allowed here. Select the command instead.");
        }
      });
      copy.append(icon("copy"), element("span", "", "Copy"));
      copy.setAttribute("aria-label", `Copy: ${label}`);
      row.append(element("p", "command-step-label", label), code, copy);
      if (hint) {
        const note = element("p", "command-hint");
        note.append(...[].concat(hint));
        row.append(note);
      }
      return row;
    };
    // Claude Code or Codex: the same server, added with each tool's own command.
    const agents = {
      claude: { name: "Claude Code", add: `claude mcp add landmark -- uvx --from ${source} landmark-mcp`, list: "claude mcp list",
        check: "Check it’s connected. It should say landmark: ✓ Connected." },
      codex: { name: "Codex", add: `codex mcp add landmark -- uvx --from ${source} landmark-mcp`, list: "codex mcp list",
        check: "Check it’s listed. Codex gives a server 10 seconds to start, so do the download step first." },
    };
    const block = element("div", "command");
    const chooser = element("div", "segmented agent-choice");
    chooser.setAttribute("role", "group");
    chooser.setAttribute("aria-label", "Your coding agent");
    const steps = element("ol", "command-steps");
    const label = element("p", "command-label");
    const show = (key) => {
      agentChoice = key;
      const agent = agents[key];
      label.textContent = `Add it to ${agent.name} (MCP)`;
      for (const option of chooser.querySelectorAll("button")) option.setAttribute("aria-pressed", String(option.dataset.agent === key));
      steps.replaceChildren(
        commandRow("Download the browser Landmark checks in. Once per computer.", `uvx --from ${source} landmark-mcp --setup`),
        commandRow(`Add Landmark to ${agent.name}.`, agent.add),
        commandRow(agent.check, agent.list));
    };
    for (const [key, agent] of Object.entries(agents)) {
      const option = action(agent.name, "", () => show(key));
      option.dataset.agent = key;
      chooser.append(option);
    }
    show(agentChoice);
    block.append(label, chooser, steps,
      element("p", "command-note", "Sites that block robots can’t be checked this way. Use the extension in your own browser."));
    panel.append(block);

    // The same checks from a terminal, and in CI.
    const workflow = `name: landmark
on: pull_request
permissions:
  contents: read
  pull-requests: write
jobs:
  check:
    runs-on: ubuntu-24.04
    steps:
      - uses: actions/checkout@v4
      - uses: mihirphalke1/Infer-a-Thon@mentoring-demo
        with:
          paths: .
          fail-on: blocking
`;
    const repo = element("div", "command");
    const links = element("p", "command-links");
    const zip = element("a", "command-link", "Download Landmark (.zip)");
    zip.href = "https://github.com/mihirphalke1/Infer-a-Thon/archive/refs/heads/mentoring-demo.zip";
    const link = element("a", "command-link", "Open the README");
    link.href = "https://github.com/mihirphalke1/Infer-a-Thon/tree/mentoring-demo#quick-start";
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.append(element("span", "visually-hidden", " (opens in a new tab)"));
    links.append(zip, link);
    const readme = element("p", "command-note", "Unzip it, then follow the Quick start in the README.");

    const github = element("ol", "command-steps");
    const step = (text) => {
      const item = element("li", "command-step");
      item.append(element("p", "command-step-label", text));
      return item;
    };
    const fileStep = element("li", "command-step");
    const code = element("pre", "command-text command-yaml");
    code.append(element("code", "", workflow));
    const buttons = element("div", "command-buttons");
    const copy = action("", "button button-outline copy-button", async () => {
      try {
        await navigator.clipboard.writeText(workflow);
        liveMessage("Copied.");
        copy.querySelector("span").textContent = "Copied";
      } catch {
        liveMessage("Copying isn’t allowed here. Select the text instead.");
      }
    });
    copy.append(icon("copy"), element("span", "", "Copy"));
    copy.setAttribute("aria-label", "Copy the workflow file");
    const save = action("", "button button-outline copy-button", () => {
      const file = element("a");
      file.href = URL.createObjectURL(new Blob([workflow], { type: "text/yaml" }));
      file.download = "landmark.yml";
      file.click();
      setTimeout(() => URL.revokeObjectURL(file.href), 1000);
      liveMessage("Downloaded landmark.yml.");
    });
    save.append(icon("download"), element("span", "", "Download"));
    save.setAttribute("aria-label", "Download the workflow file, landmark.yml");
    save.id = "download-workflow";
    buttons.append(copy, save);
    fileStep.append(element("p", "command-step-label", "Name it .github/workflows/landmark.yml and paste this in."), code, buttons,
      element("p", "command-hint", "Hint: it checks every HTML page in your repository."));
    github.append(step("In your repository on github.com, choose Add file → Create new file."), fileStep,
      step("Commit it. Every pull request now gets Landmark’s comment, with one-click fixes."));

    repo.append(element("p", "command-label", "Use it in a terminal or CI"),
      element("p", "command-sub", "On your computer"), links, readme,
      element("p", "command-sub", "On GitHub, for every pull request"),
      element("p", "command-note", "Nothing to download. Add one file to your repository:"), github);
    panel.append(repo);
  }
  return panel;
}

function fileForm() {
  const form = element("form", "check-form file-form");
  form.id = "check-form";
  form.noValidate = true;
  const fileLabel = element("label", "file-pick button button-primary");
  fileLabel.htmlFor = "check-file";
  fileLabel.append(icon("file"), element("span", "", "Choose an .html file"));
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
  const loadSample = (filename, pageTitle) => async () => {
    try {
      const response = await fetch(`/samples/${filename}`, { cache: "no-store" });
      if (!response.ok) throw new Error(String(response.status));
      state.checkDraft = { title: pageTitle, html: await response.text(), filename };
      render();
      liveMessage(`Loaded ${pageTitle}. Press Check my page.`);
      document.querySelector("#check-page")?.focus();
    } catch {
      liveMessage("The sample page could not be loaded.");
    }
  };
  const samples = element("div", "samples");
  samples.append(element("span", "muted", "Or try a sample:"));
  for (const [filename, pageTitle, id] of [["sports-shop.html", "Sports shop", "load-shop"],
    ["newsletter.html", "Newsletter signup", "load-sample"], ["aakanksha-portfolio.html", "Aakanksha’s portfolio", "load-portfolio"]]) {
    const button = action(pageTitle, "sample-chip", loadSample(filename, pageTitle));
    button.id = id;
    samples.append(button);
  }
  const ready = state.checkDraft.html.trim();
  const status = element("p", "file-status", ready
    ? `Ready: ${state.checkDraft.filename} (${Math.max(1, Math.round(state.checkDraft.html.length / 1024))} KB)`
    : "No page chosen yet.");
  status.setAttribute("aria-live", "polite");
  const busy = state.pending?.type === "scan" && !state.pending.site;
  const submit = element("button", "button button-primary", busy ? "Checking the page…" : "Check my page");
  submit.type = "submit";
  submit.id = "check-page";
  submit.disabled = Boolean(state.pending);
  if (busy) submit.prepend(element("span", "spinner"));
  else submit.append(icon("arrow"));
  const paste = element("details", "paste-html");
  const htmlLabel = element("label", "field-label", "The page’s HTML");
  htmlLabel.htmlFor = "check-html";
  const html = element("textarea", "report-input check-html");
  html.id = "check-html";
  html.name = "html";
  html.rows = 8;
  html.spellcheck = false;
  html.placeholder = "<!doctype html> …";
  html.value = state.checkDraft.html;
  html.addEventListener("input", () => { state.checkDraft = { ...state.checkDraft, html: html.value, filename: "page.html" }; });
  paste.append(element("summary", "", "Paste HTML instead"), htmlLabel, html);
  const pick = element("div", "check-actions");
  pick.append(fileLabel, file, samples);
  const go = element("div", "check-actions");
  go.append(status, submit);
  form.append(pick, paste, go, element("p", "field-hint", "Up to 5 MB. A page with scripts gets a report instead of fixes."));
  if (state.error?.caseId === CHECK_PAGE && !state.error.site) form.append(element("p", "error-banner", state.error.message));
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    checkPage();
  });
  return form;
}

function reportCard(item, pending) {
  if (item.kind === "page" || item.kind === "site") return pageCard(item, pending);
  const card = element("section", "report-card");
  const heading = element("h3", "panel-label");
  heading.append(icon("clipboard"), "The bug, as someone reported it");
  const report = element("p", "report-text", item.report);
  const options = element("details", "report-editor");
  const summary = element("summary", "", "Describe the bug in your own words");
  const intro = element("p", "field-intro", "If your words don’t match what the browser and code find, Landmark changes nothing.");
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
    options.append(lie, element("p", "field-hint", "It describes a different bug, so you can watch Landmark refuse."));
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

function nextSteps(item) {
  const card = element("section", "next-card");
  card.append(element("h3", "panel-label", "What happens next"));
  const list = element("ol", "next-steps");
  const page = item?.kind === "page" || item?.kind === "site";
  const steps = page ? [
    ["It uses the page", "By keyboard, at phone size, with wider spacing and reduced motion."],
    ["It checks names are true", "SIE compares pictures with their descriptions."],
    ["It says what to fix first", "SIE reads which task each problem blocks."],
    item.kind === "site" ? ["It reports only", "A copy of a live page is never edited."]
      : ["You approve, it proves", "You see the exact lines, then a fresh browser rechecks."],
  ] : [
    ["It finds the bug", "A real browser confirms the problem."],
    ["Three checks must agree", "If they don’t, it stops and asks a person."],
    ["You approve the change", "Nothing changes without you."],
    ["It proves the fix", "A fresh browser rechecks before saving."],
  ];
  for (const [title, text] of steps) {
    const row = element("li");
    row.append(element("strong", "", title), element("span", "", text));
    list.append(row);
  }
  card.append(list);
  return card;
}

function historyView({ bare = false } = {}) {
  const panel = element("section", "history-panel");
  if (!bare) panel.append(element("h3", "panel-label", "Past checks"));
  if (!state.runs.length) {
    const empty = element("div", "history-empty");
    empty.append(element("p", "", "No checks yet."));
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
      caseId: state.caseId, runId: state.runId, view: state.view, way: state.way,
    }));
  } catch { /* Storage can be disabled by the browser. */ }
  renderEngine();
  renderSessionProof();
  if (state.caseId === CHECK_PAGE || !state.caseId) {
    state.caseId = CHECK_PAGE;
    renderWorkflow(null, null);
    const children = state.capture ? [capturePanel()] : state.way ? [wayPanel(state.way)] : [chooser()];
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
  const children = [backAction(), caseHeader(item)];
  if (state.error?.caseId === item.id) {
    const message = element("p", "error-banner", state.error.message);
    children.push(message);
  }
  if (state.view === "review") {
    const intake = element("div", "intake-grid");
    intake.append(reportCard(item, pending));
    if (run || pending) intake.classList.add("is-compact");
    else intake.append(nextSteps(item));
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
  } else if (state.view === "seeit") {
    children.push(seeItView(item, run?.caseId === item.id ? run : runForCase(item.id)));
  } else if (state.view === "source") {
    children.push(sourceView(item));
  } else {
    children.push(historyView());
  }
  workArea.replaceChildren(...children);
}

// Out of the bookmark's window and back to the usual Try it live, so a reload doesn't wait again.
function leaveCapture() {
  clearTimeout(state.capture?.timer);
  state.capture = null;
  history.replaceState(null, "", `${location.pathname}#demo`);
  render();
  document.querySelector("#check-title")?.focus();
}

// The window the Check with Landmark bookmark opened: wait for the page, then ask before checking it.
function capturePanel() {
  const { status, page, error } = state.capture;
  const panel = element("section", "check-panel capture-panel");
  panel.setAttribute("aria-labelledby", "capture-title");
  const host = page ? new URL(page.url).hostname : "";
  const title = element("h2", "case-title", status === "waiting" ? "Waiting for the page from your browser" : `Check ${host}?`);
  title.id = "capture-title";
  title.tabIndex = -1;
  panel.append(title);
  if (status === "waiting") {
    // Some sites cut the link between their window and this one, and a reload loses it too. Then the bookmark
    // saves the page as a file instead, so say where it went rather than wait for ever.
    const linked = window.opener && !window.opener.closed && !state.capture.late;
    panel.append(element("p", "check-lead", linked
      ? "Your browser is sending the page. This takes a few seconds."
      : "No page arrived. It may be in your Downloads folder: upload it under An HTML file, or use the Landmark extension."));
    const leave = action(linked ? "Stop waiting" : "Check something else", "button button-outline", leaveCapture);
    const row = element("div", "capture-actions");
    row.append(leave);
    panel.append(row);
    if (linked && !state.capture.timer) {
      state.capture.timer = setTimeout(() => {
        if (state.capture?.status !== "waiting") return;
        state.capture.late = true;
        render();
      }, 20000);
    }
  } else {
    const facts = element("dl", "capture-facts");
    for (const [term, value] of [["Page", page.title || "(no title)"], ["Address", page.url],
      ["Size", `${Math.max(1, Math.round(page.html.length / 1024))} KB of HTML, ${Object.keys(page.styles).length} stylesheets, ${(page.observed.truth?.images || []).length} pictures`]]) {
      facts.append(element("dt", "", term), element("dd", "", value));
    }
    panel.append(element("p", "check-lead",
      "This page came from your own browser. Landmark checks a copy without its scripts and reports. The website is never changed."), facts);
    if (error) panel.append(element("p", "error-banner", error));
    const busy = status === "checking";
    const go = action(busy ? "Checking the page…" : "Check this page", "button button-primary", checkCapture, busy ? null : "arrow");
    go.id = "check-capture";
    go.disabled = busy;
    if (busy) go.prepend(element("span", "spinner"));
    const no = action("Don’t check it", "button button-outline", () => {
      state.capture = null;
      history.replaceState(null, "", `${location.pathname}#demo`);
      render();
      liveMessage("The page was not checked.");
      document.querySelector("#check-title")?.focus();
    });
    no.disabled = busy;
    const row = element("div", "capture-actions");
    row.append(go, no);
    panel.append(row);
  }
  return panel;
}

async function checkCapture() {
  if (!state.capture?.page || state.capture.status === "checking") return;
  state.capture = { ...state.capture, status: "checking", error: null };
  state.pending = { type: "scan", caseId: CHECK_PAGE };
  render();
  liveMessage("Checking the page from your browser.");
  try {
    const result = await request("/api/captures", state.capture.page);
    state.capture = null;
    showResult(result);
  } catch (error) {
    state.pending = null;
    state.capture = { ...state.capture, status: "received", error: `The page could not be checked. ${error.message}` };
    render();
    liveMessage(state.capture.error);
  }
}

function scanProgress(site = false) {
  const progress = element("div", "progress-surface");
  const steps = element("ol", "progress-steps");
  for (const text of [...(site ? ["Opening the website in a locked-down browser", "Saving a copy without its code"] : ["Opening the page in a real browser"]), "Looking for problems", site ? "Recommending a fix for each one" : "Writing the fixes it’s sure of"]) {
    steps.append(element("li", "", text));
  }
  progress.append(element("span", "spinner"), steps);
  return progress;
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

async function applySuggestions(run, choices, skip = []) {
  if (state.pending) return;
  state.pending = { type: "suggest", caseId: run.caseId, runId: run.id };
  state.error = null;
  render();
  liveMessage("Applying your changes and rechecking them in a browser.");
  try {
    const next = await request(`/api/runs/${encodeURIComponent(run.id)}/suggestions`, { choices, skip });
    replaceRun(next);
    state.fresh.add(next.id);
    state.runId = next.id;
    liveMessage(`${scanOutcome(next)}.`);
  } catch (error) {
    state.error = { caseId: run.caseId, message: `Your changes couldn’t be applied. ${error.message}` };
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
    state.error = { caseId: CHECK_PAGE, message: "Choose a file or a sample first." };
    render();
    document.querySelector("#check-page")?.focus();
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
    state.caseId = data.cases.find((item) => item.id === saved?.caseId)?.id ?? CHECK_PAGE;
    state.way = WAYS.some(([way]) => way === saved?.way) ? saved.way : null;
    state.runId = data.runs.find((run) => run.caseId === state.caseId && run.id === saved?.runId)?.id ?? null;
    if (state.runId) state.fresh.add(state.runId);
    state.view = Object.hasOwn(viewLabels, saved?.view) ? saved.view : "review";
    // Landmark Lens opens the app at ?run=ID once it has sent a page: show that run.
    const opened = data.runs.find((run) => run.id === new URLSearchParams(location.search).get("run"));
    if (opened) {
      state.caseId = opened.caseId;
      state.runId = opened.id;
      state.fresh.add(opened.id);
      state.view = "review";
      history.replaceState(null, "", `${location.pathname}#demo`);
    }
    if (new URLSearchParams(location.search).has("capture")) {
      state.caseId = CHECK_PAGE;
      state.runId = null;
      state.capture ??= { status: "waiting" };
    }
    render();
    if (state.capture?.page) document.querySelector("#capture-title")?.focus();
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


const tabNames = ["problem", "how", "demo", "proof", "impact"];
const tabTitles = { problem: "Problem", how: "How it works", demo: "Try it live", proof: "Evaluation", impact: "Why it matters" };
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
  if (name === "proof") {
    showMetrics();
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
  // The Metrics and Does it work? tabs became one, so old links to #metrics still land on it.
  const name = location.hash.slice(1) === "metrics" ? "proof" : location.hash.slice(1);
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

if (CAPTURE_WINDOW) {
  listenForCapture((page) => {
    if (state.capture?.status === "checking") return;
    clearTimeout(state.capture?.timer);
    state.capture = { status: "received", page };
    state.caseId = CHECK_PAGE;
    // The page is here, so a reload of this window shouldn't wait for another.
    history.replaceState(null, "", `${location.pathname}#demo`);
    if (activeTab !== "demo") showTab("demo");
    if (state.cases.length) render();
    liveMessage(`A page from ${new URL(page.url).hostname} arrived. Check it, or choose Don’t check it.`);
    document.querySelector("#capture-title")?.focus();
  });
}

loadWorkspace();
