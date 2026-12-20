import { speakLines } from "./story.js";
import { applyButton, axePanel, fixChooser, hasChoices, suggestionPanel, watchChoices } from "./suggestions.js";
import { action, element, icon, modeLabels, snippet, statusLabels, timeElement } from "./ui.js";
import { once, prefersReducedMotion, verticalCutReveal } from "./motion.js";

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
    const detail = [entry.directText, attribute].filter(Boolean).join(", ");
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
  const label = run.mode === "scan" && run.status === "blocked" ? "Needs a person" : statusLabels[run.status] || run.status;
  const badge = element("span", "result-badge", label);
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

const gateSignals = [
  ["sie", "SIE", "reads the report"],
  ["chromium", "Chromium", "renders the page"],
  ["source", "Source", "checks the markup"],
];

// The odd one out is the dissenter: a finding named by at least two signals is the consensus.
function gateConsensus(gate) {
  const votes = new Map();
  for (const [keyName] of gateSignals) {
    const found = gate[keyName].found;
    if (found.length === 1) votes.set(found[0], (votes.get(found[0]) || 0) + 1);
  }
  return [...votes].find(([, count]) => count >= 2)?.[0];
}

function gatePanel(run) {
  const gate = run.gate;
  const section = element("section", "gate-panel");
  section.dataset.agreed = Boolean(gate.agreed);
  const heading = element("div", "section-row");
  heading.append(element("h4", "panel-label", "Agreement gate"),
    element("span", "engine-caption", "3 independent signals"));
  section.append(heading);
  section.append(element("p", "muted panel-note",
    "Landmark edits only when the model, the browser and the source all name the same fix. One dissent and nothing changes."));
  const consensus = gateConsensus(gate);
  const list = element("ol", "gate-signals");
  for (const [keyName, name, role] of gateSignals) {
    const signal = gate[keyName];
    const agrees = signal.found.length === 1 && signal.found[0] === consensus;
    const row = element("li", "gate-signal");
    row.dataset.state = agrees ? "agree" : "dissent";
    const marker = element("span", "check-marker");
    marker.dataset.passed = agrees;
    marker.append(icon(agrees ? "check" : "close"));
    const text = element("div", "gate-text");
    const title = element("p", "gate-source");
    title.append(element("strong", "", name), ` ${role}`);
    const finding = element("p", "gate-finding", signal.labels.join(" + ") || "Nothing found");
    finding.prepend(element("span", "visually-hidden", agrees ? "Agrees: " : "Differs: "));
    text.append(title, finding, element("small", "", signal.detail));
    row.append(marker, text);
    list.append(row);
  }
  section.append(list);
  const dissenters = gateSignals.filter(([keyName]) => {
    const found = gate[keyName].found;
    return !(found.length === 1 && found[0] === consensus);
  }).map(([, name]) => name);
  const verdictText = gate.agreed ? "All three agree. A fix is proposed for your review." : stopReason(gate, dissenters);
  const verdict = element("p", "gate-verdict");
  section.append(verticalCutReveal(verdict, verdictText, { key: `${run.id}:gate` }));
  return section;
}

function stopReason(gate, dissenters) {
  if (gate.chromium.found.includes("name")) return "Intent is unknown. Landmark will not guess; a person decides.";
  return dissenters.length === 1 ? `${dissenters[0]} disagrees with the other two. No edit is made; the case is held for a person.`
    : "The signals disagree. No edit is made; the case is held for a person.";
}

function outlineLines(outline) {
  return outline ? outline.split("\n") : [];
}

// Turns an accessibility-tree line into roughly what a screen reader says.
function spoken(line) {
  const text = line.trim().replace(/^- /, "").replace(/:$/, "");
  const match = text.match(/^([\w-]+)(?: "(.*?)")?(.*)$/);
  if (!match) return text;
  const [, role, name, rest] = match;
  const states = [...rest.matchAll(/\[([\w-]+)(?:=([^\]]*))?\]/g)].map(([, key, value]) => {
    if (key === "level") return `level ${value}`;
    if (key === "current") return "current page";
    if (key === "disabled") return "dimmed";
    return value ? `${key} ${value}` : key;
  });
  return [name, [role.replace(/-/g, " "), ...states].join(" ")].filter(Boolean).join(", ");
}

