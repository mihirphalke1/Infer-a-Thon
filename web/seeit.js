// "See it": the checked page the way other people meet it. Colour blindness and blur are filters
// drawn inside a copy of the real page (Chrome won't filter a frame from outside); "screen reader only" is what a blind visitor is told, one item at a time.
// The page sits in a sandboxed frame, so nothing in it runs.
import { element } from "./ui.js";

const MODES = [
  ["designed", "As designed", "As most sighted visitors see it."],
  ["deuteranopia", "Red-green colour blind", "Reds and greens look alike, so a red error or green “in stock” can vanish."],
  ["protanopia", "Red blind", "Reds look dark and brownish, so red warnings fade."],
  ["tritanopia", "Blue-yellow colour blind", "Blues and greens, and yellows and pinks, look alike."],
  ["blur", "Blurry vision", "Low vision before zooming in. Small, faint text goes first."],
  ["reader", "Screen reader only", "Only what a screen reader says, one item at a time. This is the page for a blind visitor."],
];

let chosen = { mode: "designed", after: false };

function choice(name, value, label, checked, onPick) {
  const wrap = element("label", "see-choice");
  const input = element("input");
  input.type = "radio";
  input.name = name;
  input.value = value;
  input.checked = checked;
  input.addEventListener("change", () => { if (input.checked) onPick(value); });
  wrap.append(input, element("span", "", label));
  return wrap;
}

async function readerList(run, after) {
  const box = element("div", "see-reader");
  box.setAttribute("role", "region");
  box.setAttribute("aria-label", "What a screen reader says");
  box.append(element("p", "see-reader-note", "Loading what a screen reader says…"));
  try {
    const response = await fetch(`/api/runs/${encodeURIComponent(run.id)}/words${after ? "-after" : ""}`, { cache: "no-store" });
    const body = await response.json();
    if (!response.ok) throw new Error(body.error || "Not available.");
    const list = element("ol", "see-reader-list");
    for (const phrase of body.text.split(/\.\s+/).map((part) => part.replace(/\.$/, "").trim()).filter(Boolean)) {
      const item = element("li", "", phrase);
      // The bare words that tell a listener nothing are the problem, so they stand out.
      if (/^(button|link|image|edit text|graphic)$/i.test(phrase)) item.classList.add("see-reader-empty");
      list.append(item);
    }
    const empty = list.querySelectorAll(".see-reader-empty").length;
    box.replaceChildren(list);
    if (empty) box.prepend(element("p", "see-reader-note see-reader-empty",
      `${empty} ${empty === 1 ? "item says" : "items say"} only what the control is, not what it does. They are in orange.`));
  } catch (error) {
    box.replaceChildren(element("p", "see-reader-note", `What a screen reader says isn’t available for this run. ${error.message}`));
  }
  return box;
}

export function seeItView(item, run) {
  const panel = element("section", "see-it");
  panel.setAttribute("aria-labelledby", "see-it-title");
  const title = element("h3", "panel-label", "See it the way other people do");
  title.id = "see-it-title";
  panel.append(title);
  if (!run) {
    panel.append(element("p", "muted", "Check the page first."));
    return panel;
  }
  const verified = run.status === "verified";
  if (!verified) chosen.after = false;

  const controls = element("div", "see-controls");
  const modes = element("fieldset", "see-modes");
  modes.append(element("legend", "", "Show the page"));
  const stage = element("div", "see-stage");
  const caption = element("p", "see-caption");
  caption.id = "see-caption";
  caption.setAttribute("aria-live", "polite");

  const draw = async () => {
    const [mode, label, about] = MODES.find(([name]) => name === chosen.mode);
    caption.textContent = about;
    if (mode === "reader") {
      stage.replaceChildren(await readerList(run, chosen.after));
      return;
    }
    const frame = element("iframe", "see-frame");
    frame.title = `The checked page${chosen.after ? " after the fix" : ""}, shown ${label.toLowerCase()}`;
    frame.setAttribute("sandbox", "");
    frame.loading = "lazy";
    frame.referrerPolicy = "no-referrer";
    // The server draws the colour or blur filter inside the copy: see_through in landmark/server.py.
    frame.src = `/api/runs/${encodeURIComponent(run.id)}/view${chosen.after ? "-after" : ""}?see=${mode}`;
    frame.dataset.mode = mode;
    stage.replaceChildren(frame);
  };

  for (const [mode, label] of MODES) {
    modes.append(choice("see-mode", mode, label, chosen.mode === mode, (value) => { chosen.mode = value; draw(); }));
  }
  controls.append(modes);
  if (verified) {
    const version = element("fieldset", "see-modes see-version");
    version.append(element("legend", "", "Which version"));
    version.append(choice("see-version", "before", "Before the fix", !chosen.after, () => { chosen.after = false; draw(); }),
      choice("see-version", "after", "After the fix", chosen.after, () => { chosen.after = true; draw(); }));
    controls.append(version);
  }
  panel.append(controls, caption, stage,
    element("p", "muted see-note", "Simulations, not a replacement for testing with real people."));
  draw();
  return panel;
}
