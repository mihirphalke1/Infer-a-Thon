// Interactive explainers for the story tabs: the Seen/Heard toggle, spoken
// screen-reader lines, the worked-example route and the tap-to-explain terms.

import { verticalCutReveal } from "./motion.js";

const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(attrs)) {
    if (name === "class") node.className = value;
    else if (name === "text") node.textContent = value;
    else node.setAttribute(name, value);
  }
  node.append(...children.filter((child) => child !== null && child !== undefined));
  return node;
}

// ---- Speaking lines the way a screen reader would --------------------------

let speaking = null;

function stopSpeaking() {
  if (!speaking) return;
  const { button, items, timers } = speaking;
  speaking = null;
  timers.forEach(clearTimeout);
  if ("speechSynthesis" in window) window.speechSynthesis.cancel();
  items.forEach((item) => item.classList.remove("is-speaking"));
  button.textContent = button.dataset.label || "Listen";
  button.setAttribute("aria-pressed", "false");
}

// Highlights each line as it is read. With no speech engine the captions still play.
export function speakLines(button, items) {
  if (speaking?.button === button) {
    stopSpeaking();
    return;
  }
  stopSpeaking();
  button.dataset.label ||= button.textContent;
  button.textContent = "Stop";
  button.setAttribute("aria-pressed", "true");
  const state = { button, items, timers: [] };
  speaking = state;
  const canSpeak = "speechSynthesis" in window && typeof SpeechSynthesisUtterance === "function";

  const play = (index) => {
    if (speaking !== state) return;
    items.forEach((item, position) => item.classList.toggle("is-speaking", position === index));
    if (index >= items.length) {
      stopSpeaking();
      return;
    }
    const text = items[index].dataset.say || items[index].textContent;
    let advanced = false;
    const next = () => {
      if (advanced) return;
      advanced = true;
      play(index + 1);
    };
    if (canSpeak) {
      const utterance = new SpeechSynthesisUtterance(text);
      utterance.rate = 1.05;
      utterance.onend = () => state.timers.push(setTimeout(next, 220));
      utterance.onerror = next;
      window.speechSynthesis.speak(utterance);
      // Some browsers never fire onend; keep the captions moving regardless.
      state.timers.push(setTimeout(next, 900 + text.length * 75));
    } else {
      state.timers.push(setTimeout(next, 700 + text.length * 45));
    }
  };
  play(0);
}

document.addEventListener("click", (event) => {
  const button = event.target.closest?.("[data-listen]");
  if (!button) return;
  const list = document.getElementById(button.dataset.listen);
  if (list) speakLines(button, Array.from(list.querySelectorAll("li")));
});

window.addEventListener("hashchange", stopSpeaking);

// ---- Seen / Heard -------------------------------------------------------------

for (const group of document.querySelectorAll(".segmented")) {
  const figure = group.closest("figure");
  group.addEventListener("click", (event) => {
    const button = event.target.closest("button[data-way]");
    if (!button) return;
    stopSpeaking();
    for (const option of group.querySelectorAll("button")) {
      option.setAttribute("aria-pressed", String(option === button));
    }
    for (const panel of figure.querySelectorAll("[data-way-panel]")) {
      panel.hidden = panel.dataset.wayPanel !== button.dataset.way;
    }
  });
}

// ---- Tap-to-explain terms -----------------------------------------------------

const terms = {
  "screen-reader": "Software that reads a page aloud and lets people move through it by headings, links and form fields. Built into every phone and computer: VoiceOver, NVDA, TalkBack.",
  sie: "Superlinked’s search and ranking engine. Landmark sends it the bug report and asks which repair fits best, and which past Bootstrap fixes look most like this bug.",
  mcp: "Model Context Protocol, the standard way AI coding assistants call outside tools. Landmark offers itself as one of those tools.",
  "accessibility-tree": "The version of the page a browser hands to a screen reader: every heading, link and button with its name, role and state. It’s built from the code, not from what’s painted on screen.",
  chromium: "The open-source browser behind Chrome. Landmark opens the page in it to see exactly what a screen reader would be told.",
  diff: "The exact lines a fix removes (red) and adds (green). Nothing outside those lines changes.",
};

let termCount = 0;
document.addEventListener("click", (event) => {
  const button = event.target.closest?.("button.term");
  if (!button) return;
  const open = button.getAttribute("aria-expanded") === "true";
  const existing = button.getAttribute("aria-controls") && document.getElementById(button.getAttribute("aria-controls"));
  if (open) {
    button.setAttribute("aria-expanded", "false");
    existing?.remove();
    return;
  }
  termCount += 1;
  // The note goes after the sentence, so the sentence stays whole.
  const host = button.closest("p, li, blockquote");
  const note = el(host?.tagName === "LI" ? "span" : "p", { class: "term-note", id: `term-note-${termCount}`, text: terms[button.dataset.term] || "" });
  button.setAttribute("aria-controls", note.id);
  button.setAttribute("aria-expanded", "true");
  if (host?.tagName === "LI") host.append(note);
  else (host || button).after(note);
});

