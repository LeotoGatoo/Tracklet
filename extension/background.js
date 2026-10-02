const API = "http://127.0.0.1:8765/api/browser/tab";

async function sendActiveTab() {
  const [tab] = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
  const url = tab && /^https?:/.test(tab.url || "") ? tab.url : null;
  try {
    await fetch(API, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url }),
    });
  } catch (e) {
    // приложение не запущено
  }
}

chrome.tabs.onActivated.addListener(sendActiveTab);
chrome.windows.onFocusChanged.addListener(sendActiveTab);
chrome.tabs.onUpdated.addListener((id, change) => {
  if (change.url || change.status === "complete") sendActiveTab();
});
