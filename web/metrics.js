import { action, element } from "./ui.js";

const root = document.querySelector("#metrics-body");
const announcer = document.querySelector("#announcer");
let status = null;
let timer = null;

async function call(method) {
  const response = await fetch("/api/benchmark", method === "POST"
    ? { method, headers: { "Content-Type": "application/json" }, body: "{}" } : { cache: "no-store" });
  const body = await response.json();
  if (!response.ok) throw new Error(body.error || "The benchmark is not available.");
  return body;
}

function headline(value, title, text) {
  const item = element("li");
  item.append(element("strong", "metric-value", value), element("h2", "metric-title", title), element("p", "", text));
  return item;
}

function cell(tag, text, className) {
  const node = element(tag, className, text);
  if (tag === "th") node.scope = "row";
  return node;
}

function table(caption, heads, rows) {
  const wrap = element("div", "table-scroll");
  wrap.tabIndex = 0;
  wrap.setAttribute("role", "region");
  wrap.setAttribute("aria-label", caption);
  const node = element("table", "metric-table");
  const head = element("tr");
  for (const text of heads) {
    const th = element("th", "", text);
    th.scope = "col";
    head.append(th);
  }
  const top = element("thead");
  top.append(head);
  const body = element("tbody");
  for (const row of rows) {
    const line = element("tr");
    line.append(...row.map((text, index) => cell(index ? "td" : "th", String(text))));
    body.append(line);
  }
  node.append(element("caption", "", caption), top, body);
  wrap.append(node);
  return wrap;
}

const found = (score) => `${score.found} of ${score.broken}`;

function results(data) {
  const { finding, fixing, holding, colors } = data;
  const list = element("ul", "metric-grid");
  list.append(
    headline(`${finding.landmark.found} of ${finding.landmark.broken}`, "Problems found",
      `In W3C’s own test pages, with ${finding.landmark.falseAlarms} false alarms. axe, the usual checker, found ${finding.axe.found} with ${finding.axe.falseAlarms}.`),
    headline(`${fixing.right} of ${fixing.broken}`, "Labels reconnected correctly",
      `On ${fixing.pages.length} real Bootstrap pages whose labels we disconnected. The other ${fixing.leftToPerson} were left for a person.`),
    headline(String(fixing.wrong), "Wrong fixes",
      `No field was given another field’s name. It also left ${holding.heldBack} of ${holding.total} deliberately unclear forms alone.`),
    headline(`${colors.passed} of ${colors.tried}`, "Suggested colors that pass",
      `Each was put into the page and measured again. axe went from ${colors.axeBefore} hard-to-read texts to ${colors.axeAfter}.`),
  );
  const when = new Date(data.ranAt);
  const note = element("p", "metric-when", `${data === status.live ? "Run just now on this computer" : "Saved results"}, ${new Intl.DateTimeFormat("en-GB", { dateStyle: "long", timeStyle: "short" }).format(when)}. Took ${Math.round(data.seconds)} seconds.`);
  return [note, list,
    table("Finding problems, rule by rule", ["W3C rule", "Landmark found", "axe found", "Landmark false alarms", "axe false alarms"],
      finding.rules.map((rule) => [rule.name, found(rule.landmark), found(rule.axe), `${rule.landmark.falseAlarms} of ${rule.landmark.fine}`, `${rule.axe.falseAlarms} of ${rule.axe.fine}`])),
    table("Fixing real pages", ["Bootstrap page", "Labels broken", "Fixed right", "Fixed wrong", "Left to a person", "Anything else broken?", "axe before", "axe after", "Seconds"],
      fixing.pages.map((page) => [page.page, page.broken, page.right, page.wrong, page.leftToPerson, page.nothingElseBroke ? "No" : "Yes", page.axeBefore, page.axeAfter, page.seconds]))];
}

function render() {
  const running = status.state === "running";
  const panel = element("section", "metric-run");
  panel.append(element("h2", "section-title", "Run it yourself, now"),
    element("p", "section-lead", "This repeats every test in a real browser on this computer, with no internet and nothing pre-recorded. It takes under a minute."));
  const start = action(running ? "Running the tests…" : "Run the benchmark", "button button-primary", async () => {
    if (status.state === "running") return;
    try {
      status = await call("POST");
      announcer.textContent = "The benchmark has started.";
      poll();
    } catch (error) { status = { ...status, state: "failed", error: error.message }; }
    render();
  }, running ? undefined : "arrow");
  start.id = "run-benchmark";
  if (running) {
    start.prepend(element("span", "spinner"));
    start.setAttribute("aria-disabled", "true");
  }
  panel.append(start);
  if (running) {
    const label = element("label", "metric-stage", `${status.stage || "Starting"}${status.total ? `: ${status.done} of ${status.total}` : ""}`);
    const progress = element("progress", "metric-progress");
    progress.id = "benchmark-progress";
    progress.max = status.total || 1;
    progress.value = status.done;
    label.htmlFor = progress.id;
    panel.append(label, progress);
  }
  if (status.state === "failed") panel.append(element("p", "error-banner", status.error));
  const data = status.live || status.recorded;
  const focused = document.activeElement?.id;
  root.replaceChildren(panel, ...(data ? results(data) : [element("p", "muted", "No saved results yet. Run the benchmark to see them.")]));
  if (focused) document.getElementById(focused)?.focus({ preventScroll: true });
}

function poll() {
  clearTimeout(timer);
  timer = setTimeout(async () => {
    try { status = await call("GET"); } catch { poll(); return; }
    render();
    if (status.state === "running") poll();
    else announcer.textContent = status.state === "finished" ? "The benchmark has finished. The results below are new." : status.error;
  }, 700);
}

export async function showMetrics() {
  if (status?.state === "running") return;
  try {
    status = await call("GET");
    render();
    if (status.state === "running") poll();
  } catch (error) {
    root.replaceChildren(element("p", "error-banner", error.message));
  }
}
