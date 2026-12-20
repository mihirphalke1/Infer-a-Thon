const status = document.getElementById("status");
const LOCAL = "http://127.0.0.1:4173";
const { api = LOCAL } = await chrome.storage.local.get(["api"]);
document.getElementById("api").value = api;
document.getElementById("where").textContent = api;

document.getElementById("save").addEventListener("click", async () => {
  const address = document.getElementById("api").value.trim().replace(/\/$/, "") || LOCAL;
  await chrome.storage.local.set({ api: address });
  document.getElementById("where").textContent = address;
  status.textContent = "Settings saved.";
});

document.getElementById("check").addEventListener("click", async () => {
  const button = document.getElementById("check");
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  button.disabled = true;
  status.textContent = "Reading the page and checking it. This takes about 15 seconds…";
  const result = await chrome.runtime.sendMessage({ type: "check", tabId: tab.id });
  button.disabled = false;
  status.textContent = result.ok ? `Done: ${result.problems} problems. The report is open in Landmark.`
                                 : `Couldn’t check it: ${result.error}`;
});
