// общий код фонового скрипта и окна расширения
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
    chrome.action.setBadgeText({ text: "" });
  } catch (e) {
    // приложение на компьютере не запущено — показываем это на значке расширения
    chrome.action.setBadgeBackgroundColor({ color: "#8a94a6" });
    chrome.action.setBadgeText({ text: "!" });
  }
}
