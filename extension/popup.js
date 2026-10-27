const STATUS_URL = "http://127.0.0.1:8765/api/browser/status";

async function show() {
  const status = document.getElementById("status");
  const text = document.getElementById("status-text");
  const hint = document.getElementById("hint");
  const url = document.getElementById("url");

  // перед проверкой отправляем текущую вкладку, чтобы показать актуальный адрес
  await sendActiveTab();
  try {
    const res = await fetch(STATUS_URL);
    if (!res.ok) throw new Error(res.status);
    const data = await res.json();
    status.className = "status ok";
    text.textContent = "Tracklet запущен";
    if (data.url) {
      hint.textContent = "Время на этой странице учитывается. Адрес передаётся только на этот компьютер, без параметров:";
      url.textContent = data.url;
      url.hidden = false;
    } else {
      hint.textContent = "Эта страница не учитывается: служебные страницы браузера не отслеживаются.";
    }
  } catch (e) {
    status.className = "status off";
    text.textContent = "Tracklet не запущен";
    hint.textContent = "Запустите Tracklet на компьютере (Tracklet.pyw) — расширение работает только вместе с ним.";
  }
}

show();
