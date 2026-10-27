// общий код фонового скрипта и окна расширения
const API = "http://127.0.0.1:8765/api/browser/tab";

async function sendActiveTab() {
  const [tab] = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
  let url = null;
  if (tab && /^https?:/.test(tab.url || "")) {
    // параметры и якорь (?token=...#...) отбрасываются ещё в браузере и никуда не передаются
    const parsed = new URL(tab.url);
    url = parsed.origin + parsed.pathname;
  }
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
