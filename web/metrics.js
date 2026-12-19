import { element } from "./ui.js";

const fixingRoot = document.querySelector("#fixing-body");
const grid = document.querySelector("#fixing-grid");
let status = null;

async function call() {
  const response = await fetch("/api/benchmark", { cache: "no-store" });
  const body = await response.json();
  if (!response.ok) throw new Error(body.error || "The benchmark is not available.");
  return body;
}

function headline(value, title, text) {
  const item = element("li");
  item.append(element("strong", "metric-value", value), element("h3", "metric-title", title), element("p", "", text));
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

function when(data) {
  return element("p", "metric-when", `Saved results, ${new Intl.DateTimeFormat("en-GB", { dateStyle: "long", timeStyle: "short" }).format(new Date(data.ranAt))}. Took ${Math.round(data.seconds)} seconds.`);
}

function more(summary, ...tables) {
  const box = element("details", "measure metric-tables");
  box.append(element("summary", "", summary), ...tables);
  return box;
}

// What other checkers don't do: the fixes, each rechecked in a fresh browser.
function fixingParts(data) {
  const { fixing, colors } = data;
  grid.querySelectorAll("[data-saved]").forEach((item) => item.remove());
  const cards = [
    headline(`${colors.passed} of ${colors.tried}`, "Suggested colors that pass",
      `Each was put into the page and measured again: ${colors.axeBefore} hard-to-read texts became ${colors.axeAfter}.`),
  ];
  cards.forEach((card) => { card.dataset.saved = ""; });
  grid.append(...cards);
  return [more("See every page",
    table("Fixing real pages", ["Bootstrap page", "Labels broken", "Fixed right", "Fixed wrong", "Left to a person", "Anything else broken?", "Seconds"],
      fixing.pages.map((page) => [page.page, page.broken, page.right, page.wrong, page.leftToPerson, page.nothingElseBroke ? "No" : "Yes", page.seconds])))];
}

function render() {
  const data = status.recorded;
  if (!data) {
    fixingRoot.replaceChildren(element("p", "muted", "No saved results yet. Run make benchmark to make them."));
    return;
  }
  fixingRoot.replaceChildren(...fixingParts(data), when(data));
}

export async function showMetrics() {
  if (!fixingRoot) return; // the fixing section was taken off the Evaluation tab
  try {
    status = await call("GET");
    render();
  } catch (error) {
    fixingRoot.replaceChildren(element("p", "error-banner", error.message));
  }
}