function treeBlock(title, outline, highlighted, tone, emptyText, key) {
  const figure = element("figure", "sr-column");
  figure.dataset.tone = tone;
  figure.append(element("figcaption", "", title));
  if (!outline) {
    figure.append(element("p", "muted empty-evidence", emptyText));
    return figure;
  }
  const surface = element("pre", "sr-tree");
  surface.tabIndex = 0;
  surface.setAttribute("aria-label", `${title} accessibility tree`);
  const code = element("code");
  const lines = outlineLines(outline);
  for (const [index, line] of lines.entries()) {
    if (highlighted.has(line)) {
      const mark = element("mark", "sr-mark", line);
      if (key && once(`${key}:${tone}:${index}`)) mark.dataset.sweep = "true";
      code.append(mark);
    } else {
      code.append(element("span", "", line));
    }
    if (index < lines.length - 1) code.append("\n");
  }
  surface.append(code);
  figure.append(surface);
  const marks = Array.from(code.querySelectorAll(".sr-mark"));
  if (marks.length) {
    marks.forEach((mark) => { mark.dataset.say = spoken(mark.textContent); });
    const listen = element("button", "listen-button listen-small", `Listen to ${title.toLowerCase()}`);
    listen.type = "button";
    listen.setAttribute("aria-pressed", "false");
    listen.addEventListener("click", () => speakLines(listen, marks));
    figure.append(listen);
  }
  return figure;
}

function screenReaderChanges(run) {
  const outline = run.screenReader || {};
  const before = outlineLines(outline.before);
  const after = outlineLines(outline.after);
  const afterSet = new Set(after);
  const beforeSet = new Set(before);
  const normalize = (line) => line.trim().replace(/:$/, "").replace(/ \[current=[^\]]*\]$/, "");
  const targets = new Set(Object.values(run.witness?.before || {})
    .map((observed) => observed?.accessibilitySnapshot?.split("\n")[0])
    .filter(Boolean).map(normalize));
  const removed = new Set(outline.after ? before.filter((line) => !afterSet.has(line))
    : before.filter((line) => targets.has(normalize(line)) || /^\s*- button$/.test(line)));
  const added = new Set(after.filter((line) => !beforeSet.has(line)));
  return { removed, added };
}

function screenReaderPanel(run) {
  const outline = run.screenReader;
  const section = element("section", "proof-panel sr-panel");
  const heading = element("div", "section-row");
  heading.append(element("h4", "panel-label", "What a screen reader gets"),
    element("span", "engine-caption", "Chromium accessibility tree"));
  section.append(heading);
  section.append(element("p", "muted panel-note",
    "What a screen reader receives. To sighted users the page looks the same both times."));
  const { removed, added } = screenReaderChanges(run);
  const grid = element("div", "sr-grid");
  const pendingText = run.status === "proposed" ? "Appears after approval, from a fresh browser."
    : run.status === "clean" ? "Nothing needed fixing, so there is no after state."
      : "No change was made, so there is no after state.";
  grid.append(
    treeBlock("Before", outline.before, removed, "before", "", run.id),
    treeBlock("After", outline.after, added, "after", pendingText, run.id),
  );
  section.append(grid);
  if ((outline.before || "").includes("[current=") || (outline.after || "").includes("[current=")) {
    section.append(element("p", "muted panel-note",
      "Chromium’s snapshot omits aria-current, so the current-page state on the link is added from the browser’s DOM check."));
  }
  return section;
}

let playing = null;

function stopPlaying() {
  if (!playing) return;
  playing.audio?.pause();
  if ("speechSynthesis" in window) window.speechSynthesis.cancel();
  playing.button.textContent = playing.label;
  playing = null;
}

// Plays the whole page as a screen reader reads it: SIE's voice when it is set up, the browser's own otherwise.
async function playPage(button, run, part) {
  if (playing?.button === button) {
    stopPlaying();
    return;
  }
  stopPlaying();
  const state = { button, label: button.textContent };
  playing = state;
  button.textContent = "Stop";
  const base = `/api/runs/${encodeURIComponent(run.id)}`;
  const suffix = part === "after" ? "-after" : "";
  const finish = () => { if (playing === state) stopPlaying(); };
  try {
    const response = await fetch(`${base}/listen${suffix}`);
    if (playing !== state) return;
    if (response.ok) {
      state.audio = new Audio(URL.createObjectURL(await response.blob()));
      state.audio.addEventListener("ended", finish);
      await state.audio.play();
      return;
    }
    const words = await (await fetch(`${base}/words${suffix}`)).json();
    if (playing !== state || !words.text || !("speechSynthesis" in window)) return finish();
    // Chrome stops a long utterance part-way, so the page is read in short pieces, one after another.
    const pieces = words.text.match(/[^.]+(?:\.+|$)/g)?.map((piece) => piece.trim()).filter(Boolean) || [];
    pieces.forEach((piece, index) => {
      const utterance = new SpeechSynthesisUtterance(piece);
      utterance.rate = 1.05;
      if (index === pieces.length - 1) utterance.onend = finish;
      utterance.onerror = (event) => { if (event.error !== "interrupted" && event.error !== "canceled") finish(); };
      window.speechSynthesis.speak(utterance);
    });
    if (!pieces.length) finish();
  } catch {
    finish();
  }
}

function wholePageListen(run) {
  const row = element("div", "listen-row");
  const outline = run.screenReader || {};
  for (const [part, label] of [["before", "Hear the whole page"], ["after", "Hear it after the fix"]]) {
    if (!outline[part]) continue;
    const button = element("button", "listen-button", label);
    button.type = "button";
    button.addEventListener("click", () => playPage(button, run, part));
    row.append(button);
  }
  row.append(element("p", "muted panel-note",
    "Read aloud as a screen reader says it, in SIE’s Kokoro voice (your browser’s voice without SIE)."));
  return row;
}

