// The moving parts of the page: theme switch, card spotlight, globe, terminal and magnifier.
// Each one is decoration on top of content that is already there, so the page reads the same
// without it, and each one stays still for people who ask for reduced motion.
import createGlobe from "./vendor/cobe.js";

const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
const isDark = () => document.documentElement.dataset.theme === "dark";
const themeListeners = [];

// Theme: a circle of the new theme grows out of the button.
function themeToggle() {
  const button = document.getElementById("theme-toggle");
  if (!button) return;
  const meta = document.querySelector('meta[name="theme-color"]');
  const show = () => {
    button.setAttribute("aria-pressed", String(isDark()));
    if (meta) meta.content = isDark() ? "#062a2f" : "#fbf5ee";
  };
  const apply = (dark) => {
    document.documentElement.dataset.theme = dark ? "dark" : "light";
    try { localStorage.setItem("landmark-theme", dark ? "dark" : "light"); } catch { /* not saved, still applied */ }
    show();
    themeListeners.forEach((listener) => listener());
  };
  show();
  button.addEventListener("click", () => {
    const dark = !isDark();
    if (reduceMotion.matches || typeof document.startViewTransition !== "function") return apply(dark);
    const box = button.getBoundingClientRect();
    const x = box.left + box.width / 2;
    const y = box.top + box.height / 2;
    const radius = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y));
    document.documentElement.dataset.themeTransition = "on";
    const transition = document.startViewTransition(() => apply(dark));
    transition.ready.then(() => {
      document.documentElement.animate(
        { clipPath: [`circle(0px at ${x}px ${y}px)`, `circle(${radius}px at ${x}px ${y}px)`] },
        { duration: 520, easing: "cubic-bezier(.3,.7,.2,1)", pseudoElement: "::view-transition-new(root)" });
    }).catch(() => {});
    transition.finished.finally(() => delete document.documentElement.dataset.themeTransition);
  });
}

// Cards light up where the pointer is. Pointer only: it adds nothing a keyboard user misses.
const CARDS = [".fix-grid > li", ".metric-grid > li", ".feature-grid > li", ".proven-steps > li", ".stat-grid > li",
  ".impact-stats > li", ".bench", ".session-proof", ".two-ways", ".stop-panel", ".tested-list > li", ".faq details",
  ".rules-list > li", ".compare-rows > li", ".terminal", ".globe-figure", "#case-list a", "#case-list button"].join(", ");

function spotlight() {
  document.addEventListener("pointermove", (event) => {
    if (event.pointerType !== "mouse") return;
    const card = event.target.closest?.(CARDS);
    if (!card) return;
    const box = card.getBoundingClientRect();
    card.classList.add("magic");
    card.style.setProperty("--mx", `${event.clientX - box.left}px`);
    card.style.setProperty("--my", `${event.clientY - box.top}px`);
  }, { passive: true });
}

// The globe marks where this page's numbers come from. It turns slowly, stops for reduced motion,
// and has a pause button, because moving content needs one (WCAG 2.2.2).
const PLACES = [
  { location: [40.71, -74.0], size: 0.07 },   // New York: US lawsuits
  { location: [50.85, 4.35], size: 0.07 },    // Brussels: European Accessibility Act
  { location: [46.2, 6.14], size: 0.06 },     // Geneva: WHO
  { location: [19.08, 72.88], size: 0.08 },   // Mumbai: where Landmark was built
];

function globe() {
  const figure = document.querySelector("[data-globe]");
  const canvas = figure?.querySelector("canvas");
  const pause = figure?.querySelector(".globe-pause");
  if (!canvas || !pause) return;
  let instance = null;
  let phi = 0.6;
  let offset = 0;
  let dragFrom = null;
  let paused = reduceMotion.matches;
  const label = () => {
    pause.querySelector("span").textContent = paused ? "Turn the globe" : "Stop the globe";
  };
  const start = () => {
    instance?.destroy();
    instance = null;
    const width = canvas.offsetWidth;
    if (!width) return;
    const dark = isDark();
    try {
      instance = createGlobe(canvas, {
        devicePixelRatio: 2, width: width * 2, height: width * 2, phi, theta: 0.28,
        dark: dark ? 1 : 0, diffuse: dark ? 2.2 : 1.1, mapSamples: 16000, mapBrightness: dark ? 7 : 1.15,
        baseColor: dark ? [0.32, 0.62, 0.62] : [1, 0.9, 0.88],
        markerColor: dark ? [1, 0.7, 0.75] : [0, 0.29, 0.33],
        glowColor: dark ? [0.1, 0.36, 0.38] : [1, 0.95, 0.93],
        markers: PLACES,
        onRender(state) {
          if (!paused && dragFrom === null) phi += 0.0035;
          state.phi = phi + offset;
          state.width = canvas.offsetWidth * 2;
          state.height = canvas.offsetWidth * 2;
        },
      });
      figure.classList.add("globe-on");
    } catch {
      figure.classList.add("globe-off");  // no WebGL: the caption still says everything
    }
  };
  pause.addEventListener("click", () => { paused = !paused; label(); });
  reduceMotion.addEventListener("change", () => { paused = reduceMotion.matches || paused; label(); });
  canvas.addEventListener("pointerdown", (event) => { dragFrom = event.clientX - offset * 300; canvas.setPointerCapture(event.pointerId); });
  canvas.addEventListener("pointermove", (event) => { if (dragFrom !== null) offset = (event.clientX - dragFrom) / 300; });
  const release = () => { dragFrom = null; };
  canvas.addEventListener("pointerup", release);
  canvas.addEventListener("pointercancel", release);
  new ResizeObserver(() => { if (!instance && canvas.offsetWidth) start(); }).observe(canvas);
  themeListeners.push(() => { if (canvas.offsetWidth) start(); });
  label();
}