for (const button of document.querySelectorAll("button.term")) button.setAttribute("aria-expanded", "false");

// ---- The worked-example route on How it works ----------------------------------

function term(name, label) {
  return el("button", { type: "button", class: "term", "data-term": name, "aria-expanded": "false", text: label });
}

function tree(lines) {
  return el("ol", { class: "mini-tree" }, ...lines.map(([text, mark]) => el("li", mark ? { "data-mark": mark } : {}, text)));
}

const stops = [
  {
    name: "Report",
    title: "Someone reports a bug, in plain words",
    body: () => [
      el("p", {}, "This is all Landmark is given. No code location, no fix."),
      el("blockquote", { class: "quote" }, "“The checkout form is visible, but navigating by level-one heading skips its title.”"),
    ],
  },
  {
    name: "Reproduce",
    title: "It reproduces the bug in a real browser",
    body: () => [
      el("p", {}, "Landmark opens the page in ", term("chromium", "Chromium"),
        " and reads its ", term("accessibility-tree", "accessibility tree"),
        ", the version of the page a screen reader hears. The title is there, but at the wrong level."),
      tree([["heading “Checkout form” [level=2]", "bad"], ["paragraph: Below is an example form…"], ["textbox “First name”"], ["textbox “Last name”"]]),
      el("p", { class: "stop-aside" }, "No level-one heading anywhere. Bug confirmed, so work continues."),
    ],
  },
  {
    name: "Choose",
    title: "SIE picks the right kind of fix",
    body: () => [
      el("p", {}, "Landmark knows four kinds of fixes. ", term("sie", "SIE"), " reads the report and picks the one that fits. Here it isn’t a close call."),
      el("ul", { class: "score-list" },
        ...[["Make the title a level-one heading", 0.9999, true], ["Mark the current page link", 0.0075], ["Mark a disabled tab", 0.0051], ["Name unlabeled buttons", 0.0006]]
          .map(([label, score, best]) => el("li", { style: `--score: ${Math.max(score * 100, 3)}`, title: `Score ${score}`, ...(best ? { "data-best": "true" } : {}) },
            el("span", {}, label), best ? el("strong", {}, "Best match") : el("span", { class: "visually-hidden" }, `score ${score}`)))),
      el("p", { class: "stop-aside" }, "It also finds past Bootstrap fixes for similar bugs, so a reviewer can see precedent."),
    ],
  },
  {
    name: "Agree",
    title: "Three signals have to agree",
    body: () => [
      el("p", {}, "Before it writes a single line, three separate signals must point to the same fix."),
      el("ul", { class: "agree-list" },
        el("li", {}, el("strong", {}, "SIE"), " says: make the title a level-one heading."),
        el("li", {}, el("strong", {}, "The browser"), " says: there is no level-one heading."),
        el("li", {}, el("strong", {}, "The source code"), " says: there’s an ", el("code", {}, "<h2>"), " we can safely change.")),
      el("p", { class: "stop-aside" }, "If any one disagrees, Landmark stops and asks a person. You can test this on the Try it live tab."),
    ],
  },
  {
    name: "Approve",
    title: "A person approves the exact change",
    body: () => [
      el("p", {}, "Landmark shows the ", term("diff", "diff"), ": one line out, one line in. The page still looks the same."),
      el("pre", { class: "mini-diff" },
        el("span", { class: "del" }, "-  <h2>Checkout form</h2>"), "\n",
        el("span", { class: "add" }, "+  <h1 class=\"h2\">Checkout form</h1>")),
      el("p", { class: "stop-aside" }, "The approval is locked to this exact change by a fingerprint (a digest). Edit one character and the approval no longer counts."),
    ],
  },
  {
    name: "Verify",
    title: "A fresh browser proves it worked",
    body: () => [
      el("p", {}, "Landmark applies the change to a copy and opens it in a brand-new browser. Every check has to pass."),
      el("ul", { class: "check-list" },
        ...["There is now a level-one heading", "The title looks exactly as before", "The form and other headings didn’t change", "Every button still has its name"]
          .map((text) => el("li", {}, text))),
      tree([["heading “Checkout form” [level=1]", "good"], ["paragraph: Below is an example form…"], ["textbox “First name”"]]),
    ],
  },
  {
    name: "Compare",
    title: "It matches what Bootstrap’s experts did",
    body: () => [
      el("p", {}, "Only after the fix is verified, Landmark compares it with the change Bootstrap’s maintainers actually merged. It never sees their answer beforehand."),
      el("p", { class: "match" }, el("strong", {}, "Identical."), " Same lines as ",
        el("a", { href: "https://github.com/twbs/bootstrap/pull/40619", target: "_blank", rel: "noopener noreferrer" }, "pull request #40619"), "."),
      el("p", { class: "stop-aside" }, "Then it writes the pull request, with all of this proof attached. Opening it on GitHub for you is coming soon."),
    ],
  },
];

