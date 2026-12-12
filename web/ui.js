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
};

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
