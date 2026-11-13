// дата из поля <input type="date"> → начало этого дня по местному времени, в секундах
function dayStart(value) {
  const [y, m, d] = value.split("-").map(Number);
  return Math.floor(new Date(y, m - 1, d) / 1000);
}

// конец периода — начало следующего дня, чтобы последний выбранный день вошёл целиком
function dayEnd(value) {
  const [y, m, d] = value.split("-").map(Number);
  return Math.floor(new Date(y, m - 1, d + 1) / 1000);
}

function isoDate(date) {
  return date.getFullYear() + "-" + String(date.getMonth() + 1).padStart(2, "0") + "-" + String(date.getDate()).padStart(2, "0");
}

function excludedRow(kind, name, title) {
  const row = el("div", "rule-row");
  const label = el("span", "row-name", title);
  if (title !== name) label.title = name;
  const back = el("button", "icon-btn", "Учитывать снова");
  back.type = "button";
  back.addEventListener("click", async () => {
    await api("/api/excluded/" + kind + "/" + encodeURIComponent(name), "DELETE");
    await load();
  });
  row.append(label, back);
  return row;
}

async function load() {
  const info = await getJson("/api/data");
  const oldest = info.oldest
    ? ", самая ранняя — " + new Date(info.oldest * 1000).toLocaleDateString("ru-RU", { day: "numeric", month: "long", year: "numeric" })
    : "";
  document.getElementById("data-info").textContent =
    "Статистика хранится только на этом компьютере: " + info.rows + " " + plural(info.rows, ["запись", "записи", "записей"]) + oldest;
  document.getElementById("retention").value = String(info.retention_months);

  const processes = document.getElementById("excluded-processes");
  processes.replaceChildren(...info.excluded.processes.map((p) => excludedRow("process", p.name, p.label || p.name)));
  if (!info.excluded.processes.length) processes.append(el("p", "empty", "Нет"));
  const domains = document.getElementById("excluded-domains");
  domains.replaceChildren(...info.excluded.domains.map((d) => excludedRow("domain", d, d)));
  if (!info.excluded.domains.length) domains.append(el("p", "empty", "Нет"));
}

document.getElementById("exclude-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const kind = document.getElementById("exclude-kind").value;
  const input = document.getElementById("exclude-name");
  const name = input.value.trim();
  if (!confirm("Не учитывать «" + name + "»? Уже записанное по нему будет удалено.")) return;
  const result = await api("/api/excluded", "POST", { kind, name });
  input.value = "";
  const box = document.getElementById("exclude-result");
  box.textContent = "«" + result.name + "» больше не учитывается. Удалено " + result.deleted + " " +
    plural(result.deleted, ["запись", "записи", "записей"]) + ".";
  box.hidden = false;
  await load();
});

document.getElementById("export-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const from = document.getElementById("export-from").value;
  const to = document.getElementById("export-to").value;
  const format = document.getElementById("export-format").value;
  window.location = "/api/export?start=" + dayStart(from) + "&end=" + dayEnd(to) + "&format=" + format;
});

document.getElementById("retention").addEventListener("change", async (e) => {
  const months = Number(e.target.value);
  if (months && !confirm("Записи старше " + months + " мес. будут удалены сейчас и дальше будут удаляться автоматически. Продолжить?")) {
    await load();
    return;
  }
  await api("/api/data/retention", "PUT", { months });
  await load();
});

document.getElementById("delete-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const from = document.getElementById("delete-from").value;
  const to = document.getElementById("delete-to").value;
  if (!confirm("Удалить всю статистику с " + from + " по " + to + "? Это нельзя отменить.")) return;
  const result = await api("/api/data/delete", "POST", { start: dayStart(from), end: dayEnd(to) });
  const box = document.getElementById("delete-result");
  box.textContent = "Удалено " + result.deleted + " " + plural(result.deleted, ["запись", "записи", "записей"]) + ".";
  box.hidden = false;
  await load();
});

const today = new Date();
const monthStart = new Date(today.getFullYear(), today.getMonth(), 1);
document.getElementById("export-from").value = isoDate(monthStart);
document.getElementById("export-to").value = isoDate(today);
document.getElementById("delete-from").value = isoDate(today);
document.getElementById("delete-to").value = isoDate(today);

renderSidebar("data.html");
load().catch(console.error);
