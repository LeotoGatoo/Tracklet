const REFRESH_MS = 30000;
const SCOPE_HINTS = {
  computer: "Уведомления придут на этом компьютере сразу, как только порог будет пройден.",
  phones: "Уведомления покажет сам телефон: он проверяет время приложений на месте. Цель дойдёт до телефона при ближайшей синхронизации.",
  all: "Уведомления придут на этом компьютере. Время с телефона учитывается по последней синхронизации, поэтому может отставать до часа.",
};

let editing = null;
let categories = [];

function dayBoxes() {
  return [...document.querySelectorAll("#goal-days input")];
}

function renderDayBoxes() {
  const box = document.getElementById("goal-days");
  box.replaceChildren(...DAY_NAMES.map((name, i) => {
    const label = el("label", "day");
    const input = el("input");
    input.type = "checkbox";
    input.value = String(i + 1);
    input.checked = true;
    label.append(input, el("span", "", name));
    return label;
  }));
}

function formValue() {
  const hours = Number(document.getElementById("goal-hours").value) || 0;
  const minutes = Number(document.getElementById("goal-minutes").value) || 0;
  return {
    kind: document.getElementById("goal-kind").value,
    category_id: Number(document.getElementById("goal-category").value),
    minutes: hours * 60 + minutes,
    scope: document.getElementById("goal-scope").value,
    warn_percent: Number(document.getElementById("goal-warn").value) || 80,
    enabled: editing ? editing.enabled : true,
    days: dayBoxes().filter((b) => b.checked).map((b) => b.value).join(""),
  };
}

function fillForm(item) {
  editing = item;
  document.getElementById("goal-kind").value = item ? item.kind : "goal";
  document.getElementById("goal-hours").value = item ? Math.floor(item.minutes / 60) : 1;
  document.getElementById("goal-minutes").value = item ? item.minutes % 60 : 0;
  if (item) document.getElementById("goal-category").value = item.category_id;
  document.getElementById("goal-scope").value = item ? item.scope : "computer";
  document.getElementById("goal-warn").value = item ? item.warn_percent : 80;
  for (const b of dayBoxes()) b.checked = item ? item.days.includes(b.value) : true;
  document.getElementById("form-title").textContent = item ? "Изменить: " + item.category : "Новая цель или лимит";
  document.getElementById("goal-save").textContent = item ? "Сохранить" : "Добавить";
  document.getElementById("goal-cancel").hidden = !item;
  updateFormHints();
}

function updateFormHints() {
  document.getElementById("warn-box").hidden = document.getElementById("goal-kind").value !== "limit";
  document.getElementById("scope-hint").textContent = SCOPE_HINTS[document.getElementById("goal-scope").value];
}

function renderGoal(item, info) {
  const box = el("div", "goal" + (item.enabled && item.active ? "" : " off"));

  const dot = el("span", "dot");
  dot.style.background = item.color;
  const head = el("div", "goal-head");
  head.append(
    dot,
    el("span", "name", item.category),
    el("span", "muted", (item.kind === "goal" ? "цель: " : "лимит: ") + goalTitle(item)),
    el("span", "spacer"),
    el("span", "chip", SCOPE_NAMES[item.scope]),
  );

  const line = el("div", "goal-line");
  line.append(
    el("span", "", fmt(item.seconds) + " из " + fmt(item.target)),
    el("span", "goal-" + item.state, item.enabled ? goalStatus(item) : "Выключено"),
  );

  const notes = [phoneDataNote(item, info), item.scope === "phones" ? "уведомления — на телефоне" : "уведомления — на этом компьютере"];

  const toggle = el("label", "switch");
  const checkbox = el("input");
  checkbox.type = "checkbox";
  checkbox.checked = item.enabled;
  checkbox.addEventListener("change", () => save(item.id, { ...item, enabled: checkbox.checked }));
  toggle.append(checkbox, "Включено");

  const edit = el("button", "icon-btn", "Изменить");
  edit.type = "button";
  edit.addEventListener("click", () => {
    fillForm(item);
    window.scrollTo({ top: 0, behavior: "smooth" });
  });
  const remove = el("button", "icon-btn", "Удалить");
  remove.type = "button";
  remove.addEventListener("click", async () => {
    if (!confirm("Удалить " + (item.kind === "goal" ? "цель" : "лимит") + " «" + item.category + "»?")) return;
    await api("/api/goals/" + item.id, "DELETE");
    if (editing && editing.id === item.id) fillForm(null);
    await load();
  });

  const actions = el("div", "goal-actions");
  actions.append(toggle, edit, remove);
  box.append(head, goalBar(item), line, el("span", "muted small", notes.filter(Boolean).join(" · ")), actions);
  return box;
}

async function save(id, body) {
  const value = {
    kind: body.kind, category_id: body.category_id, minutes: body.minutes,
    scope: body.scope, warn_percent: body.warn_percent, enabled: body.enabled, days: body.days,
  };
  await api(id ? "/api/goals/" + id : "/api/goals", id ? "PUT" : "POST", value);
  await load();
}

async function load() {
  const [info, cats] = await Promise.all([getJson("/api/goals"), getJson("/api/categories")]);
  if (cats.length !== categories.length) {
    categories = cats;
    const select = document.getElementById("goal-category");
    const current = select.value;
    select.replaceChildren(...cats.map((c) => {
      const option = el("option", "", c.name);
      option.value = c.id;
      return option;
    }));
    if (current) select.value = current;
  }
  document.getElementById("notifications").checked = info.notifications;

  const list = document.getElementById("goals");
  list.replaceChildren();
  if (!info.goals.length) {
    list.append(el("p", "empty", "Пока нет ни одной цели или лимита"));
    return;
  }
  for (const item of info.goals) list.append(renderGoal(item, info));
}

document.getElementById("goal-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const error = document.getElementById("goal-error");
  const value = formValue();
  error.hidden = true;
  if (value.minutes < 1 || value.minutes > 24 * 60) {
    error.textContent = "Время — от 1 минуты до 24 часов";
    error.hidden = false;
    return;
  }
  if (!value.days) {
    error.textContent = "Выберите хотя бы один день недели";
    error.hidden = false;
    return;
  }
  try {
    await save(editing ? editing.id : null, value);
    fillForm(null);
  } catch (err) {
    error.textContent = "Не удалось сохранить";
    error.hidden = false;
  }
});
document.getElementById("goal-cancel").addEventListener("click", () => fillForm(null));
document.getElementById("goal-kind").addEventListener("change", updateFormHints);
document.getElementById("goal-scope").addEventListener("change", updateFormHints);
document.getElementById("notifications").addEventListener("change", (e) =>
  api("/api/notifications", "PUT", { enabled: e.target.checked }).catch(console.error));

renderSidebar("goals.html");
renderDayBoxes();
fillForm(null);
load().catch(console.error);
setInterval(() => load().catch(console.error), REFRESH_MS);
