import { action, element, icon, snippet } from "./ui.js";

// What the person has accepted so far, kept by run so a re-render never loses it.
const chosen = new Map();
const FIRST = 5;
const plural = (count, word) => `${count} ${word}${count === 1 ? "" : "s"}`;

export function ruleLink(rule) {
  if (!rule) return null;
  const good = rule.level === "Good practice";
  const link = element("a", "rule-chip", good ? "Good practice" : `WCAG ${rule.criterion}, Level ${rule.level}`);
  link.href = good ? rule.techniqueUrl : rule.url;
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  link.append(element("span", "visually-hidden", ` ${rule.name} (opens in a new tab)`));
  return link;
}

// Contrast problems that share the same two colors get one answer. Everything else is answered one by one.
function entries(findings) {
  const list = [];
  const colors = new Map();
  for (const finding of findings) {
    const group = finding.suggestion?.canApply && finding.suggestion.group;
    if (!group) list.push([finding]);
    else if (colors.has(group)) colors.get(group).push(finding);
    else {
      const shared = [finding];
      colors.set(group, shared);
      list.push(shared);
    }
  }
  return list;
}

function swatches(suggestion) {
  const row = element("span", "swatches");
  for (const [label, color] of [["Now", suggestion.attribute === "background-color" ? suggestion.background : suggestion.current], ["Suggested", suggestion.value]]) {
    const sample = element("span", "swatch", `${label} ${color}`);
    const behind = suggestion.attribute === "background-color";
    sample.style.color = behind ? suggestion.current : color;
    sample.style.background = behind && label === "Suggested" ? color : suggestion.background;
    row.append(sample);
  }
  row.setAttribute("aria-hidden", "true"); // the same colors are written out in the suggestion's text
  return row;
}

function suggestionRow(run, group, index, { onChange, editable }) {
  const [finding] = group;
  const suggestion = finding.suggestion;
  const row = element("li", "suggestion");
  const specific = finding.kind === "contrast"
    ? (group.length > 1 ? `${plural(group.length, "text")} with these colors. For example, ${finding.detail}` : finding.detail)
    : null;
  if (specific) row.append(element("span", "finding-note", specific));
  if (finding.where) row.append(element("code", "finding-where", snippet(finding.where)));
  if (!suggestion) {
    row.append(element("span", "finding-note", finding.person));
    return row;
  }
  const advice = element("p", "suggestion-advice");
  advice.append(element("strong", "", "Recommended: "), suggestion.summary);
  row.append(advice);
  if (suggestion.current) row.append(swatches(suggestion));
  row.append(element("p", "suggestion-basis", suggestion.value ? `Based on ${suggestion.basis}.` : `${suggestion.basis[0].toUpperCase()}${suggestion.basis.slice(1)}.`));
  if (finding.person.includes("Landmark tried")) row.append(element("p", "suggestion-basis", "Landmark tried your choice, and the problem was still there."));
  if (!editable || !suggestion.canApply) return row;

  const picks = chosen.get(run.id);
  const keys = group.map((item) => item.key);
  const id = `suggest-${run.id.slice(0, 8)}-${finding.kind}-${index}`;
  const controls = element("div", "suggestion-controls");
  const accept = element("input");
  accept.type = "checkbox";
  accept.id = id;
  accept.checked = picks.has(keys[0]);
  const acceptLabel = element("label", "suggestion-accept", group.length > 1 ? `Use this in all ${group.length} places` : "Use this");
  acceptLabel.htmlFor = id;
  acceptLabel.append(element("span", "visually-hidden", ` for: ${finding.title}, ${snippet(finding.where) || suggestion.summary}`.slice(0, 160)));
  const value = element("input", "text-input");
  value.type = "text";
  value.id = `${id}-value`;
  value.value = picks.get(keys[0]) ?? suggestion.value;
  value.autocomplete = "off";
  const names = { "aria-label": "Name", alt: "Description", title: "Page title", lang: "Language code", color: "Text color", "background-color": "Background" };
  const valueLabel = element("label", "suggestion-label", names[suggestion.attribute]);
  valueLabel.htmlFor = value.id;
  let decoration = null;
  const isDecoration = () => Boolean(decoration?.checked);
  const usable = () => isDecoration() || Boolean(value.value.trim());
  const sync = () => {
    if (accept.checked && usable()) for (const key of keys) picks.set(key, isDecoration() ? "" : value.value.trim());
    else for (const key of keys) picks.delete(key);
    accept.disabled = !usable();
    if (!usable()) accept.checked = false;
    value.disabled = isDecoration();
    onChange();
  };
  accept.addEventListener("change", sync);
  value.addEventListener("input", () => {
    accept.disabled = !usable();
    if (value.value.trim()) accept.checked = true; // typing an answer is choosing it
    sync();
  });
  controls.append(accept, acceptLabel, valueLabel, value);
  if (suggestion.attribute === "alt" && finding.kind === "image") {
    decoration = element("input");
    decoration.type = "checkbox";
    decoration.id = `${id}-decoration`;
    decoration.checked = picks.has(keys[0]) ? picks.get(keys[0]) === "" : Boolean(suggestion.decorative);
    const decorationLabel = element("label", "suggestion-label", "It’s only decoration");
    decorationLabel.htmlFor = decoration.id;
    decoration.addEventListener("change", () => {
      if (decoration.checked) accept.checked = true;
      sync();
    });
    controls.append(decoration, decorationLabel);
  }
  accept.disabled = !usable();
  value.disabled = isDecoration();
  row.append(controls);
  return row;
}