const route = document.querySelector("#route");
const panel = document.querySelector("#stop-panel");
const back = document.querySelector("#stop-back");
const next = document.querySelector("#stop-next");
const count = document.querySelector("#stop-count");
let current = 0;

function showStop(index, { focus = false } = {}) {
  current = Math.max(0, Math.min(stops.length - 1, index));
  route.querySelectorAll("button").forEach((button, position) => {
    if (position === current) button.setAttribute("aria-current", "step");
    else button.removeAttribute("aria-current");
    button.dataset.passed = String(position < current);
    button.tabIndex = position === current ? 0 : -1;
  });
  route.style.setProperty("--progress", current / (stops.length - 1));
  const stop = stops[current];
  const heading = el("h2", { class: "stop-title", tabindex: "-1" }, stop.title);
  panel.replaceChildren(heading, ...stop.body());
  if (!reducedMotion.matches) {
    panel.classList.remove("is-entering");
    void panel.offsetWidth;
    panel.classList.add("is-entering");
  }
  count.textContent = `Stop ${current + 1} of ${stops.length}`;
  back.disabled = current === 0;
  next.disabled = current === stops.length - 1;
  if (focus) route.querySelectorAll("button")[current].focus();
}

if (route) {
  stops.forEach((stop, index) => {
    const button = el("button", { type: "button", "aria-label": `Stop ${index + 1}: ${stop.name}` },
      el("span", { class: "stop-dot", "aria-hidden": "true" }), el("span", { class: "stop-name", "aria-hidden": "true" }, stop.name));
    button.addEventListener("click", () => showStop(index));
    route.append(el("li", {}, button));
  });
  route.addEventListener("keydown", (event) => {
    const moves = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 };
    if (event.key in moves) showStop(current + moves[event.key], { focus: true });
    else if (event.key === "Home") showStop(0, { focus: true });
    else if (event.key === "End") showStop(stops.length - 1, { focus: true });
    else return;
    event.preventDefault();
  });
  // A button that becomes disabled would drop focus, so hand it to the stop's heading.
  const step = (by, button) => {
    showStop(current + by);
    if (button.disabled) panel.querySelector(".stop-title").focus();
  };
  back.addEventListener("click", () => step(-1, back));
  next.addEventListener("click", () => step(1, next));
  showStop(0);
}

// ---- Navbar: a highlight that slides to the current tab --------------------------

const nav = document.querySelector("#pitch-tabs");
if (nav) {
  const indicator = el("span", { class: "nav-indicator", "aria-hidden": "true" });
  nav.prepend(indicator);
  nav.classList.add("has-indicator");
  const place = () => {
    const current = nav.querySelector('a[aria-current="page"]');
    if (!current) return;
    indicator.style.width = `${current.offsetWidth}px`;
    indicator.style.transform = `translateX(${current.offsetLeft}px)`;
    if (nav.scrollWidth > nav.clientWidth) {
      nav.scrollTo({ left: current.offsetLeft - 24, behavior: reducedMotion.matches ? "auto" : "smooth" });
    }
  };
  new MutationObserver(place).observe(nav, { subtree: true, attributeFilter: ["aria-current"] });
  window.addEventListener("resize", place);
  document.fonts?.ready.then(place);
  requestAnimationFrame(() => {
    place();
    requestAnimationFrame(() => indicator.classList.add("is-ready"));
  });
}

// ---- Titles rise into place, word by word, each time a tab opens -----------------

let reveals = 0;
function revealTitle() {
  const title = document.querySelector(".tab-panel:not([hidden]) h1");
  if (!title) return;
  title.dataset.text ||= title.textContent.trim();
  reveals += 1;
  verticalCutReveal(title, title.dataset.text, { key: `title:${reveals}`, stagger: 0.07 });
}
// app.js shows the tab on the same events; run after it has.
window.addEventListener("hashchange", () => setTimeout(revealTitle, 0));
setTimeout(revealTitle, 0);

