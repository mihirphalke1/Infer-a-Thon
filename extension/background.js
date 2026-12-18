// Fetches what the page itself can't hand over (stylesheets and pictures from other sites),
// then sends the capture to the Landmark app on this computer.
const toBase64 = async (blob) => {
  const bytes = new Uint8Array(await blob.arrayBuffer());
  let text = "";
  for (let start = 0; start < bytes.length; start += 0x8000) text += String.fromCharCode(...bytes.subarray(start, start + 0x8000));
  return btoa(text);
};

async function picture(item) {
  try {
    const response = await fetch(item.src, { headers: { Accept: "image/webp,image/png,image/jpeg" }, credentials: "omit" });
    const type = (response.headers.get("content-type") || "").split(";")[0];
    const format = { "image/jpeg": "jpeg", "image/png": "png", "image/webp": "webp" }[type];
    const blob = await response.blob();
    if (!response.ok || !format || blob.size > 2_000_000) return null;
    return { tagIndex: item.tagIndex, alt: item.alt, snippet: item.snippet, format, jpeg: await toBase64(blob) };
  } catch { return null; }
}

// Lens sends the page to the Landmark app on this computer, which checks it and opens the report.
export const LOCAL = "http://127.0.0.1:4173";

async function check(tabId) {
  const { api = LOCAL } = await chrome.storage.local.get(["api"]);
  const [{ result: page }] = await chrome.scripting.executeScript({ target: { tabId }, files: ["capture.js"] });
  for (const address of page.blocked.slice(0, 40)) {
    try { const response = await fetch(address, { credentials: "omit" }); if (response.ok) page.styles[address] = await response.text(); } catch { /* skip it */ }
  }
  const images = (await Promise.all(page.pictures.map(picture))).filter(Boolean);
  const capture = { url: page.url, title: page.title, html: page.html, styles: page.styles,
                    observed: { truth: { images }, scripts: page.scripts } };
  let response;
  try {
    response = await fetch(`${api}/api/captures`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(capture) });
  } catch {
    throw new Error(`Landmark isn’t running at ${api}. Start it with make dev, then try again.`);
  }
  const body = await response.json();
  if (!response.ok) throw new Error(body.error || `Landmark answered ${response.status}.`);
  await chrome.tabs.create({ url: `${api}/?run=${encodeURIComponent(body.run.id)}#demo` });
  return { pictures: images.length, problems: (body.run.findings || []).length };
}

chrome.runtime.onMessage.addListener((message, _sender, reply) => {
  if (message.type !== "check") return false;
  check(message.tabId).then((result) => reply({ ok: true, ...result }), (error) => reply({ ok: false, error: String(error.message || error) }));
  return true;
});
