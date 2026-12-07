import { action, element, icon, modeLabels, statusLabels, timeElement } from "./ui.js";

const mappedTags = new Set([
  "main", "section", "header", "nav", "aside", "footer", "form", "h1", "h2", "h3", "h4", "h5", "h6",
  "a", "button", "ul", "ol", "li", "label", "input", "select", "textarea", "output", "dialog",
]);
const mappedAttributes = ["aria-current", "aria-disabled", "aria-label", "aria-labelledby", "disabled", "role", "id", "class"];

function markupEntries(html) {
  const template = document.createElement("template");
  // Template content remains inert and only plain-text descriptions leave it.
  template.innerHTML = html;
  const entries = [];
  const stack = Array.from(template.content.children, (node) => ({ node, depth: 0 })).reverse();
  while (stack.length && entries.length < 8) {
    const { node, depth } = stack.pop();
    const tag = node.localName;
    const attributes = mappedAttributes.filter((attribute) => node.hasAttribute(attribute));
    const mapped = mappedTags.has(tag) || attributes.some((attribute) => attribute.startsWith("aria-") || attribute === "role");
    if (mapped) {
      const attribute = attributes[0];
      const value = attribute ? node.getAttribute(attribute) : null;
      const directText = Array.from(node.childNodes)
        .filter((child) => child.nodeType === Node.TEXT_NODE)
        .map((child) => child.textContent)
        .join(" ").replace(/\s+/g, " ").trim();
      entries.push({ tag, depth, attribute, value, directText });
    }
    for (const child of Array.from(node.children).reverse()) {
      stack.push({ node: child, depth: mapped ? depth + 1 : depth });
    }
  }
  return entries;
}

export function markupMap(item, openSource) {
  const panel = element("section", "markup-card");
  const heading = element("h3", "panel-label");
  heading.append(icon("code"), "Markup map");
  const list = element("ul", "markup-tree");
  for (const entry of markupEntries(item.html)) {
    const row = element("li", "tree-row");
    row.style.setProperty("--depth", Math.min(entry.depth, 3));
    const attribute = entry.attribute ? `${entry.attribute}${entry.value ? `="${entry.value}"` : ""}` : "";
    const detail = [entry.directText, attribute].filter(Boolean).join(" · ");
    row.append(element("code", "tree-tag", `<${entry.tag}>`));
    if (detail) {
      const text = element("span", "tree-detail", detail);
      text.title = detail;
      row.append(text);
    }
    list.append(row);
  }
  if (!list.children.length) list.append(element("li", "tree-empty", "Open the complete HTML excerpt to inspect this case."));
  panel.append(heading, list, action("Open full source", "text-action source-action", openSource, "arrow"));
  return panel;
}

export function resultBadge(run) {
  const badge = element("span", "result-badge", statusLabels[run.status] || run.status);
  badge.dataset.status = run.status;
  return badge;
}

function checkPanel(headingText, checks, empty, note) {
  const panel = element("section", "proof-panel");
  panel.append(element("h4", "panel-label", headingText));
  if (note) panel.append(element("p", "muted panel-note", note));
  if (!checks.length) {
    panel.append(element("p", "muted empty-evidence", empty));
    return panel;
  }
  const list = element("ul", "check-list");
  for (const check of checks) {
    const row = element("li", "check-row");
    const marker = element("span", "check-marker");
    marker.dataset.passed = Boolean(check.passed);
    marker.append(icon(check.passed ? "check" : "close"));
    const text = element("div");
    const title = element("strong");
    title.append(element("span", "visually-hidden", check.passed ? "Passed: " : "Failed: "), check.label);
    text.append(title, element("p", "", check.detail));
    row.append(marker, text);
    list.append(row);
  }
  panel.append(list);
  return panel;
}

