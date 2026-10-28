// общий код фонового скрипта и окна расширения
const API = "http://127.0.0.1:8765/api/browser/tab";
const ICON_API = "http://127.0.0.1:8765/api/browser/icon";

async function sendActiveTab() {
  const [tab] = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
  let url = null;
  if (tab && /^https?:/.test(tab.url || "")) {
    // параметры и якорь (?token=...#...) отбрасываются ещё в браузере и никуда не передаются
    const parsed = new URL(tab.url);
    url = parsed.origin + parsed.pathname;
  }

  let res;
  try {
    res = await fetch(API, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url }),
    });
  } catch (e) {
    // приложение на компьютере не запущено — показываем это на значке расширения
    chrome.action.setBadgeBackgroundColor({ color: "#8a94a6" });
    chrome.action.setBadgeText({ text: "!" });
    return;
  }
  chrome.action.setBadgeText({ text: "" });

  // приложение отвечает, нужен ли ему значок этого сайта; значок не обязателен, ошибки здесь не важны
  try {
    const reply = await res.json();
    if (reply.need_icon && url && tab.favIconUrl) await sendIcon(url);
  } catch (e) {}
}

// Значок берётся из кеша самого браузера (адрес _favicon), запросов в интернет при этом нет.
// favIconUrl проверяется заранее: без него браузер отдал бы стандартный значок-глобус.
async function sendIcon(pageUrl) {
  const iconUrl = chrome.runtime.getURL("/_favicon/?pageUrl=" + encodeURIComponent(pageUrl) + "&size=64");
  const bytes = new Uint8Array(await (await fetch(iconUrl)).arrayBuffer());
  let binary = "";
  for (const b of bytes) binary += String.fromCharCode(b);
  await fetch(ICON_API, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ url: pageUrl, png: btoa(binary) }),
  });
}
