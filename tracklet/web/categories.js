const state = { categories: [], rules: { processes: [], domains: [] }, summary: null };

function normalizeName(kind, value) {
  let name = value.trim().toLowerCase();
  if (kind === "domain") name = name.replace(/^www\./, "");
  return name;
}

function ruleUrl(kind, name) {
  const base = kind === "process" ? "/api/processes/" : "/api/domains/";
  return base + encodeURIComponent(name) + "/category";
}

function categorySelect(selectedId, placeholder, onChange) {
  const select = el("select");
  if (placeholder) {
    const empty = el("option", "", placeholder);
    empty.value = "";
    select.append(empty);
  }
  for (const c of state.categories) {
    const option = el("option", "", c.name);
    option.value = c.id;
    select.append(option);
  }
  select.value = selectedId === null || selectedId === undefined ? "" : selectedId;
  if (onChange) select.addEventListener("change", () => select.value && onChange(Number(select.value)));
  return select;
}

async function assign(kind, name, categoryId) {
  await api(ruleUrl(kind, name), "PUT", { category_id: categoryId });
  await load();
}

function rulesLabel(n) {
  return n + " " + plural(n, ["правило", "правила", "правил"]);
}

function renderCategories() {
  const list = document.getElementById("categories");
  list.replaceChildren();
  const counts = new Map();
  for (const r of [...state.rules.processes, ...state.rules.domains]) {
    counts.set(r.category_id, (counts.get(r.category_id) || 0) + 1);
  }
  for (const c of state.categories) {
    const dot = el("span", "dot");
    dot.style.background = c.color;
    const remove = el("button", "icon-btn", "Удалить");
    remove.type = "button";
    remove.addEventListener("click", async () => {
      if (!confirm("Удалить категорию «" + c.name + "» вместе с её правилами?")) return;
      await api("/api/categories/" + c.id, "DELETE");
      await load();
    });
    const li = el("li");
    li.append(dot, el("span", "name", c.name), el("span", "muted small", rulesLabel(counts.get(c.id) || 0)), remove);
    list.append(li);
  }
}

function renderUnassigned() {
  const box = document.getElementById("unassigned");
  box.replaceChildren();
  const items = [
    ...state.summary.by_process.filter((p) => !p.category).map((p) => ({ kind: "process", name: p.process, title: appName(p), seconds: p.seconds })),
    ...state.summary.by_domain.filter((d) => !d.category).map((d) => ({ kind: "domain", name: d.domain, title: d.domain, seconds: d.seconds })),
  ].sort((a, b) => b.seconds - a.seconds);

  if (!items.length) {
    box.append(el("p", "empty", "Всё разнесено по категориям"));
    return;
  }
  for (const item of items.slice(0, 8)) {
    const row = el("div", "rule-row");
    const label = el("div", "rule-label");
    label.append(el("span", "row-name", item.title), el("span", "muted small", (item.kind === "process" ? "приложение" : "сайт") + " · " + fmt(item.seconds)));
    row.append(label, categorySelect(null, "Выбрать категорию", (id) => assign(item.kind, item.name, id)));
    box.append(row);
  }
}

function renderRules(containerId, kind, allRules) {
  const box = document.getElementById(containerId);
  box.replaceChildren();
  const query = document.getElementById("rule-search").value.trim().toLowerCase();
  const rules = allRules.filter((r) => ((r.label || "") + " " + r.name + " " + r.category).toLowerCase().includes(query));
  if (!rules.length) {
    box.append(el("p", "empty", query ? "Ничего не найдено" : "Правил пока нет"));
    return;
  }
  for (const r of rules) {
    const remove = el("button", "icon-btn", "Удалить");
    remove.type = "button";
    remove.addEventListener("click", async () => {
      await api(ruleUrl(kind, r.name), "DELETE");
      await load();
    });
    const row = el("div", "rule-row");
    const name = el("span", "row-name", r.label || r.name);
    if (r.label) name.title = r.name;
    row.append(name, categorySelect(r.category_id, null, (id) => assign(kind, r.name, id)), remove);
    box.append(row);
  }
}

function renderRuleCategory() {
  const select = document.getElementById("rule-category");
  const current = select.value;
  select.replaceChildren(...state.categories.map((c) => {
    const option = el("option", "", c.name);
    option.value = c.id;
    return option;
  }));
  if (current) select.value = current;
}

async function load() {
  const end = Math.floor(Date.now() / 1000) + 1;
  const start = end - 30 * 86400;
  const [categories, rules, summary] = await Promise.all([
    getJson("/api/categories"),
    getJson("/api/rules"),
    getJson("/api/summary?start=" + start + "&end=" + end),
  ]);
  Object.assign(state, { categories, rules, summary });
  renderCategories();
  renderUnassigned();
  renderRules("process-rules", "process", rules.processes);
  renderRules("domain-rules", "domain", rules.domains);
  renderRuleCategory();
}

document.getElementById("category-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const error = document.getElementById("category-error");
  const name = document.getElementById("category-name");
  error.hidden = true;
  try {
    await api("/api/categories", "POST", { name: name.value.trim(), color: document.getElementById("category-color").value });
    name.value = "";
    await load();
  } catch (err) {
    error.textContent = err.status === 409 ? "Такая категория уже есть" : "Не удалось добавить категорию";
    error.hidden = false;
  }
});

document.getElementById("rule-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const kind = document.getElementById("rule-kind").value;
  const input = document.getElementById("rule-name");
  const categoryId = Number(document.getElementById("rule-category").value);
  const name = normalizeName(kind, input.value);
  if (!name || !categoryId) return;
  await assign(kind, name, categoryId);
  input.value = "";
});

document.getElementById("import-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const result = document.getElementById("import-result");
  const file = document.getElementById("import-file").files[0];
  const mode = document.getElementById("import-mode").value;
  result.hidden = false;

  let data;
  try {
    data = JSON.parse(await file.text());
  } catch (err) {
    result.textContent = "Это не файл правил Tracklet";
    return;
  }
  if (mode === "replace" && !confirm("Все ваши категории и правила будут заменены содержимым файла. Продолжить?")) {
    result.hidden = true;
    return;
  }
  try {
    const added = await api("/api/settings/import?mode=" + mode, "POST", data);
    result.textContent = "Добавлено: " + added.categories + " " + plural(added.categories, ["категория", "категории", "категорий"]) +
      ", " + added.rules + " " + plural(added.rules, ["правило", "правила", "правил"]) +
      (added.skipped ? "; пропущено " + added.skipped + " (уже есть свои)" : "");
    await load();
  } catch (err) {
    result.textContent = err.status === 422 ? "Файл не подходит: это не файл правил Tracklet или он повреждён" : "Не удалось загрузить файл";
  }
});

document.getElementById("rule-search").addEventListener("input", () => {
  renderRules("process-rules", "process", state.rules.processes);
  renderRules("domain-rules", "domain", state.rules.domains);
});

renderSidebar("categories.html");
load().catch(console.error);
