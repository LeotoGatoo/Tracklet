let expiryTimer = null;

function formatDateTime(seconds) {
  return new Date(seconds * 1000).toLocaleString("ru-RU", { day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" });
}

async function loadDevices() {
  const devices = await getJson("/api/devices");
  const box = document.getElementById("devices");
  box.replaceChildren();
  if (!devices.length) {
    box.append(el("p", "empty", "Пока ни одного устройства"));
    return;
  }
  for (const d of devices) {
    const label = el("div", "rule-label");
    const synced = d.last_sync_at ? "последняя синхронизация " + formatDateTime(d.last_sync_at) : "ещё не синхронизировалось";
    label.append(el("span", "row-name", d.name), el("span", "muted small", synced));

    const remove = el("button", "icon-btn", "Отключить");
    remove.type = "button";
    remove.addEventListener("click", async () => {
      if (!confirm("Отключить «" + d.name + "»? Телефон больше не сможет присылать данные. Уже полученная статистика останется.")) return;
      await api("/api/devices/" + d.id, "DELETE");
      await loadDevices();
    });

    const row = el("div", "rule-row");
    row.append(label, remove);
    box.append(row);
  }
}

async function showPairingCode() {
  const pairing = await api("/api/pairing", "POST");
  document.getElementById("pairing").hidden = false;
  document.getElementById("pair-code").textContent = pairing.code.slice(0, 3) + " " + pairing.code.slice(3);

  const list = document.getElementById("pair-addresses");
  list.replaceChildren(...pairing.addresses.map((a) => el("li", "", a)));

  clearInterval(expiryTimer);
  const expires = document.getElementById("pair-expires");
  const tick = () => {
    const left = pairing.expires_at - Math.floor(Date.now() / 1000);
    if (left <= 0) {
      expires.textContent = "Код истёк — нажмите «Добавить устройство» ещё раз";
      clearInterval(expiryTimer);
      return;
    }
    expires.textContent = "Действует ещё " + Math.floor(left / 60) + ":" + String(left % 60).padStart(2, "0");
  };
  tick();
  expiryTimer = setInterval(tick, 1000);
}

// пока открыта страница, список обновляется сам — новый телефон появится сразу после сопряжения
setInterval(() => loadDevices().catch(console.error), 5000);

renderSidebar("devices.html");
document.getElementById("add").addEventListener("click", showPairingCode);
loadDevices().catch(console.error);
// со страницы «Начало работы» сюда переходят за кодом — показываем его сразу
if (location.hash === "#add") showPairingCode().catch(console.error);
