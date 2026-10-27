const kind = document.body.dataset.kind;
const view = { period: "day", offset: 0, device: "all" };
const state = { categories: [], items: [] };

function ruleUrl(name) {
  const base = kind === "process" ? "/api/processes/" : "/api/domains/";
  return base + encodeURIComponent(name) + "/category";
}

function categorySelect(selectedName, onChange) {
  const select = el("select");
  const empty = el("option", "", "Без категории");
  empty.value = "";
  select.append(empty);
  for (const c of state.categories) {
    const option = el("option", "", c.name);
    option.value = c.id;
    if (c.name === selectedName) option.selected = true;
    select.append(option);
  }
  select.addEventListener("change", () => select.value && onChange(Number(select.value)));
  return select;
}

function renderList() {
  const box = document.getElementById("list");
  box.replaceChildren();
  const query = document.getElementById("search").value.trim().toLowerCase();
  const items = state.items.filter((i) => (i.title + " " + i.name).toLowerCase().includes(query));
  if (!items.length) {
    box.append(el("p", "empty", query ? "Ничего не найдено" : "Пока нет данных"));
    return;
  }
  const top = items[0].seconds;
  for (const item of items) {
    const color = item.color || NO_CATEGORY_COLOR;

    const avatar = el("div", "avatar", item.title[0]);
    avatar.style.color = color;

    const fill = el("div", "meter-fill");
    fill.style.width = Math.round((item.seconds / top) * 100) + "%";
    fill.style.background = color;
    const meter = el("div", "meter");
    meter.append(fill);

    const head = el("div", "row-head");
    const title = el("span", "row-name", item.title);
    if (item.title !== item.name) title.title = item.name;
    head.append(title, el("span", "row-time", fmt(item.seconds)));
    const body = el("div", "row-body");
    body.append(head, meter);

    const select = categorySelect(item.category, async (id) => {
      await api(ruleUrl(item.name), "PUT", { category_id: id });
      await load();
    });

    const row = el("div", "row");
    row.append(avatar, body, select);
    box.append(row);
  }
}

async function load() {
  const range = periodRange(view.period, view.offset);
  const btn = document.getElementById("refresh");
  btn.classList.add("loading");
  try {
    const [categories, summary] = await Promise.all([
      getJson("/api/categories"),
      getJson("/api/summary?" + rangeQuery(view, range)),
    ]);
    state.categories = categories;
    const source = kind === "process" ? summary.by_process : summary.by_domain;
    state.items = source.map((r) => ({
      name: r[kind],
      title: kind === "process" ? appName(r) : r.domain,
      category: r.category,
      color: r.color,
      seconds: r.seconds,
    }));
    const total = state.items.reduce((sum, i) => sum + i.seconds, 0);
    document.getElementById("total").textContent = state.items.length
      ? "Всего: " + fmt(total) + " · " + state.items.length + " " + plural(state.items.length, kind === "process" ? ["приложение", "приложения", "приложений"] : ["сайт", "сайта", "сайтов"])
      : "";
    renderPeriodHeader(view, range);
    renderList();
  } catch (e) {
    console.error(e);
  } finally {
    btn.classList.remove("loading");
  }
}

renderSidebar(document.body.dataset.page);
bindPeriodControls(view, load);
document.getElementById("search").addEventListener("input", renderList);
load();