function rankingsPanel(run) {
  const section = element("section", "proof-panel ranking-panel");
  const heading = element("div", "section-row");
  heading.append(element("h4", "panel-label", "SIE · Playbook ranking"), element("span", "engine-caption", modeLabels[run.engine] || run.engine));
  section.append(heading);
  section.append(element("p", "muted panel-note",
    "Which fix applies? SIE scored each repair playbook against the issue report. Landmark proposes a fix only when SIE’s top pick matches the defect Chromium reproduced."));
  if (!run.rankings?.length) {
    section.append(element("p", "muted empty-evidence", "The ranking engine returned no playbooks."));
    return section;
  }
  const list = element("ol", "ranking-list");
  const numberFormat = new Intl.NumberFormat(undefined, { maximumFractionDigits: 4 });
  for (const rank of run.rankings) {
    const row = element("li");
    row.append(element("span", "rank-name", rank.title));
    if (typeof rank.score === "number" && Number.isFinite(rank.score)) {
      const score = element("span", "rank-score");
      score.append(element("span", "visually-hidden", "Score "), numberFormat.format(rank.score));
      row.append(score);
    }
    list.append(row);
  }
  section.append(list);
  if (run.model) section.append(element("p", "model-name", run.model));
  return section;
}

function precedentsPanel(run) {
  const found = run.precedents;
  const section = element("section", "proof-panel ranking-panel precedent-panel");
  const heading = element("div", "section-row");
  heading.append(element("h4", "panel-label", "SIE · Upstream precedents"),
    element("span", "engine-caption", modeLabels[found?.mode] || found?.mode || "SIE unavailable"));
  section.append(heading);
  if (!found?.results?.length) {
    section.append(element("p", "muted empty-evidence", "No SIE precedent search is available for this report."));
    return section;
  }
  section.append(element("p", "muted panel-note",
    "How did Bootstrap fix similar bugs? " + (found.rerankModel
      ? `SIE embedded the report, shortlisted 20 of ${found.corpusSize} merged Bootstrap accessibility pull requests, and reranked them.`
      : `SIE embedded the report and searched ${found.corpusSize} merged Bootstrap accessibility pull requests for the closest upstream fixes.`)));
  const list = element("ol", "ranking-list");
  const numberFormat = new Intl.NumberFormat(undefined, { maximumFractionDigits: 3 });
  for (const result of found.results) {
    const row = element("li");
    const link = element("a", "rank-name", `#${result.pr} ${result.title}`);
    link.href = result.url;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    const score = element("span", "rank-score");
    const reranked = typeof result.rerankScore === "number";
    score.append(element("span", "visually-hidden", reranked ? "Rerank score " : "Cosine similarity "),
      numberFormat.format(reranked ? result.rerankScore : result.similarity));
    row.append(link, score);
    list.append(row);
  }
  section.append(list);
  section.append(element("p", "model-name", found.rerankModel ? `${found.embedModel} → ${found.rerankModel}` : found.embedModel));
  return section;
}

function codeBlock(value, type) {
  const surface = element("pre", `code-block ${type === "diff" ? "diff-block" : "source-block"}`);
  surface.tabIndex = 0;
  surface.setAttribute("aria-label", type === "diff" ? "Unified HTML diff" : "Case source code");
  const code = element("code");
  if (type === "diff") {
    const lines = value.split("\n");
    if (lines.at(-1) === "") lines.pop();
    for (const [index, line] of lines.entries()) {
      const tone = line.startsWith("+++") || line.startsWith("---") || line.startsWith("@@") ? "line-meta"
        : line.startsWith("+") ? "line-add" : line.startsWith("-") ? "line-remove" : "";
      code.append(element("span", `code-line ${tone}`, line));
      if (index < lines.length - 1) code.append("\n");
    }
  } else {
    const markup = /(<!--[\s\S]*?-->|<\/?[\w!:][^<>]*>)/g;
    for (const [index, piece] of value.split(markup).entries()) {
      code.append(index % 2 ? element("span", "source-token", piece) : piece);
    }
  }
  surface.append(code);
  return surface;
}

export function sourceView(item) {
  const panel = element("section", "source-panel");
  const header = element("header", "section-row source-header");
  header.append(element("h3", "panel-label", "HTML excerpt"), element("code", "file-path", item.sourcePath));
  panel.append(header, codeBlock(item.html, "source"));
  return panel;
}