// ---- Agent map: the agent's steps as a graph, toured by a travelling dot -------

const agentSteps = {
  report: { title: "A bug report comes in", text: "Someone describes the problem in plain words. That’s all Landmark needs to start.", quote: "“Navigating by level-one heading skips the checkout title.”" },
  reproduce: { title: "It reproduces the bug", text: "Landmark opens the page in a real browser and reads it the way a screen reader does. No bug, no change.", heard: ["Checkout form, heading level 2"], tone: "bad" },
  sie: { title: "Superlinked SIE chooses the fix", text: "SIE ranks Landmark’s repair playbooks against the report and picks the one that fits." },
  precedents: { title: "It finds how this was fixed before", text: "SIE also searches Bootstrap’s history for similar fixes, so a reviewer can see precedent." },
  gate: { title: "Three signals must agree", text: "SIE, the browser and the source code each name a fix. They must all match before a single line is written." },
  refuse: { title: "Unsure? It asks a person", text: "If the signals disagree or the right fix is unclear, Landmark changes nothing and hands the case to a person." },
  approve: { title: "It writes the fix, and you approve it", text: "Landmark writes the exact code change, here one line. A person reviews it before anything is applied, and the approval is locked to that change." },
  verify: { title: "A fresh browser proves it", text: "The fixed page is opened in a brand-new browser. The bug is gone and nothing nearby changed.", heard: ["Checkout form, heading level 1"], tone: "good" },
  compare: { title: "It matches the experts", text: "Only after it’s proven is the fix compared with what Bootstrap’s maintainers merged. Here it’s identical." },
  pr: { title: "The pull request: coming soon", text: "Today Landmark writes the pull request, with every piece of proof attached, and you download it and open it yourself. Opening it on GitHub for you is coming soon." },
};
// Each leg of the tour: the dot travels from one step to the next.
const agentEdges = [
  ["report", "reproduce"], ["reproduce", "sie"], ["sie", "precedents"], ["sie", "gate"],
  ["gate", "refuse", "disagree"], ["gate", "approve", "agree"], ["approve", "verify"], ["verify", "compare"], ["compare", "pr"],
];

