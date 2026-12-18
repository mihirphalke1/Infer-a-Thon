export const statusLabels = {
  proposed: "Awaiting approval",
  verified: "Verified",
  blocked: "Abstained",
  failed: "Verification failed",
  clean: "No problems found",
  reported: "Report ready",
};

export const modeLabels = {
  live: "Live SIE",
  serverless: "Live SIE Serverless",
  recorded: "Recorded SIE",
  unavailable: "SIE unavailable",
};

const icons = {
  arrow: "M4 12h15m-6-6 6 6-6 6",
  external: "M13 5h6v6m0-6-9 9m7 0v5H5V7h5",
  code: "m8 6-6 6 6 6m8-12 6 6-6 6m-3-15-2 18",
  clipboard: "M9 6H6v14h12V6h-3M9 4h6v4H9zM9 12h6m-6 4h4",
  download: "M12 3v12m-5-5 5 5 5-5M5 16v4h14v-4",
  check: "m5 12 4 4L19 6",
  close: "m6 6 12 12m0-12L6 18",
  back: "M20 12H5m6-6-6 6 6 6",
  globe: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zm-9 9h18M12 3c2.5 2.6 3.8 5.6 3.8 9s-1.3 6.4-3.8 9c-2.5-2.6-3.8-5.6-3.8-9S9.5 5.6 12 3z",
  file: "M14 3H6v18h12V7zm0 0v4h4M9 13h6m-6 4h6",
  terminal: "M4 5h16v14H4zm3 4 3 3-3 3m5 0h5",
  copy: "M9 9h11v11H9zM5 15H4V4h11v1",
};

// A picture written into the page would fill the screen with base64; show where it starts instead.
export function snippet(html) {
  return String(html || "").replace(/(\bsrc(?:set)?=["']?)data:([\w/+.-]+)[;,][^"'\s>]*/gi, "$1data:$2…");
}

export function element(tag, className, content) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (content !== undefined && content !== null) node.append(content);
  return node;
}

export function icon(name) {
  const namespace = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(namespace, "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("focusable", "false");
  svg.classList.add("icon");
  const path = document.createElementNS(namespace, "path");
  path.setAttribute("d", icons[name]);
  svg.append(path);
  return svg;
}

export function action(label, className, onClick, iconName) {
  const button = element("button", className, label);
  button.type = "button";
  if (iconName) button.append(icon(iconName));
  if (onClick) button.addEventListener("click", onClick);
  return button;
}

function timestamp(value, withDate = false) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "Time unavailable";
  return new Intl.DateTimeFormat(undefined, {
    ...(withDate && { month: "short", day: "numeric" }),
    hour: "numeric",
    minute: "2-digit",
    second: "2-digit",
  }).format(date);
}

export function timeElement(value, withDate = false) {
  const time = element("time", "", timestamp(value, withDate));
  time.dateTime = value;
  return time;
}