function upstreamPanel(run) {
  const audit = run.upstream;
  const section = element("section", "upstream-panel");
  section.dataset.identical = Boolean(audit.identical);
  const heading = element("div", "section-row");
  heading.append(element("h4", "panel-label", "Compared with Bootstrap’s merged fix"));
  const link = element("a", "pr-link", `PR #${audit.pr}`);
  link.href = audit.url;
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  link.append(icon("external"));
  heading.append(link);
  section.append(heading);
  const verdict = element("p", "upstream-verdict");
  verticalCutReveal(verdict, audit.identical ? "Identical to the fix Bootstrap’s maintainers merged."
    : "Partly matches the fix Bootstrap’s maintainers merged.", { key: `${run.id}:upstream` });
  const score = element("p", "upstream-score");
  section.append(verdict);
  section.append(element("p", "muted panel-note",
    "Compared only after the fix was proven. Landmark never sees the merged fix before."));
  const details = element("details", "run-report");
  details.append(element("summary", "", "Show Bootstrap’s diff"), codeBlock(audit.diff, "diff"));
  section.append(details);
  return section;
}

function rankingsPanel(run) {
  const section = element("section", "proof-panel ranking-panel");
  const heading = element("div", "section-row");
  heading.append(element("h4", "panel-label", "Which fix SIE picked"), element("span", "engine-caption", modeLabels[run.engine] || run.engine));
  section.append(heading);
  section.append(element("p", "muted panel-note",
    "SIE scored each known fix against the report. Landmark acts only if the top pick matches the bug the browser found."));
  if (!run.rankings?.length) {
    section.append(element("p", "muted empty-evidence", "The ranking engine returned no playbooks."));
    return section;
  }
  const list = element("ol", "ranking-list");
  const numberFormat = new Intl.NumberFormat(undefined, { maximumFractionDigits: 4 });
  for (const [index, rank] of run.rankings.entries()) {
    const row = element("li");
    row.append(element("span", "rank-name", rank.title));
    if (typeof rank.score === "number" && Number.isFinite(rank.score)) {
      if (rank.score >= 0.1) row.style.setProperty("--match", Math.min(100, rank.score * 100).toFixed(1));
      row.title = `Score ${numberFormat.format(rank.score)}`;
      const score = element("span", "rank-score");
      score.append(element("span", "visually-hidden", `Score ${numberFormat.format(rank.score)}`));
      if (index === 0) score.append(element("span", "best-match", "Best match"));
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
  heading.append(element("h4", "panel-label", "Similar past fixes, found by SIE"),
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
    const reranked = typeof result.rerankScore === "number";
    row.title = `${reranked ? "Rerank score" : "Cosine similarity"} ${numberFormat.format(reranked ? result.rerankScore : result.similarity)}`;
    row.append(link);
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

function outsideLink(href, text) {
  const link = element("a", "", text);
  link.href = href;
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  link.append(element("span", "visually-hidden", " (opens in a new tab)"));
  return link;
}

// Where this HTML came from, shown above the code so anyone can compare it with the original.
function sourceOrigin(item) {
  const line = element("p", "source-origin");
  if (item.savedFrom) {
    line.append(element("strong", "", "Saved from "), outsideLink(item.savedFrom, item.savedFrom.replace(/^https?:\/\//, "")),
      item.savedOn ? ` on ${new Date(`${item.savedOn}T12:00:00`).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" })}` : "",
      ". Scripts were removed; nothing else was changed.");
    return line;
  }
  if (item.kind === "historical" && item.sourceRevision && item.sourcePath) {
    const lines = item.sourceLines ? `#L${item.sourceLines[0]}-L${item.sourceLines[1]}` : "";
    line.append(element("strong", "", "From Bootstrap’s code "),
      outsideLink(`https://github.com/twbs/bootstrap/blob/${item.sourceRevision}/${item.sourcePath}${lines}`, item.sourcePath),
      ", as it was just before their team fixed this bug.");
    return line;
  }
  if (item.kind === "challenge") {
    line.append("Made for this test: a toolbar whose buttons have no name and no clear purpose.");
    return line;
  }
  return null;
}

export function sourceView(item) {
  const panel = element("section", "source-panel");
  const origin = sourceOrigin(item);
  if (origin) panel.append(origin);
  const header = element("header", "section-row source-header");
  header.append(element("h3", "panel-label", item.kind === "page" ? "The page’s HTML" : "HTML excerpt"), element("code", "file-path", item.sourcePath));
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
  text.append(element("p", "", "Approving applies it to a private copy and rechecks it in a fresh browser."));
  const digest = element("p", "digest-line", "Your approval covers this exact change only.");
  digest.title = `Digest ${run.digest}`;
  text.append(digest);
  const verifying = pending?.type === "approve";
  const approve = action(verifying ? "Verifying in Chromium…" : "Approve & verify", "button button-approve", () => onApprove(run), verifying ? undefined : "arrow");
  approve.id = "approve-run";
  if (verifying) approve.prepend(element("span", "spinner"));
  const wait = element("p", "field-hint approval-wait", "Apply your changes first, then approve the new lines.");
  watchChoices(run, approve, () => {
    const changed = hasChoices(run);
    approve.disabled = busy || !run.digest || changed;
    wait.hidden = !changed;
  });
  text.append(wait);
  section.append(text, approve);
  return section;
}

// Plain-language story of the run, revealed one step at a time the first time it is shown.
function heardLine(lines, lead, tone) {
  const words = [...lines].map(spoken).filter(Boolean).slice(0, 2);
  if (!words.length) return null;
  const row = element("div", "heard-line");
  row.dataset.tone = tone;
  const quote = element("p");
  quote.append(`${lead} `);
  const items = words.map((text) => {
    const said = element("q", "", text);
    said.dataset.say = text;
    return said;
  });
  items.forEach((said, index) => quote.append(...(index ? [" and ", said] : [said])));
  const listen = element("button", "listen-button listen-small", "Listen");
  listen.type = "button";
  listen.setAttribute("aria-pressed", "false");
  listen.setAttribute("aria-label", `Listen: ${lead.toLowerCase()} ${words.join(" and ")}`);
  listen.addEventListener("click", () => speakLines(listen, items));
  row.append(quote, listen);
  return row;
}

const TOKEN = /\s+|[^\s=<>"]+="[^"]*"|<\/?[^\s<>/]+|\/?>|[^\s<>]+/g;

// Marks the tokens of `a` that are not part of the longest common sequence with `b`.
function changedTokens(a, b) {
  const rows = a.length + 1, cols = b.length + 1;
  const table = Array.from({ length: rows }, () => new Uint16Array(cols));
  for (let i = a.length - 1; i >= 0; i -= 1) {
    for (let j = b.length - 1; j >= 0; j -= 1) {
      table[i][j] = a[i] === b[j] ? table[i + 1][j + 1] + 1 : Math.max(table[i + 1][j], table[i][j + 1]);
    }
  }
  const keptA = new Set(), keptB = new Set();
  for (let i = 0, j = 0; i < a.length && j < b.length;) {
    if (a[i] === b[j]) { keptA.add(i); keptB.add(j); i += 1; j += 1; }
    else if (table[i + 1][j] >= table[i][j + 1]) i += 1;
    else j += 1;
  }
  return [a.map((_, i) => !keptA.has(i) && a[i].trim() !== ""), b.map((_, j) => !keptB.has(j) && b[j].trim() !== "")];
}

function markedCode(tokens, marks, tag) {
  const code = element("code", "change-code");
  let plainText = "";
  const flush = () => { if (plainText) { code.append(plainText); plainText = ""; } };
  tokens.forEach((token, index) => {
    if (!marks[index]) { plainText += token; return; }
    flush();
    code.append(element(tag, "", token));
  });
  flush();
  return code;
}

function changeRow(kind, text, tokens, marks) {
  const row = element("div", "change-row");
  row.dataset.kind = kind;
  row.append(element("span", "change-tag", kind === "removed" ? "Before" : "After"),
    tokens ? markedCode(tokens, marks, kind === "removed" ? "del" : "ins") : element("code", "change-code", text));
  return row;
}

// The diff as before/after pairs, with only the changed words highlighted.
function changeLines(diff, limit = 4) {
  const pairs = [];
  let removed = [], added = [];
  const close = () => {
    const count = Math.max(removed.length, added.length);
    for (let index = 0; index < count; index += 1) pairs.push([removed[index], added[index]]);
    removed = []; added = [];
  };
  for (const line of (diff || "").split("\n")) {
    if (/^(---|\+\+\+)/.test(line)) continue;
    // Pictures written into the page are shortened, so the change itself stays readable.
    if (line.startsWith("-")) { if (added.length) close(); removed.push(snippet(line.slice(1).trim())); }
    else if (line.startsWith("+")) added.push(snippet(line.slice(1).trim()));
    else close();
  }
  close();
  if (!pairs.length) return null;
  const block = element("div", "change-list");
  block.setAttribute("role", "group");
  block.setAttribute("aria-label", "The exact change");
  pairs.slice(0, limit).forEach(([before, after], index) => {
    const pair = element("div", "change-pair");
    if (pairs.length > 1) pair.append(element("p", "change-count", `Change ${index + 1} of ${pairs.length}`));
    if (before != null && after != null) {
      const a = before.match(TOKEN) || [], b = after.match(TOKEN) || [];
      const [marksA, marksB] = changedTokens(a, b);
      pair.append(changeRow("removed", before, a, marksA), changeRow("added", after, b, marksB));
    } else if (before != null) pair.append(changeRow("removed", before));
    else pair.append(changeRow("added", after));
    block.append(pair);
  });
  if (pairs.length > limit) block.append(element("p", "mini-more", `${pairs.length - limit} more ${pairs.length - limit === 1 ? "change" : "changes"} in the technical details`));
  return block;
}

function plain(text) {
  return String(text || "").replace(/^Chromium/, "The browser").replace(/Chromium/g, "the browser");
}

function storyStep(list, stepState, title, ...body) {
  const step = element("li", "story-step");
  step.dataset.state = stepState;
  step.style.setProperty("--i", list.children.length);
  const marker = element("span", "story-marker");
  marker.setAttribute("aria-hidden", "true");
  if (stepState === "done") marker.append(icon("check"));
  else if (stepState === "stop") marker.append(icon("close"));
  else marker.append(String(list.children.length + 1));
  const text = element("div", "story-text");
  text.append(element("h4", "step-title", title), ...body.filter(Boolean));
  step.append(marker, text);
  list.append(step);
  return step;
}

function findingList(findings) {
  const list = element("ul", "finding-list");
  for (const finding of findings) {
    const row = element("li", "finding");
    row.dataset.kind = finding.kind;
    row.append(element("strong", "", finding.title), element("span", "finding-note", finding.fix));
    if (finding.accepted !== undefined) row.append(element("span", "finding-accepted", "You accepted this suggestion"));
    if (finding.where) row.append(element("code", "finding-where", snippet(finding.where)));
    list.append(row);
  }
  return list;
}

function longFindingList(findings) {
  if (findings.length <= 6) return [findingList(findings)];
  const more = element("details", "suggestion-more");
  more.append(element("summary", "", `Show ${findings.length - 6} more`), findingList(findings.slice(6)));
  return [findingList(findings.slice(0, 6)), more];
}

function axeLine(run) {
  const before = run.axe?.before;
  if (!before) return null;
  const total = (result) => result.violations.reduce((sum, item) => sum + item.count, 0);
  const text = run.axe.after
    ? `axe, a separate checker, agrees the page improved: ${total(before)} problems before, ${total(run.axe.after)} after.`
    : `axe, the checker most teams use, found ${total(before)} here.`;
  return element("p", "axe-line", run.axe.after && total(run.axe.after) >= total(before) ? `axe, a separate checker, found ${total(before)} before and ${total(run.axe.after)} after.` : text);
}

const journeyWords = {
  Checkout: "Blocks paying", Cart: "Blocks the cart", "Sign-in": "Blocks signing in", Search: "Blocks searching",
  Navigation: "Blocks getting around", Product: "Blocks choosing a product", Content: "In the page content", Footer: "In the footer",
};
const plural = (count, word) => `${count} ${word}${count === 1 ? "" : "s"}`;

function startStep(list, run) {
  const findings = run.findings || [];
  const order = run.priority;
  const byKey = new Map(findings.map((finding) => [finding.key, finding]));
  const body = [];
  if (order?.first?.length) {
    const first = element("ol", "first-list");
    for (const entry of order.first) {
      const finding = byKey.get(entry.key);
      if (!finding) continue;
      const row = element("li", "first-item");
      row.dataset.kind = finding.kind;
      row.append(element("strong", "", finding.title), element("span", "finding-journey", journeyWords[entry.journey] || entry.journey));
      if (finding.where) row.append(element("code", "finding-where", snippet(finding.where)));
      first.append(row);
    }
    body.push(element("p", "", order.method?.method === "sie"
      ? "SIE’s GLiClass model ranked them by the task each one blocks."
      : "Ranked by the task each one blocks, from nearby words."), first);
  }
  if (order?.causes?.length) {
    const top = order.causes.slice(0, 3);
    const causes = element("ul", "cause-list");
    for (const group of top) {
      const title = byKey.get(group.keys[0])?.title || "The same problem";
      causes.append(element("li", "", `${title}: ${group.count} times, all on ${group.label}.`));
    }
    body.push(element("p", "", `${order.summary.grouped} of ${order.summary.problems} problems share a cause. Fix each once:`), causes);
  }
  if (run.widgets?.length) {
    body.push(element("p", "widget-callout",
      `This page loads ${run.widgets.join(" and ")}, an accessibility overlay. Every problem here was still there with it running.`));
  }
  const tested = run.behaviour;
  if (tested) {
    const parts = [];
    if (tested.tabStops) parts.push(`pressed Tab ${tested.tabStops} times`);
    if (tested.reflow) parts.push("shrank the page to a 320-pixel phone");
    if (tested.spacing) parts.push("widened the text spacing");
    if (tested.motion) parts.push("switched on reduced motion");
    if (tested.forms) parts.push(`sent ${plural(tested.forms, "form")} empty`);
    if (parts.length) body.push(element("p", "story-calm", `To find these, it ${parts.join(", ")}.`));
    if (tested.focusByScript) body.push(element("p", "story-calm",
      `${plural(tested.focusByScript, "control")} may have a focus ring drawn by the site’s scripts, which don’t run in a copy. Not counted: press Tab on the real page to check.`));
  }
  const truth = run.truth;
  if (truth?.status === "abstained") {
    body.push(element("p", "story-calm", `Names weren’t checked for truth: ${truth.reason}`));
  } else if (truth) {
    const checked = [["images", "picture"], ["links", "link"], ["fields", "label"], ["sections", "heading"]]
      .filter(([name]) => truth.checked[name]).map(([name, word]) => plural(truth.checked[name], word));
    if (checked.length) body.push(element("p", "story-calm",
      `SIE checked that ${checked.length > 1 ? `${checked.slice(0, -1).join(", ")} and ${checked.at(-1)}` : checked[0]} say what they are. ${truth.found ? `${plural(truth.found, "name")} looked wrong.` : "None looked wrong."}`
      + (truth.checked.icons ? ` It named ${truth.named || 0} of ${plural(truth.checked.icons, "unnamed icon button")}, where SIE’s vision model and SigLIP agreed.` : "")));
  }
  if (body.length) storyStep(list, "done", order?.first?.length ? "Fix these first" : "What it tested", ...body);
}

function applyRow(run, busy, pending, onApply) {
  const row = element("div", "apply-row");
  const note = element("p", "field-hint", "Changed your choices? Apply them, and Landmark rewrites and rechecks the lines.");
  row.append(applyButton(run, { busy, pending, onApply }), note);
  return row;
}

function scanStory(run, pending, busy, onApprove, onApply) {
  const list = element("ol", "run-story");
  list.setAttribute("aria-label", "What Landmark did, step by step");
  if (!prefersReducedMotion() && once(`${run.id}:${run.status}:${pending?.type || ""}:story`)) list.dataset.reveal = "true";
  const findings = run.findings || [];
  const fixable = findings.filter((finding) => finding.fix);
  const leftOut = findings.filter((finding) => finding.skipped);
  const person = findings.filter((finding) => finding.person && !finding.skipped);
  const editable = !run.reportOnly && ["proposed", "blocked"].includes(run.status);
  // One button sends every choice. It sits beside the approval when there is a change to approve.
  const applyNearApproval = editable && Boolean(run.diff) && run.status === "proposed";
  const applyWithFixes = editable && !applyNearApproval && !person.length && (fixable.length + leftOut.length) > 0;
  if (run.status === "failed" && !findings.length) {
    storyStep(list, "stop", "It couldn’t open the page", element("p", "", plain(run.decision)));
    return list;
  }
  storyStep(list, "done", "It checked the whole page on its own",
    element("p", "", findings.length
      ? `It found ${plural(findings.length, "problem")}. ${fixable.length ? `It can fix ${fixable.length} safely` : "None has a safe fix"}${person.length ? `, and ${person.length} need${person.length === 1 ? "s" : ""} a person.` : "."}`
      : "No problems found. Download the report to keep a record."),
    run.stylesMissing ? element("p", "story-calm", typeof run.stylesMissing === "number"
      ? `${plural(run.stylesMissing, "stylesheet")} couldn’t be read from ${run.stylesMissing === 1 ? "its server" : "their servers"}, so text colors were not checked, and sizes may differ from what you saw.`
      : "Text colors weren’t checked: they live in files that weren’t included.") : null,
    run.unsure?.contrast ? element("p", "", `${plural(run.unsure.contrast, "text")} couldn’t be measured for contrast, because of a picture, a gradient or an effect that needs the page’s scripts. Check ${run.unsure.contrast === 1 ? "it" : "them"} by eye.`) : null,
    axeLine(run),
    run.screenReader?.before ? wholePageListen(run) : null);
  startStep(list, run);
  const certain = [...fixable, ...leftOut];
  if (certain.length) storyStep(list, "done", run.reportOnly ? `${certain.length === 1 ? "This has" : `These ${certain.length} have`} a certain fix` : `It can fix ${certain.length === 1 ? "this" : `these ${certain.length}`}`,
    ...(editable
      ? [element("p", "", "Untick a fix to leave that part of the page as it is."),
        ...fixChooser(run, certain, { editable }),
        applyWithFixes ? applyButton(run, { busy, pending, onApply }) : null]
      : longFindingList(certain)));
  if (person.length) storyStep(list, "person", `${person.length === 1 ? "This needs" : `These ${person.length} need`} a person`,
    element("p", "", run.reportOnly || !["proposed", "blocked"].includes(run.status)
      ? "Each has a suggested fix for the page’s team."
      : "Each has a suggested fix. Nothing is applied unless you choose it."),
    suggestionPanel(run, person, { busy, pending, onApply, applyHere: !applyNearApproval }),
    !fixable.length ? element("p", "story-calm", "Nothing was changed. Download the report to share it.") : null);
  if (run.reportOnly && findings.length) storyStep(list, "stop", "It stopped here, on purpose",
    element("p", "", "This is a copy of a live page, so Landmark only reports. For fixes, upload the page’s own HTML."));
  if (run.diff) {
    if (run.status === "proposed") {
      storyStep(list, "wait", fixable.length === 1 ? "It wrote the fix. Approve it?" : "It wrote the fixes. Approve them?",
        element("p", "", "Every changed line. Nothing is applied until you approve."),
        changeLines(run.diff, 8),
        applyNearApproval ? applyRow(run, busy, pending, onApply) : null,
        approvalPanel(run, pending, busy, onApprove));
      storyStep(list, pending?.type === "approve" ? "wait" : "todo",
        pending?.type === "approve" ? "Rechecking the page in a fresh browser…" : "Next, it rechecks the page in a fresh browser",
        element("p", "", "Saved only if every fix works and nothing new breaks."));
    } else {
      storyStep(list, "done", fixable.length === 1 ? "It wrote the fix, and you approved it" : "It wrote the fixes, and you approved them", changeLines(run.diff, 8));
      if (run.status === "verified") {
        storyStep(list, "done", "Fixed, and proven in a fresh browser",
          element("p", "", `All ${plural(run.after.length, "check")} passed. Nothing new broke. Download the fixed page or pull request above.`),
          person.length ? element("p", "story-calm", `The pull request lists the ${plural(person.length, "problem")} left for a person.`) : null);
      } else if (run.status === "failed") {
        storyStep(list, "stop", "A fix didn’t pass the recheck", element("p", "", "Some checks failed, so nothing was saved."));
      }
    }
  }
  return list;
}

function runStory(run, pending, busy, onApprove, onApply) {
  if (run.mode === "scan") return scanStory(run, pending, busy, onApprove, onApply);
  const list = element("ol", "run-story");
  list.setAttribute("aria-label", "What Landmark did, step by step");
  if (!prefersReducedMotion() && once(`${run.id}:${run.status}:${pending?.type || ""}:story`)) list.dataset.reveal = "true";
  const { removed, added } = screenReaderChanges(run);
  const failing = (run.before || []).find((check) => !check.passed);

  storyStep(list, failing ? "done" : "stop", failing ? "It found the bug" : "It could not confirm a bug",
    element("p", "", failing ? plain(failing.detail) : "The browser didn’t show the problem described in the report."),
    heardLine(removed, "A screen reader says", "before"));

  if (run.gate) {
    const consensus = gateConsensus(run.gate);
    const chips = element("ul", "signal-chips");
    const names = { sie: "SIE read the report", chromium: "The browser saw the bug", source: "The code allows the fix" };
    const dissenters = [];
    for (const [keyName, name] of gateSignals) {
      const found = run.gate[keyName].found;
      const agrees = found.length === 1 && found[0] === consensus;
      if (!agrees) dissenters.push(name);
      const chip = element("li", "signal-chip", names[keyName]);
      chip.dataset.agrees = agrees;
      chip.prepend(icon(agrees ? "check" : "close"), element("span", "visually-hidden", agrees ? "Agrees: " : "Differs: "));
      chips.append(chip);
    }
    if (run.gate.agreed) {
      const pick = run.rankings?.[0]?.title;
      storyStep(list, "done", "Three separate checks agree on one fix", chips,
        pick ? element("p", "story-pick", `The fix: ${pick}.`) : null);
    } else {
      storyStep(list, "stop", "The checks disagree, so it stopped", chips,
        element("p", "", stopReason(run.gate, dissenters)),
        element("p", "story-calm", "Nothing was changed. A person should decide this one."));
    }
  }

  if (run.diff) {
    if (run.status === "proposed") {
      storyStep(list, "wait", "It wrote the fix. Approve it?", element("p", "", "The whole change. Nothing is applied until you approve it."),
        changeLines(run.diff), approvalPanel(run, pending, busy, onApprove));
    } else {
      storyStep(list, "done", "It wrote the fix, and you approved it", changeLines(run.diff));
    }
  }

  if (run.status === "proposed") {
    storyStep(list, pending?.type === "approve" ? "wait" : "todo",
      pending?.type === "approve" ? "Rechecking it in a fresh browser…" : "Next, it rechecks the page in a fresh browser",
      element("p", "", "Saved only if every check passes."));
  } else if (run.status === "verified") {
    const upstream = run.upstream ? element("p", "story-pick", run.upstream.identical
      ? "It’s the same fix Bootstrap’s maintainers merged." : "It partly matches the fix Bootstrap’s maintainers merged.") : null;
    storyStep(list, "done", "Fixed, and proven in a fresh browser", element("p", "", "Every check passed. Download the fixed page or pull request above."),
      heardLine(added, "Now a screen reader says", "after"), upstream);
  } else if (run.status === "failed") {
    storyStep(list, "stop", "The fix didn’t pass the recheck", element("p", "", "Some checks failed, so nothing was saved."));
  }
  return list;
}

export function runPanel(item, run, { pending, busy, onApprove, onApply }) {
  let surface = element("section", "run-panel");
  const heading = element("header", "run-header");
  const titleRow = element("div", "run-title-row");
  const title = element("h3", "run-title", "What Landmark did");
  title.id = "run-title";
  title.tabIndex = -1;
  titleRow.append(title, resultBadge(run));
  const download = element("a", "button button-outline", "Download the evidence (.json)");
  download.href = `/api/runs/${encodeURIComponent(run.id)}/proof`;
  download.download = `landmark-${run.id}.json`;
  download.append(icon("download"));
  const downloads = element("div", "run-downloads");
  if (run.status === "verified") {
    const repairedHtml = element("a", "button button-outline", "Download the fixed page");
    repairedHtml.href = `/api/runs/${encodeURIComponent(run.id)}/source`;
    repairedHtml.download = "";
    repairedHtml.append(icon("download"));
    downloads.append(repairedHtml);
    const pullRequest = element("a", "button button-outline", "Pull request (.md)");
    pullRequest.href = `/api/runs/${encodeURIComponent(run.id)}/pr`;
    pullRequest.download = "";
    pullRequest.append(icon("download"));
    downloads.append(pullRequest);
  }
  if (run.mode === "scan" && ["blocked", "clean", "reported"].includes(run.status)) {
    const report = element("a", "button button-outline", "Download the report (.md)");
    report.href = `/api/runs/${encodeURIComponent(run.id)}/report`;
    report.download = "";
    report.append(icon("download"));
    downloads.append(report);
  }
  if (run.mode === "scan" && run.status !== "failed") {
    const acr = element("a", "button button-outline", "Draft conformance report");
    acr.href = `/api/runs/${encodeURIComponent(run.id)}/acr`;
    acr.download = "";
    acr.append(icon("download"));
    downloads.append(acr);
  }
  heading.append(titleRow);
  if (downloads.childElementCount) heading.append(downloads);

  const context = element("p", "run-meta");
  context.append(timeElement(run.createdAt, true));
  if (typeof run.elapsedMs === "number") {
    const seconds = Math.max(1, Math.round(run.elapsedMs / 1000));
    context.append(element("span", "", `Took ${seconds} ${seconds === 1 ? "second" : "seconds"}`));
  }
  const decision = element("p", "decision", run.decision);
  surface.append(heading, context, runStory(run, pending, busy, onApprove, onApply));
  const technical = element("details", "tech-details");
  technical.append(element("summary", "", "See the technical details"));
  const parts = element("div", "tech-body");
  technical.append(parts);
  const realSurface = surface;
  surface = parts;
  const evidence = element("div", "evidence-download");
  evidence.append(element("p", "", run.mode === "scan"
    ? "Everything above in one file, for an auditor or a script."
    : "Everything above in one file, for an auditor or a script."), download);
  surface.append(evidence, decision);
  if (run.gate) surface.append(gatePanel(run));
  if (run.report !== item.report) {
    const report = element("details", "run-report");
    report.append(element("summary", "", "Custom report used for this run"), element("p", "", run.report));
    surface.append(report);
  }

  const observations = element("div", "check-grid");
  const afterEmpty = pending?.type === "approve" ? "A fresh browser check is running."
    : run.status === "proposed" ? "Runs after reviewer approval."
      : ["blocked", "reported"].includes(run.status) ? "The run stopped before applying a change." : "No after-checks were recorded.";
  const scan = run.mode === "scan";
  observations.append(scan
    ? checkPanel("Before: what the browser found", run.before || [], "No checks were recorded.",
      "A red cross is a problem it found.")
    : checkPanel("Before: the bug, reproduced", run.before || [], "No reproduction checks were recorded.",
      "A red cross is the reported bug, confirmed."));
  if (run.status !== "clean") {
    observations.append(checkPanel("After: checked in a fresh browser", run.after || [], afterEmpty,
      "Saved only if every check passes."));
  }
  if (run.after?.length) {
    const passed = run.after.filter((check) => check.passed).length;
    const score = element("p", "check-score");
    score.dataset.passed = passed === run.after.length;
    score.append(element("strong", "", passed === run.after.length ? "Every check passed" : "Some checks failed"),
      passed === run.after.length ? " in a fresh browser." : `: ${passed} of ${run.after.length} passed in a fresh browser.`);
    observations.lastElementChild.querySelector(".panel-label").after(score);
  }
  surface.append(observations);
  const second = axePanel(run);
  if (second) surface.append(second);
  if (run.screenReader?.before) surface.append(screenReaderPanel(run));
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
    diff.append(diffHeader, codeBlock(snippet(run.diff), "diff"));
    surface.append(diff);
  }
  if (run.upstream) surface.append(upstreamPanel(run));
  if (run.mode !== "scan") {
    surface.append(rankingsPanel(run));
    surface.append(precedentsPanel(run));
  }
  if (run.events?.length) surface.append(eventTimeline(run));
  realSurface.append(technical);
  return realSurface;
}