const canvas = document.querySelector("#agent-canvas");
if (canvas) {
  const svgNS = "http://www.w3.org/2000/svg";
  const edgesSvg = document.querySelector("#agent-edges");
  const detail = document.querySelector("#agent-detail");
  const toggle = document.querySelector("#tour-toggle");
  const nodeOf = (key) => canvas.querySelector(`[data-node="${key}"]`);
  const stacked = window.matchMedia("(max-width: 760px)");
  let paths = [];
  let dot = null;
  let step = 0;
  let timer = null;
  let frame = null;
  let paused = reducedMotion.matches;
  let held = false;

  function showDetail(key) {
    const info = agentSteps[key];
    canvas.querySelectorAll(".agent-node").forEach((node) => {
      if (node.dataset.node === key) node.querySelector("button").setAttribute("aria-current", "step");
      else node.querySelector("button").removeAttribute("aria-current");
    });
    const parts = [el("h3", { class: "agent-detail-title" }, info.title), el("p", {}, info.text)];
    if (info.quote) parts.push(el("blockquote", { class: "agent-quote" }, info.quote));
    if (info.heard) {
      const id = `heard-${key}`;
      parts.push(el("div", { class: "agent-heard", "data-tone": info.tone },
        el("ol", { class: "transcript mini", id }, ...info.heard.map((line) => el("li", {}, line))),
        el("button", { type: "button", class: "listen-button listen-small", "data-listen": id, "aria-pressed": "false" }, "Listen")));
    }
    detail.replaceChildren(...parts);
  }

  function center(node) {
    const box = node.querySelector("button").getBoundingClientRect();
    const frameBox = canvas.getBoundingClientRect();
    return [box.left - frameBox.left + box.width / 2, box.top - frameBox.top + box.height / 2];
  }

  function draw() {
    edgesSvg.replaceChildren();
    paths = [];
    if (stacked.matches) return;
    const { width, height } = canvas.getBoundingClientRect();
    edgesSvg.setAttribute("viewBox", `0 0 ${width} ${height}`);
    for (const [from, to, label] of agentEdges) {
      const [ax, ay] = center(nodeOf(from));
      const [bx, by] = center(nodeOf(to));
      const midY = (ay + by) / 2;
      const path = document.createElementNS(svgNS, "path");
      path.setAttribute("d", `M${ax} ${ay} C ${ax} ${midY}, ${bx} ${midY}, ${bx} ${by}`);
      path.setAttribute("class", `edge${to === "refuse" ? " edge-refuse" : ""}${to === "precedents" ? " edge-side" : ""}`);
      edgesSvg.append(path);
      paths.push(path);
      if (label) {
        const point = path.getPointAtLength(path.getTotalLength() * (to === "refuse" ? 0.72 : 0.5));
        const text = document.createElementNS(svgNS, "text");
        text.setAttribute("x", point.x);
        text.setAttribute("y", point.y - 8);
        text.setAttribute("class", `edge-label${to === "refuse" ? " edge-label-refuse" : ""}`);
        text.textContent = label;
        edgesSvg.append(text);
      }
    }
    dot = document.createElementNS(svgNS, "circle");
    dot.setAttribute("r", "7");
    dot.setAttribute("class", "edge-dot");
    edgesSvg.append(dot);
    const [sx, sy] = center(nodeOf("report"));
    dot.setAttribute("cx", sx);
    dot.setAttribute("cy", sy);
  }

  function light(key) {
    nodeOf(key)?.classList.add("is-lit");
  }

  function travel(index) {
    const [from, to] = agentEdges[index];
    const path = paths[index];
    if (!path) return;
    const length = path.getTotalLength();
    path.classList.add("is-active");
    path.style.strokeDasharray = `${length}`;
    path.style.strokeDashoffset = `${length}`;
    const start = performance.now();
    const duration = 1100;
    const tick = (now) => {
      const t = Math.min(1, (now - start) / duration);
      const eased = t < 0.5 ? 2 * t * t : 1 - (-2 * t + 2) ** 2 / 2;
      const point = path.getPointAtLength(length * eased);
      dot.setAttribute("cx", point.x);
      dot.setAttribute("cy", point.y);
      path.style.strokeDashoffset = `${length * (1 - eased)}`;
      if (t < 1) frame = requestAnimationFrame(tick);
      else {
        path.style.strokeDasharray = "";
        path.style.strokeDashoffset = "";
        path.classList.replace("is-active", "is-done");
        light(to);
        showDetail(to);
      }
    };
    light(from);
    frame = requestAnimationFrame(tick);
  }

  function resetTour() {
    canvas.querySelectorAll(".agent-node").forEach((node) => node.classList.remove("is-lit"));
    paths.forEach((path) => path.classList.remove("is-active", "is-done"));
    step = 0;
  }

  function schedule() {
    clearTimeout(timer);
    if (paused || held || stacked.matches || !paths.length || canvas.closest("[hidden]")) return;
    timer = setTimeout(() => {
      if (step >= agentEdges.length) {
        resetTour();
        light("report");
        showDetail("report");
        draw();
        timer = setTimeout(schedule, 1200);
        return;
      }
      travel(step);
      step += 1;
      schedule();
    }, step === 0 ? 900 : 2600);
  }

  function setPaused(value) {
    paused = value;
    toggle.textContent = paused ? "Play the tour" : "Pause";
    toggle.setAttribute("aria-pressed", String(paused));
    if (paused) {
      clearTimeout(timer);
      cancelAnimationFrame(frame);
    } else schedule();
  }

  canvas.addEventListener("click", (event) => {
    const node = event.target.closest(".agent-node");
    if (!node) return;
    setPaused(true);
    light(node.dataset.node);
    showDetail(node.dataset.node);
  });
  // Hold the tour while someone is reading or using the map.
  const figure = canvas.closest("figure");
  figure.addEventListener("pointerenter", () => { held = true; clearTimeout(timer); });
  figure.addEventListener("pointerleave", () => { held = false; schedule(); });
  figure.addEventListener("focusin", () => { held = true; clearTimeout(timer); });
  figure.addEventListener("focusout", (event) => {
    if (!figure.contains(event.relatedTarget)) { held = false; schedule(); }
  });
  toggle.addEventListener("click", () => setPaused(!paused));

  const redraw = () => {
    draw();
    canvas.querySelectorAll(".agent-node.is-lit").length || light("report");
    for (let index = 0; index < step && index < paths.length; index += 1) paths[index].classList.add("is-done");
  };
  window.addEventListener("resize", redraw);
  stacked.addEventListener?.("change", redraw);
  window.addEventListener("hashchange", () => setTimeout(() => { redraw(); schedule(); }, 50));
  document.fonts?.ready.then(redraw);

  showDetail("report");
  setTimeout(() => {
    redraw();
    if (reducedMotion.matches) {
      setPaused(true);
      canvas.querySelectorAll(".agent-node").forEach((node) => node.classList.add("is-lit"));
      paths.forEach((path) => path.classList.add("is-done"));
    } else setPaused(false);
  }, 60);
}