export function suggestionPanel(run, findings, { busy, pending, onApply }) {
  if (!chosen.has(run.id)) chosen.set(run.id, new Map());
  const picks = chosen.get(run.id);
  const editable = !run.reportOnly && ["proposed", "blocked"].includes(run.status);
  const panel = element("div", "suggestions");
  const working = pending?.type === "suggest";
  const apply = action("", "button button-primary", () => onApply(run, Object.fromEntries(picks)));
  apply.id = "apply-suggestions";
  const all = action("Choose every ready suggestion", "button button-outline", () => {
    for (const finding of findings) {
      const { suggestion } = finding;
      if (suggestion?.canApply && !suggestion.needsInput && !suggestion.check && !picks.has(finding.key)) picks.set(finding.key, suggestion.value);
    }
    draw();
    all.focus();
  });
  const onChange = () => {
    apply.textContent = working ? "Trying them in a browser…" : picks.size ? `Add ${plural(picks.size, "chosen fix").replace("fixs", "fixes")} to the change` : "Choose a suggestion first";
    apply.disabled = busy || !picks.size;
  };
  const groups = element("div", "suggestion-groups");
  function draw() {
    const kinds = new Map();
    for (const finding of findings) {
      if (!kinds.has(finding.title)) kinds.set(finding.title, []);
      kinds.get(finding.title).push(finding);
    }
    const open = new Set([...groups.querySelectorAll("details[open]")].map((node) => node.dataset.title));
    groups.replaceChildren();
    for (const [title, members] of kinds) {
      const section = element("section", "finding finding-group");
      const heading = element("h5", "suggestion-title", title);
      if (members.length > 1) heading.append(element("span", "visually-hidden", ", "), element("span", "finding-count", `${members.length} places`));
      section.append(heading);
      const chip = ruleLink(members[0].rule);
      if (chip) section.append(chip);
      if (members[0].kind !== "contrast") section.append(element("p", "finding-note", members[0].detail));
      const rows = entries(members).map((group, index) => suggestionRow(run, group, index, { onChange, editable }));
      const list = element("ul", "suggestion-list");
      list.append(...rows.slice(0, FIRST));
      section.append(list);
      if (rows.length > FIRST) {
        const more = element("details", "suggestion-more");
        more.dataset.title = title;
        more.open = open.has(title);
        const rest = element("ul", "suggestion-list");
        rest.append(...rows.slice(FIRST));
        more.append(element("summary", "", `Show ${rows.length - FIRST} more`), rest);
        section.append(more);
      }
      groups.append(section);
    }
    onChange();
  }
  draw();
  if (editable && findings.some((finding) => finding.suggestion?.canApply)) {
    const bar = element("div", "suggestion-bar");
    if (working) apply.prepend(element("span", "spinner"));
    bar.append(apply, all, element("p", "field-hint", "You still approve the exact lines before anything is saved."));
    panel.append(groups, bar);
  } else panel.append(groups);
  return panel;
}

export function axePanel(run) {
  const before = run.axe?.before;
  if (!before) return null;
  const panel = element("section", "proof-panel axe-panel");
  const total = before.violations.reduce((sum, item) => sum + item.count, 0);
  panel.append(element("h4", "panel-label", "Second opinion: axe"),
    element("p", "muted panel-note", `axe-core ${before.version}, the checker most teams already use, looked at the same page on its own and found ${plural(total, "problem")}.`));
  if (before.violations.length) {
    const list = element("ul", "axe-list");
    const after = run.axe.after && new Map(run.axe.after.violations.map((item) => [item.id, item.count]));
    for (const item of before.violations) {
      const row = element("li");
      const link = element("a", "", item.help);
      link.href = item.helpUrl;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.append(icon("external"), element("span", "visually-hidden", " (opens in a new tab)"));
      row.append(link, element("span", "muted", after ? `${item.count} before, ${after.get(item.id) || 0} after` : plural(item.count, "place")));
      list.append(row);
    }
    panel.append(list);
  }
  return panel;
}