// The terminal types out real output. Every line is in the page from the start, so a screen
// reader reads it all at once; only the picture of typing is animated.
function terminal() {
  for (const box of document.querySelectorAll("[data-terminal]")) {
    const lines = [...box.querySelectorAll(".t-line")];
    const replay = box.querySelector(".terminal-replay");
    let timer = null;
    const showAll = () => lines.forEach((line) => { line.dataset.shown = "true"; line.style.removeProperty("--typed"); });
    const play = () => {
      clearTimeout(timer);
      if (reduceMotion.matches) return showAll();
      lines.forEach((line) => { delete line.dataset.shown; });
      let index = 0;
      const next = () => {
        const line = lines[index++];
        if (!line) return;
        line.dataset.shown = "true";
        if (line.classList.contains("t-command")) {
          const length = line.textContent.length;
          let typed = 0;
          const type = () => {
            line.style.setProperty("--typed", `${++typed}ch`);
            if (typed < length) timer = setTimeout(type, 28);
            else { line.style.removeProperty("--typed"); timer = setTimeout(next, 350); }
          };
          type();
        } else {
          timer = setTimeout(next, 140);
        }
      };
      next();
    };
    replay?.addEventListener("click", play);
    showAll();
    new IntersectionObserver((entries, observer) => {
      if (entries.some((entry) => entry.isIntersecting)) { observer.disconnect(); play(); }
    }, { threshold: 0.4 }).observe(box);
  }
}

// A magnifier over the picture of the page, the way many people with low vision read a screen.
// Mouse: follow the pointer. Keyboard: focus it, move with the arrow keys, Escape hides it.
function lens() {
  for (const frame of document.querySelectorAll("[data-lens]")) {
    const target = frame.firstElementChild;
    if (!target) continue;
    const glass = document.createElement("div");
    glass.className = "lens-glass";
    glass.setAttribute("aria-hidden", "true");
    const copy = target.cloneNode(true);
    copy.removeAttribute("role");
    copy.removeAttribute("aria-label");
    glass.append(copy);
    frame.append(glass);
    const move = (x, y) => {
      const box = frame.getBoundingClientRect();
      const left = Math.min(Math.max(x, 0), box.width);
      const top = Math.min(Math.max(y, 0), box.height);
      frame.style.setProperty("--lx", `${left}px`);
      frame.style.setProperty("--ly", `${top}px`);
      frame.dataset.lens = "on";
    };
    const hide = () => { frame.dataset.lens = ""; };
    frame.addEventListener("pointermove", (event) => {
      const box = frame.getBoundingClientRect();
      move(event.clientX - box.left, event.clientY - box.top);
    });
    frame.addEventListener("pointerleave", () => { if (document.activeElement !== frame) hide(); });
    frame.addEventListener("focus", () => { const box = frame.getBoundingClientRect(); move(box.width / 2, box.height / 2); });
    frame.addEventListener("blur", hide);
    frame.addEventListener("keydown", (event) => {
      const step = event.shiftKey ? 48 : 16;
      const x = parseFloat(frame.style.getPropertyValue("--lx")) || 0;
      const y = parseFloat(frame.style.getPropertyValue("--ly")) || 0;
      const moves = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] };
      if (event.key === "Escape") { hide(); return; }
      if (!moves[event.key]) return;
      event.preventDefault();
      move(x + moves[event.key][0], y + moves[event.key][1]);
    });
  }
}

// The hero's two pictures: swipe the track, or press a button. Only the picture in view can be reached by keyboard.
function heroStage() {
  for (const stage of document.querySelectorAll(".hero-stage")) {
    const track = stage.querySelector(".stage-track");
    const slides = [...stage.querySelectorAll(".stage-slide")];
    const buttons = [...stage.querySelectorAll("[data-slide]")];
    let shown = 0;
    const mark = (index) => {
      if (index === shown && !slides[index].inert) return;
      shown = index;
      slides.forEach((slide, at) => { slide.inert = at !== index; });
      buttons.forEach((button, at) => button.setAttribute("aria-pressed", String(at === index)));
      // The agent map draws its arrows from where its boxes sit, so it redraws once it's in view.
      window.dispatchEvent(new Event("resize"));
    };
    const go = (index) => {
      track.scrollTo({ left: index * track.clientWidth, behavior: reduceMotion.matches ? "auto" : "smooth" });
      mark(index);
    };
    buttons.forEach((button, index) => {
      button.addEventListener("click", () => go(index));
      button.addEventListener("keydown", (event) => {
        if (event.key !== "ArrowRight" && event.key !== "ArrowLeft") return;
        event.preventDefault();
        const next = (index + (event.key === "ArrowRight" ? 1 : buttons.length - 1)) % buttons.length;
        buttons[next].focus();
        go(next);
      });
    });
    let settle;
    track.addEventListener("scroll", () => {
      clearTimeout(settle);
      settle = setTimeout(() => mark(Math.round(track.scrollLeft / Math.max(track.clientWidth, 1))), 120);
    }, { passive: true });
    // A finger swipes the picture and a mouse drags it. The track doesn't scroll by itself,
    // so it isn't a scroll area that keyboard users would have to reach; the buttons move it.
    let start = null;
    track.addEventListener("pointerdown", (event) => {
      if (!event.target.closest("button")) start = event.clientX;
    });
    window.addEventListener("pointercancel", () => { start = null; });
    window.addEventListener("pointerup", (event) => {
      if (start === null) return;
      const moved = event.clientX - start;
      start = null;
      if (Math.abs(moved) > 50) go(Math.min(slides.length - 1, Math.max(0, shown + (moved < 0 ? 1 : -1))));
    });
  }
}

themeToggle();
heroStage();
spotlight();
globe();
terminal();
lens();
