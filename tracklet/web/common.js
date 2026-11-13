const NO_CATEGORY_COLOR = "#8a94a6";

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

// plural(5, ["сайт", "сайта", "сайтов"]) → "сайтов"
function plural(n, forms) {
  const n10 = n % 10;
  const n100 = n % 100;
  if (n10 === 1 && n100 !== 11) return forms[0];
  if (n10 >= 2 && n10 <= 4 && (n100 < 12 || n100 > 14)) return forms[1];
  return forms[2];
}

function fmt(seconds) {
  const minutes = Math.round(seconds / 60);
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  if (h && m) return h + " ч " + m + " мин";
  if (h) return h + " ч";
  return m + " мин";
}

async function api(url, method, body) {
  const options = { method: method || "GET" };
  if (body !== undefined) {
    options.headers = { "Content-Type": "application/json" };
    options.body = JSON.stringify(body);
  }
  const res = await fetch(url, options);
  if (!res.ok) {
    const error = new Error(url + " " + res.status);
    error.status = res.status;
    throw error;
  }
  return res.status === 204 ? null : res.json();
}

const getJson = (url) => api(url);

// Квадратик с первой буквой; если у компьютера есть значок программы или сайта, буква заменяется на него.
// Картинка вставляется только после загрузки, поэтому при отсутствии значка не видно «битой» иконки.
function avatar(kind, key, title, color) {
  const box = el("div", "avatar", title[0]);
  box.style.color = color;
  const img = new Image();
  img.alt = "";
  img.onload = () => box.replaceChildren(img);
  img.src = "/api/icons/" + kind + "/" + encodeURIComponent(key);
  return box;
}

// у приложений Android процесс — это имя пакета, показываем название, если оно известно
function appName(item) {
  return item.label || item.process;
}

const ICONS = {
  home: '<path d="M3 11l9-8 9 8"/><path d="M5 10v10h14V10"/>',
  apps: '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>',
  globe: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18"/><path d="M12 3c3 3 3 15 0 18"/><path d="M12 3c-3 3-3 15 0 18"/>',
  tag: '<path d="M3 12V4h8l10 10-8 8z"/><circle cx="7.5" cy="8.5" r="1.2"/>',
  phone: '<rect x="7" y="2" width="10" height="20" rx="2.5"/><path d="M11 18h2"/>',
  flag: '<path d="M5 21V4"/><path d="M5 4h11l-2 4 2 4H5"/>',
  target: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1.2"/>',
  data: '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 1.7 3.6 3 8 3s8-1.3 8-3V5"/><path d="M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3"/>',
};

const NAV = [
  ["index.html", "Сводка", "home"],
  ["apps.html", "Приложения", "apps"],
  ["sites.html", "Сайты", "globe"],
  ["categories.html", "Категории", "tag"],
  ["goals.html", "Цели и лимиты", "target"],
  ["devices.html", "Устройства", "phone"],
  ["data.html", "Данные", "data"],
  ["start.html", "Начало работы", "flag"],
];

function renderSidebar(active) {
  const side = document.getElementById("sidebar");
  const brand = el("div", "brand");
  brand.append(el("span", "brand-mark"), el("span", "brand-name", "Tracklet"));
  const nav = el("nav", "nav");
  for (const [href, label, icon] of NAV) {
    const link = el("a", "nav-item" + (href === active ? " active" : ""));
    link.href = href;
    link.innerHTML = '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" ' +
      'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + ICONS[icon] + "</svg>";
    link.append(el("span", "", label));
    nav.append(link);
  }
  side.append(brand, nav);
}

// ----- выбор периода (общий для сводки, приложений и сайтов) -----

const CURRENT_TITLES = { day: "Сегодня", week: "Эта неделя", month: "Этот месяц" };

