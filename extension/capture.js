// Runs inside the page the person is looking at. It reads the page as it is now, after their
// login and any robot check they passed themselves, and changes nothing.
(() => {
  const rules = (sheet) => { try { return [...sheet.cssRules].map((rule) => rule.cssText).join("\n"); } catch { return null; } };
  const styles = {};
  const blocked = [];
  for (const sheet of document.styleSheets) {
    if (!sheet.href) continue;
    const text = rules(sheet);
    if (text === null) blocked.push(sheet.href); else styles[sheet.href] = text;
  }
  // Styles that scripts added straight to the browser.
  const extra = [...(document.adoptedStyleSheets || [])].map(rules).filter(Boolean).join("\n");
  const order = new Map();
  let count = 0;
  for (const image of document.querySelectorAll("img")) order.set(image, count++);
  const pictures = [...document.querySelectorAll("img[alt]")]
    .filter((image) => image.alt.trim().length >= 3 && image.checkVisibility() && !image.closest('[aria-hidden="true"]'))
    .map((image) => ({ image, box: image.getBoundingClientRect() }))
    .filter(({ box }) => box.width >= 48 && box.height >= 48)
    .sort((a, b) => b.box.width * b.box.height - a.box.width * a.box.height)
    .slice(0, 24)
    .map(({ image }) => ({ tagIndex: order.get(image), alt: image.alt.trim().slice(0, 200), src: image.currentSrc || image.src,
                           snippet: image.outerHTML.slice(0, image.outerHTML.indexOf(">") + 1).slice(0, 160) }));
  let html = "<!doctype html>\n" + document.documentElement.outerHTML;
  if (extra) html = html.replace("</head>", `<style>${extra.replace(/<\/style/gi, "<\\/style")}</style></head>`);
  return { url: location.href, title: document.title, html, styles, blocked, pictures,
           scripts: [...document.scripts].map((script) => script.src).filter(Boolean).slice(0, 300) };
})();
