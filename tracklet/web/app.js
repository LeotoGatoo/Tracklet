const CURRENT_TITLES = { day: "Сегодня", week: "Эта неделя", month: "Этот месяц" };
const REFRESH_MS = 60000;

let period = "day";
let offset = 0;

// offset — на сколько периодов назад от текущего (0 — текущий, -1 — предыдущий)
function periodRange() {
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  let start, end;
  if (period === "day") {
    start = new Date(today);
    start.setDate(start.getDate() + offset);
    end = new Date(start);
    end.setDate(end.getDate() + 1);
  } else if (period === "week") {
    start = new Date(today);
    start.setDate(start.getDate() - ((today.getDay() + 6) % 7) + offset * 7);
    end = new Date(start);
    end.setDate(end.getDate() + 7);
  } else {
    start = new Date(today.getFullYear(), today.getMonth() + offset, 1);
    end = new Date(today.getFullYear(), today.getMonth() + offset + 1, 1);
  }
  const days = Math.round((end - start) / 86400000);
  return { start, end, days, from: Math.floor(start / 1000), to: Math.floor(end / 1000) };
}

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
  if (period === "day") return index % 3 === 0 ? String(index) : "";
  const d = new Date(range.start);
  d.setDate(d.getDate() + index);
  const label = String(d.getDate()).padStart(2, "0") + "." + String(d.getMonth() + 1).padStart(2, "0");
  const every = period === "week" ? 1 : 5;
  return index % every === 0 ? label : "";
}

function renderBuckets(items, range) {
  const count = period === "day" ? 24 : range.days;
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
  if (period === "day") {
    where = top.index + ":00 — " + (top.index + 1) + ":00";
  } else {
    const d = new Date(range.start);
    d.setDate(d.getDate() + top.index);
    where = d.toLocaleDateString("ru-RU", { day: "numeric", month: "long" });
  }
  peak.textContent = "Пик активности: " + where + ", " + fmt(top.seconds);
}

function renderRows(containerId, items, nameKey) {
  const box = document.getElementById(containerId);
  box.replaceChildren();
  if (!items.length) {
    box.append(el("p", "empty", "Пока нет данных"));
    return;
  }
  const top = items[0].seconds;
  for (const item of items.slice(0, 6)) {
    const color = item.color || NO_CATEGORY_COLOR;
    const name = item[nameKey];

    const avatar = el("div", "avatar", name[0]);
    avatar.style.color = color;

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
    row.append(avatar, body);
    box.append(row);
  }
}

function capitalize(text) {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function periodTitle(range) {
  if (offset === 0) return CURRENT_TITLES[period];
  const fmtDate = (opts) => range.start.toLocaleDateString("ru-RU", opts);
  if (period === "day") return offset === -1 ? "Вчера" : fmtDate({ day: "numeric", month: "long" });
  if (period === "week") return "Неделя";
  return capitalize(fmtDate({ month: "long", year: "numeric" }));
}

function renderHeader(range) {
  document.getElementById("title").textContent = periodTitle(range);
  const last = new Date(range.end - 1);
  const fmtDate = (d, opts) => d.toLocaleDateString("ru-RU", opts);
  document.getElementById("subtitle").textContent = period === "day"
    ? fmtDate(last, { weekday: "long", day: "numeric", month: "long", year: "numeric" })
    : fmtDate(range.start, { day: "numeric", month: "long" }) + " — " + fmtDate(last, { day: "numeric", month: "long", year: "numeric" });
  document.getElementById("buckets-title").textContent = period === "day" ? "Активность по часам" : "Активность по дням";
  document.getElementById("next").disabled = offset >= 0;
}

async function load() {
  const range = periodRange();
  const by = period === "day" ? "hour" : "day";
  const query = "start=" + range.from + "&end=" + range.to;
  const btn = document.getElementById("refresh");
  btn.classList.add("loading");
  try {
    const [summary, buckets] = await Promise.all([
      getJson("/api/summary?" + query),
      getJson("/api/buckets?" + query + "&by=" + by),
    ]);
    renderHeader(range);
    renderCategories(summary.by_category);
    renderBuckets(buckets, range);
    renderRows("apps", summary.by_process, "process");
    renderRows("sites", summary.by_domain, "domain");
  } catch (e) {
    console.error(e);
  } finally {
    btn.classList.remove("loading");
  }
}

document.getElementById("periods").addEventListener("click", (e) => {
  const btn = e.target.closest("button[data-period]");
  if (!btn) return;
  period = btn.dataset.period;
  offset = 0;
  for (const b of document.querySelectorAll("#periods button")) b.classList.toggle("on", b === btn);
  load();
});
document.getElementById("prev").addEventListener("click", () => {
  offset -= 1;
  load();
});
document.getElementById("next").addEventListener("click", () => {
  if (offset < 0) offset += 1;
  load();
});
document.getElementById("refresh").addEventListener("click", load);

load();
setInterval(load, REFRESH_MS);