function eventTimeline(run) {
  const panel = element("details", "event-panel");
  panel.append(element("summary", "", "Tool activity"));
  const list = element("ol", "event-list");
  for (const event of run.events) {
    const row = element("li");
    const record = element("div");
    record.append(element("strong", "", event.tool), element("p", "", event.detail));
    row.append(timeElement(event.at), record);
    list.append(row);
  }
  panel.append(list);
  return panel;
}

function approvalPanel(run, pending, busy, onApprove) {
  const section = element("section", "approval-panel");
  const text = element("div");
  text.append(element("h4", "", "Review and approve"));
  text.append(element("p", "", "Approving applies this exact diff to the run’s local copy and starts a fresh Chromium verification."));
  const verifying = pending?.type === "approve";
  const approve = action(verifying ? "Verifying in Chromium…" : "Approve & verify", "button button-approve", () => onApprove(run), verifying ? undefined : "arrow");
  approve.id = "approve-run";
  approve.disabled = busy || !run.digest;
  if (verifying) approve.prepend(element("span", "spinner"));
  section.append(text, approve);
  return section;
}

export function runPanel(item, run, { pending, busy, onApprove }) {
  const surface = element("section", "run-panel");
  const heading = element("header", "run-header");
  const titleRow = element("div", "run-title-row");
  const title = element("h3", "run-title", "Run evidence");
  title.id = "run-title";
  title.tabIndex = -1;
  titleRow.append(title, resultBadge(run));
  const download = element("a", "button button-outline", "Export JSON");
  download.href = `/api/runs/${encodeURIComponent(run.id)}/proof`;
  download.download = `landmark-${run.id}.json`;
  download.append(icon("download"));
  const downloads = element("div", "run-downloads");
  if (run.status === "verified") {
    const repairedHtml = element("a", "button button-outline", "Download repaired HTML");
    repairedHtml.href = `/api/runs/${encodeURIComponent(run.id)}/source`;
    repairedHtml.download = "";
    repairedHtml.append(icon("download"));
    downloads.append(repairedHtml);
  }
  downloads.append(download);
  heading.append(titleRow, downloads);

  const context = element("p", "run-meta");
  context.append(timeElement(run.createdAt, true), element("code", "", run.id));
  if (typeof run.elapsedMs === "number") {
    context.append(element("span", "", `${new Intl.NumberFormat().format(run.elapsedMs)} ms`));
  }
  const decision = element("p", "decision", run.decision);
  surface.append(heading, context, decision);
  if (run.report !== item.report) {
    const report = element("details", "run-report");
    report.append(element("summary", "", "Custom report used for this run"), element("p", "", run.report));
    surface.append(report);
  }

  const observations = element("div", "check-grid");
  const afterEmpty = pending?.type === "approve" ? "A fresh browser check is running."
    : run.status === "proposed" ? "Runs after reviewer approval."
      : run.status === "blocked" ? "The run stopped before applying a change." : "No after-checks were recorded.";
  observations.append(
    checkPanel("Before · reproduction", run.before || [], "No reproduction checks were recorded.",
      "What Chromium found in the original HTML. A red cross is the reported bug, confirmed."),
    checkPanel("After · verification", run.after || [], afterEmpty,
      "Fresh Chromium checks after approval. The fix is saved only if every check passes."),
  );
  surface.append(observations);
  const witnesses = run.witness;
  if (witnesses?.before && Object.keys(witnesses.before).length) {
    const details = element("details", "run-report");
    details.append(element("summary", "", "Inspect browser observations"));
    details.append(codeBlock(JSON.stringify(witnesses, null, 2), "source"));
    surface.append(details);
  }
  if (run.diff) {
    const diff = element("section", "diff-panel");
    const diffHeader = element("header", "section-row source-header");
    diffHeader.append(element("h4", "panel-label", "HTML diff"), element("code", "file-path", item.sourcePath));
    diff.append(diffHeader, codeBlock(run.diff, "diff"));
    surface.append(diff);
    if (run.status === "proposed") surface.append(approvalPanel(run, pending, busy, onApprove));
  }
  surface.append(rankingsPanel(run));
  surface.append(precedentsPanel(run));
  if (run.events?.length) surface.append(eventTimeline(run));
  return surface;
}
