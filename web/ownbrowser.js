// Checking a page from the person's own browser.
//
// Some sites turn robots away, and Landmark never tries to get round that. A person isn't a robot:
// they open the page themselves, pass any check as they normally would, and then the "Check with
// Landmark" bookmark reads the page they are looking at and hands it to Landmark on this computer.
// Nothing is clicked, submitted or logged into for them.
import { element } from "./ui.js";

// Runs inside the page the person is looking at. Kept free of comments and line breaks that matter,
// because it becomes a javascript: bookmark. __APP__ is replaced with this Landmark's address.
const CAPTURE = String.raw`(async () => {
  const APP = "__APP__";
  if (window.__landmarkReading) return;
  window.__landmarkReading = true;
  const target = window.open(APP + "/?capture=1#demo", "landmark-capture");
  const say = (text) => {
    let box = document.getElementById("landmark-capture-note");
    if (!box) {
      box = document.createElement("div");
      box.id = "landmark-capture-note";
      box.setAttribute("role", "status");
      box.style.cssText = "position:fixed;z-index:2147483647;right:16px;bottom:16px;max-width:340px;padding:12px 16px;border-radius:10px;background:#14313a;color:#fff;font:15px/1.4 system-ui,sans-serif;box-shadow:0 4px 18px rgba(0,0,0,.3)";
      document.body.appendChild(box);
    }
    box.textContent = text;
  };
  say("Landmark is reading this page…");
  try {
    const rules = (sheet) => { try { return [...sheet.cssRules].map((rule) => rule.cssText).join("\n"); } catch { return null; } };
    const styles = {};
    for (const sheet of [...document.styleSheets].slice(0, 60)) {
      if (!sheet.href) continue;
      const text = rules(sheet);
      if (text !== null) { styles[sheet.href] = text; continue; }
      try { const response = await fetch(sheet.href, { credentials: "omit" }); if (response.ok) styles[sheet.href] = await response.text(); } catch {}
    }
    const extra = [...(document.adoptedStyleSheets || [])].map(rules).filter(Boolean).join("\n");
    const order = new Map();
    let count = 0;
    for (const image of document.querySelectorAll("img")) order.set(image, count++);
    const chosen = [...document.querySelectorAll("img[alt]")]
      .filter((image) => image.alt.trim().length >= 3 && (image.checkVisibility ? image.checkVisibility() : image.offsetParent !== null) && !image.closest("[aria-hidden=\"true\"]"))
      .map((image) => ({ image, box: image.getBoundingClientRect() }))
      .filter(({ box }) => box.width >= 48 && box.height >= 48)
      .sort((a, b) => b.box.width * b.box.height - a.box.width * a.box.height)
      .slice(0, 8);
    const images = [];
    for (const { image } of chosen) {
      try {
        const response = await fetch(image.currentSrc || image.src, { credentials: "omit" });
        const blob = await response.blob();
        const format = { "image/jpeg": "jpeg", "image/png": "png", "image/webp": "webp" }[blob.type];
        if (!response.ok || !format || blob.size > 1500000) continue;
        const data = await new Promise((done) => { const reader = new FileReader(); reader.onload = () => done(String(reader.result).split(",")[1]); reader.readAsDataURL(blob); });
        images.push({ tagIndex: order.get(image), alt: image.alt.trim().slice(0, 200), format, jpeg: data,
                      snippet: image.outerHTML.slice(0, image.outerHTML.indexOf(">") + 1).slice(0, 160) });
      } catch {}
    }
    const note = document.getElementById("landmark-capture-note");
    if (note) note.remove();
    let html = "<!doctype html>\n" + document.documentElement.outerHTML;
    if (note) document.body.appendChild(note);
    if (extra) html = html.replace("</head>", "<style>" + extra.replace(/<\/style/gi, "<\\/style") + "</style></head>");
    const page = { type: "landmark-capture", url: location.href, title: document.title, html, styles,
                   observed: { truth: { images }, scripts: [...document.scripts].map((script) => script.src).filter(Boolean).slice(0, 300) } };
    let received = false;
    const heard = (event) => { if (event.source === target && event.data && event.data.type === "landmark-received") received = true; };
    window.addEventListener("message", heard);
    for (let tries = 0; tries < 40 && !received && target && !target.closed; tries += 1) {
      try { target.postMessage(page, APP); } catch {}
      await new Promise((done) => setTimeout(done, 500));
    }
    window.removeEventListener("message", heard);
    if (received) { say("Sent to Landmark. Switch to its window to check the page."); return; }
    const stamp = "<!-- Static copy of " + location.href.replace(/[\s,<>"]|--/g, "") + ", saved " + new Date().toISOString().slice(0, 10) + " from my own browser. -->\n";
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([stamp + html], { type: "text/html" }));
    link.download = (location.hostname || "page").replace(/[^\w.-]/g, "-") + ".html";
    document.body.appendChild(link);
    link.click();
    link.remove();
    say(target ? "This site keeps other windows from talking to it, so the page was saved as a file. In Landmark, choose it under Check a page." : "Allow pop-ups for this site and click the bookmark again, or use the file that was just saved.");
  } catch (error) {
    say("Landmark couldn’t read this page: " + error.message);
  } finally {
    window.__landmarkReading = false;
    setTimeout(() => document.getElementById("landmark-capture-note")?.remove(), 9000);
  }
})();`;