// offset — на сколько периодов назад от текущего (0 — текущий, -1 — предыдущий)
function periodRange(period, offset) {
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

function capitalize(text) {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function periodTitle(view, range) {
  if (view.offset === 0) return CURRENT_TITLES[view.period];
  const fmtDate = (opts) => range.start.toLocaleDateString("ru-RU", opts);
  if (view.period === "day") return view.offset === -1 ? "Вчера" : fmtDate({ day: "numeric", month: "long" });
  if (view.period === "week") return "Неделя";
  return capitalize(fmtDate({ month: "long", year: "numeric" }));
}

function renderPeriodHeader(view, range) {
  document.getElementById("title").textContent = periodTitle(view, range);
  const last = new Date(range.end - 1);
  const fmtDate = (d, opts) => d.toLocaleDateString("ru-RU", opts);
  document.getElementById("subtitle").textContent = view.period === "day"
    ? fmtDate(last, { weekday: "long", day: "numeric", month: "long", year: "numeric" })
    : fmtDate(range.start, { day: "numeric", month: "long" }) + " — " + fmtDate(last, { day: "numeric", month: "long", year: "numeric" });
  document.getElementById("next").disabled = view.offset >= 0;
}

function bindPeriodControls(view, onChange) {
  document.getElementById("periods").addEventListener("click", (e) => {
    const btn = e.target.closest("button[data-period]");
    if (!btn) return;
    view.period = btn.dataset.period;
    view.offset = 0;
    for (const b of document.querySelectorAll("#periods button")) b.classList.toggle("on", b === btn);
    onChange();
  });
  document.getElementById("prev").addEventListener("click", () => {
    view.offset -= 1;
    onChange();
  });
  document.getElementById("next").addEventListener("click", () => {
    if (view.offset < 0) view.offset += 1;
    onChange();
  });
  document.getElementById("refresh").addEventListener("click", onChange);
  document.getElementById("device-filter").addEventListener("click", (e) => {
    const btn = e.target.closest("button[data-device]");
    if (!btn) return;
    view.device = btn.dataset.device;
    for (const b of document.querySelectorAll("#device-filter button")) b.classList.toggle("on", b === btn);
    onChange();
  });
}

function rangeQuery(view, range) {
  return "start=" + range.from + "&end=" + range.to + "&device=" + view.device;
}

// ----- цели и лимиты (страница «Цели» и карточка на сводке) -----

const SCOPE_NAMES = { computer: "Компьютер", phones: "Телефон", all: "Компьютер и телефон" };
const LIMIT_COLORS = { warning: "#e8a33d", exceeded: "#d9534f" };

const DAY_NAMES = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"];

// дни недели цели: "1234567" — каждый день, "12345" — по будням; 1 — понедельник
function daysText(days) {
  if (days === "1234567") return "каждый день";
  if (days === "12345") return "по будням";
  if (days === "67") return "по выходным";
  return [...days].map((d) => DAY_NAMES[Number(d) - 1]).join(", ");
}

function goalTitle(item) {
  const amount = (item.kind === "goal" ? "не меньше " : "не больше ") + fmt(item.target) + " в день";
  return item.days === "1234567" ? amount : amount + ", " + daysText(item.days);
}

function goalStatus(item) {
  if (!item.active) return "Сегодня не действует";
  const left = item.target - item.seconds;
  if (item.kind === "goal") return left > 0 ? "Осталось " + fmt(left) : "Цель выполнена";
  if (left > 0) return "До лимита " + fmt(left);
  return left === 0 ? "Лимит исчерпан" : "Превышение на " + fmt(-left);
}

function goalBar(item) {
  const fill = el("div", "meter-fill");
  fill.style.width = Math.min(100, (item.seconds / item.target) * 100) + "%";
  if (item.kind === "goal") fill.style.background = item.state === "reached" ? "#3fb68b" : item.color;
  else fill.style.background = LIMIT_COLORS[item.state] || item.color;
  const meter = el("div", "meter");
  meter.append(fill);
  return meter;
}

// Данные телефона приходят с синхронизацией раз в час, поэтому прогресс с телефоном может отставать.
function phoneDataNote(item, info) {
  if (item.scope === "computer") return "";
  if (!info.has_phone) return "Телефон не подключён";
  if (!info.phone_synced_at) return "Телефон ещё не присылал данные";
  const synced = new Date(info.phone_synced_at * 1000);
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  if (synced < today) return "Телефон сегодня ещё не присылал данные";
  return "Данные телефона на " + synced.toLocaleTimeString("ru-RU", { hour: "2-digit", minute: "2-digit" });
}
