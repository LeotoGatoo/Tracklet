const REFRESH_MS = 60000;

const view = { period: "day", offset: 0, device: "all" };

function renderCategories(items) {
  const total = items.reduce((sum, c) => sum + c.seconds, 0);
  document.getElementById("total").textContent = fmt(total);

  const legend = document.getElementById("legend");
  legend.replaceChildren();
  if (!total) {
    document.getElementById("donut").style.background = "";
    legend.append(el("li", "empty", "Пока нет данных"));
    return;
  }

  let acc = 0;
  const stops = [];
  for (const c of items) {
    const color = c.color || NO_CATEGORY_COLOR;
    const from = acc;
    acc += (c.seconds / total) * 100;
    stops.push(color + " " + from.toFixed(2) + "% " + acc.toFixed(2) + "%");

    const li = el("li");
    const dot = el("span", "dot");
    dot.style.background = color;
    li.append(dot, el("span", "name", c.category), el("span", "time", fmt(c.seconds)));
    legend.append(li);
  }
  document.getElementById("donut").style.background = "conic-gradient(" + stops.join(", ") + ")";
}

function bucketLabel(index, range) {
  if (view.period === "day") return index % 3 === 0 ? String(index) : "";
  const d = new Date(range.start);
  d.setDate(d.getDate() + index);
  const label = String(d.getDate()).padStart(2, "0") + "." + String(d.getMonth() + 1).padStart(2, "0");
  const every = view.period === "week" ? 1 : 5;
  return index % every === 0 ? label : "";
}

function renderBuckets(items, range) {
  const count = view.period === "day" ? 24 : range.days;
  const byIndex = new Map(items.map((b) => [b.index, b]));
  const max = Math.max(1, ...items.map((b) => b.seconds));

  const bars = document.getElementById("bars");
  bars.replaceChildren();
  for (let i = 0; i < count; i++) {
    const b = byIndex.get(i);
    const bar = el("div", "bar");
    const fill = el("div", "bar-fill");
    fill.style.height = b ? Math.max(2, (b.seconds / max) * 150) + "px" : "0";
    fill.style.background = b ? b.color || NO_CATEGORY_COLOR : "transparent";
    if (b) fill.title = fmt(b.seconds);
    bar.append(fill, el("span", "bar-label", bucketLabel(i, range)));
    bars.append(bar);
  }

  const peak = document.getElementById("peak");
  if (!items.length) {
    peak.textContent = "";
    return;
  }
  const top = items.reduce((a, b) => (b.seconds > a.seconds ? b : a));
  let where;
  if (view.period === "day") {
    where = top.index + ":00 — " + (top.index + 1) + ":00";
  } else {
    const d = new Date(range.start);
    d.setDate(d.getDate() + top.index);
    where = d.toLocaleDateString("ru-RU", { day: "numeric", month: "long" });
  }
  peak.textContent = "Пик активности: " + where + ", " + fmt(top.seconds);
}

function renderRows(containerId, items, kind, keyOf, nameOf) {
  const box = document.getElementById(containerId);
  box.replaceChildren();
  if (!items.length) {
    box.append(el("p", "empty", "Пока нет данных"));
    return;
  }
  const top = items[0].seconds;
  for (const item of items.slice(0, 6)) {
    const color = item.color || NO_CATEGORY_COLOR;
    const name = nameOf(item);


    const fill = el("div", "meter-fill");
    fill.style.width = Math.round((item.seconds / top) * 100) + "%";
    fill.style.background = color;
    const meter = el("div", "meter");
    meter.append(fill);

    const head = el("div", "row-head");
    head.append(el("span", "row-name", name), el("span", "row-time", fmt(item.seconds)));
    const body = el("div", "row-body");
    body.append(head, meter);

    const row = el("div", "row");
    row.append(avatar(kind, keyOf(item), name, color), body);
    box.append(row);
  }
}

async function load() {
  const range = periodRange(view.period, view.offset);
  const by = view.period === "day" ? "hour" : "day";
  const query = rangeQuery(view, range);
  const btn = document.getElementById("refresh");
  btn.classList.add("loading");
  try {
    const [summary, buckets] = await Promise.all([
      getJson("/api/summary?" + query),
      getJson("/api/buckets?" + query + "&by=" + by),
    ]);
    renderPeriodHeader(view, range);
    document.getElementById("buckets-title").textContent = view.period === "day" ? "Активность по часам" : "Активность по дням";
    renderCategories(summary.by_category);
    renderBuckets(buckets, range);
    renderRows("apps", summary.by_process, "process", (p) => p.process, appName);
    renderRows("sites", summary.by_domain, "domain", (d) => d.domain, (d) => d.domain);
  } catch (e) {
    console.error(e);
  } finally {
    btn.classList.remove("loading");
  }
}

// цели всегда показываются за сегодня, независимо от выбранного периода сводки
async function loadGoals() {
  const info = await getJson("/api/goals");
  const items = info.goals.filter((g) => g.enabled && g.active);
  document.getElementById("goals-card").hidden = !items.length;
  const box = document.getElementById("goals-today");
  box.replaceChildren();
  for (const item of items) {
    const head = el("div", "row-head");
    head.append(
      el("span", "row-name", item.category + " · " + goalTitle(item)),
      el("span", "row-time goal-" + item.state, fmt(item.seconds) + " · " + goalStatus(item)),
    );
    const body = el("div", "row-body");
    body.append(head, goalBar(item));
    const note = phoneDataNote(item, info);
    if (note) body.append(el("span", "muted small", note));
    const row = el("div", "row");
    row.append(body);
    box.append(row);
  }
}

renderSidebar("index.html");
loadGoals().catch(console.error);
setInterval(() => loadGoals().catch(console.error), REFRESH_MS / 2);
bindPeriodControls(view, load);
load();
setInterval(load, REFRESH_MS);