export function bookmarklet(app = location.origin) {
  const code = CAPTURE.replace("__APP__", app).replace(/\n\s*/g, " ");
  return `javascript:${encodeURIComponent(code)}`;
}

// Which browser this is, so the steps name the right keys and menus. Only used for wording.
function browserName() {
  const agent = navigator.userAgent;
  if (/Firefox\//.test(agent)) return "Firefox";
  if (/Edg\//.test(agent)) return "Edge";
  if (/Chrome\//.test(agent)) return "Chrome";
  if (/Safari\//.test(agent)) return "Safari";
  return "";
}

const MAC = /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent);
const keys = (mac, other) => (MAC ? mac : other);

function barHelp(browser) {
  const bar = browser === "Safari" ? "Favourites bar" : browser === "Edge" ? "favourites bar" : "bookmarks bar";
  return { bar, show: `${keys("⌘ Shift B", "Ctrl+Shift+B")} shows the ${bar} if you can’t see it.` };
}

// A small drawing of the top of a browser, with the button going up into the bar.
function picture(bar, host) {
  const figure = element("div", "own-browser-picture");
  figure.setAttribute("aria-hidden", "true");
  const window_ = element("div", "own-browser-window");
  const address = element("div", "own-browser-address", host || "the page you want to check");
  const marks = element("div", "own-browser-bar");
  marks.append(element("span", "own-browser-mark", "★ News"), element("span", "own-browser-mark own-browser-mark-new", "Check with Landmark"));
  window_.append(address, marks);
  figure.append(window_, element("span", "own-browser-arrow", `Drag it here, into your ${bar}`));
  return figure;
}

// The steps, shown when a site turns Landmark away, and on request under the website form.
export function ownBrowserGuide({ url = "", lead = true } = {}) {
  const browser = browserName();
  const { bar, show } = barHelp(browser);
  const guide = element("section", "own-browser");
  guide.setAttribute("aria-labelledby", "own-browser-title");
  const title = element("h3", "own-browser-title", "Check it from your own browser");
  title.id = "own-browser-title";
  guide.append(title);
  if (lead) {
    guide.append(element("p", "own-browser-lead",
      "Some sites turn robots away, and Landmark won’t get round that. But you aren’t a robot. Add one button to your browser, open the page yourself, and Landmark reads the page you see."));
  }
  const steps = element("ol", "own-browser-steps");

  // 1. Add the button, once.
  const first = element("li");
  const mark = element("a", "bookmarklet", "Check with Landmark");
  mark.href = bookmarklet();
  mark.draggable = true;
  mark.setAttribute("aria-describedby", "bookmarklet-hint");
  const hint = element("p", "field-hint bookmarklet-hint", show);
  hint.id = "bookmarklet-hint";
  hint.setAttribute("aria-live", "polite");
  mark.addEventListener("click", (event) => {
    event.preventDefault();
    hint.textContent = `That’s the one. Now hold it down and drag it up into your ${bar}. ${show}`;
  });
  const row = element("div", "bookmarklet-row");
  row.append(mark, picture(bar, /^https?:\/\//.test(url) ? new URL(url).hostname : ""));
  const other = element("details", "own-browser-copy");
  const summary = element("summary", "", "Can’t drag it? Add it by hand");
  const copy = element("button", "button button-outline button-small", "Copy the button’s address");
  copy.type = "button";
  const manual = element("ol", "own-browser-manual");
  for (const text of [
    `Press ${keys("⌘ D", "Ctrl+D")} to bookmark this page.`,
    browser === "Safari" ? "In Bookmarks › Edit Bookmarks, find it and choose Edit Address." :
      browser === "Firefox" ? "Right-click the new bookmark and choose Edit Bookmark." :
      `Right-click the new bookmark in your ${bar} and choose Edit.`,
    "Name it Check with Landmark, and replace its address (URL) with the one you copied.",
  ]) manual.append(element("li", "", text));
  copy.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(mark.href);
      copy.textContent = "Copied";
      setTimeout(() => { copy.textContent = "Copy the button’s address"; }, 3000);
    } catch {
      copy.textContent = "Copying isn’t allowed here: drag the button instead";
    }
  });
  other.append(summary, copy, manual);
  first.append(element("strong", "", "Add the button, once. "), `Drag Check with Landmark into your ${bar}.`, row, hint, other);

  // 2. Open the page.
  const second = element("li");
  second.append(element("strong", "", "Open the page yourself "), "in a new tab. Sign in, accept cookies or pass a robot check if it asks.");
  const links = element("div", "own-browser-links");
  if (/^https?:\/\//.test(url)) {
    const open = element("a", "own-browser-open", `Open ${new URL(url).hostname}`);
    open.href = url;
    open.target = "_blank";
    open.rel = "noopener noreferrer";
    open.append(element("span", "visually-hidden", " (opens in a new tab)"));
    links.append(open);
  }
  const practice = element("a", "own-browser-open", "Try it first on our test shop");
  practice.href = "/samples/sports-shop.html";
  practice.target = "_blank";
  practice.rel = "noopener";
  practice.append(element("span", "visually-hidden", " (opens in a new tab)"));
  links.append(practice);
  second.append(links);

  // 3. Click it.
  const third = element("li");
  third.append(element("strong", "", "Click Check with Landmark "),
    `in your ${bar}. Landmark opens in a new tab with the page and asks before it checks anything. If nothing opens, allow pop-ups for that site and click it again.`);
  steps.append(first, second, third);

  const note = element("p", "muted own-browser-note",
    "What it sends: the page you see, its styles and up to eight pictures, from your tab to Landmark on this computer, and nowhere else. "
    + "Landmark never clicks, signs in or submits anything. Stylesheets the page won’t hand over are read once from their public address, without your cookies. "
    + "If a site keeps windows apart, the bookmark saves the page as a file instead: choose it under Check a page. Works in Chrome, Edge, Firefox and Safari on a computer. "
    + "In Chrome you can use Landmark Lens instead: open chrome://extensions, turn on Developer mode, choose Load unpacked and pick Landmark’s extension folder.");
  guide.append(steps, note);
  return guide;
}

// In the window the bookmark opens: the page arrives by postMessage from the tab that opened it.
// Only that tab is listened to, and the page must say it came from the address it was sent from.
export function listenForCapture(onPage) {
  window.addEventListener("message", (event) => {
    if (!window.opener || event.source !== window.opener) return;
    const page = event.data;
    if (!page || page.type !== "landmark-capture") return;
    try { event.source.postMessage({ type: "landmark-received" }, event.origin); } catch { /* the tab went away */ }
    let origin = "";
    try { origin = new URL(page.url).origin; } catch { /* checked below */ }
    if (origin !== event.origin || typeof page.html !== "string" || page.html.length > 6_000_000) return;
    onPage({
      url: page.url,
      title: typeof page.title === "string" ? page.title.slice(0, 120) : "",
      html: page.html,
      styles: page.styles && typeof page.styles === "object" ? page.styles : {},
      observed: page.observed && typeof page.observed === "object" ? page.observed : {},
    });
  });
}
