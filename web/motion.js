// Text effects adapted from Fancy Components (fancycomponents.dev) for plain DOM:
// Text Rotate, Vertical Cut Reveal, Scramble In and Basic Number Ticker.
// Each effect keeps the final text available to assistive technology and is skipped
// entirely when the person has asked the system for reduced motion.

const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
const played = new Set();

export function prefersReducedMotion() {
  return reducedMotion.matches;
}

// Runs an effect once per key, so re-rendering the same evidence does not replay it.
export function once(key) {
  if (played.has(key)) return false;
  played.add(key);
  return true;
}

function accessibleText(node, text) {
  node.replaceChildren();
  const label = document.createElement("span");
  label.className = "visually-hidden";
  label.textContent = text;
  const visual = document.createElement("span");
  visual.setAttribute("aria-hidden", "true");
  visual.className = "fx-visual";
  node.append(label, visual);
  return visual;
}

// Vertical Cut Reveal: each word slides up from behind a clipped line, staggered.
export function verticalCutReveal(node, text, { key, stagger = 0.06 } = {}) {
  if (prefersReducedMotion() || (key && !once(key))) {
    node.textContent = text;
    return node;
  }
  const visual = accessibleText(node, text);
  text.split(/(\s+)/).forEach((piece, index) => {
    if (/^\s+$/.test(piece)) {
      visual.append(piece);
      return;
    }
    const clip = document.createElement("span");
    clip.className = "fx-cut";
    const word = document.createElement("span");
    word.className = "fx-cut-word";
    word.style.animationDelay = `${(index / 2) * stagger}s`;
    word.textContent = piece;
    clip.append(word);
    visual.append(clip);
  });
  return node;
}

// Scramble In: characters resolve left to right behind a short run of random glyphs.
const glyphs = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789!@#$%&*";

export function scrambleIn(node, text, { key, speed = 28, scrambled = 8 } = {}) {
  if (prefersReducedMotion() || (key && !once(key))) {
    node.textContent = text;
    return node;
  }
  const visual = accessibleText(node, text);
  let revealed = 0;
  const tick = () => {
    if (!visual.isConnected) return;
    const tail = Math.min(scrambled, text.length - revealed);
    let noise = "";
    for (let index = 0; index < tail; index += 1) noise += glyphs[Math.floor(Math.random() * glyphs.length)];
    visual.textContent = text.slice(0, revealed) + noise;
    if (revealed < text.length) {
      revealed += 1;
      setTimeout(tick, speed);
    } else {
      visual.textContent = text;
    }
  };
  tick();
  return node;
}

// Basic Number Ticker: counts up to the final value with an ease-out curve.
export function numberTicker(node, value, { key, duration = 900 } = {}) {
  if (prefersReducedMotion() || (key && !once(key)) || !Number.isFinite(value)) {
    node.textContent = String(value);
    return node;
  }
  const visual = accessibleText(node, String(value));
  const started = performance.now();
  const frame = (now) => {
    if (!visual.isConnected) return;
    const progress = Math.min(1, (now - started) / duration);
    visual.textContent = String(Math.round(value * (1 - (1 - progress) ** 3)));
    if (progress < 1) requestAnimationFrame(frame);
  };
  visual.textContent = "0";
  requestAnimationFrame(frame);
  return node;
}

// Text Rotate: cycles through phrases; each one springs up while the last exits upward.
export function textRotate(node, texts, { interval = 2600 } = {}) {
  node.replaceChildren();
  const label = document.createElement("span");
  label.className = "visually-hidden";
  label.textContent = texts.join(", ");
  const stage = document.createElement("span");
  stage.className = "fx-rotate";
  stage.setAttribute("aria-hidden", "true");
  node.append(label, stage);
  const show = (text, entering) => {
    const word = document.createElement("span");
    word.className = entering ? "fx-rotate-word fx-rotate-enter" : "fx-rotate-word";
    word.textContent = text;
    stage.replaceChildren(word);
  };
  show(texts[0], false);
  if (prefersReducedMotion() || texts.length < 2) return node;
  let index = 0;
  const timer = setInterval(() => {
    if (!stage.isConnected) {
      clearInterval(timer);
      return;
    }
    const current = stage.firstElementChild;
    current?.classList.add("fx-rotate-exit");
    setTimeout(() => {
      index = (index + 1) % texts.length;
      show(texts[index], true);
    }, 260);
  }, interval);
  return node;
}
