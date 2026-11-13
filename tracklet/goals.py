import time

from tracklet import db

KINDS = ("goal", "limit")
SCOPES = ("computer", "phones", "all")
SCOPE_NAMES = {"computer": "компьютер", "phones": "телефон", "all": "компьютер и телефон"}
CHECK_INTERVAL = 30


# Границы текущих суток по местному времени и дата-ключ для отметок об уведомлениях.
# История активности при смене дня не трогается — меняется только интервал, за который считается прогресс.
def day_bounds(now):
    t = time.localtime(now)
    start = int(time.mktime((t.tm_year, t.tm_mon, t.tm_mday, 0, 0, 0, 0, 0, -1)))
    end = int(time.mktime((t.tm_year, t.tm_mon, t.tm_mday + 1, 0, 0, 0, 0, 0, -1)))
    return start, end, time.strftime("%Y-%m-%d", t)


def state_of(kind, seconds, target, warn_percent):
    if kind == "goal":
        return "reached" if seconds >= target else "progress"
    if seconds >= target:
        return "exceeded"
    if seconds * 100 >= target * warn_percent:
        return "warning"
    return "ok"


# Прогресс всех целей и лимитов за сегодня. live — ещё не записанный сегмент трекера
# (программа, домен, начало, конец по последнему вводу); он относится только к компьютеру.
# Из другого потока live передаётся функцией: её нужно вызвать уже после чтения базы
# (трекер убирает живой сегмент раньше, чем записывает его, — так он не посчитается дважды).
def progress(conn, now, live=None):
    start, end, _ = day_bounds(now)
    totals = {scope: db.category_seconds(conn, start, min(end, int(now) + 1), scope) for scope in SCOPES}
    if callable(live):
        live = live()
    if live:
        seconds = max(0, min(live["end"], now) - max(live["start"], start))
        category_id = db.category_of(conn, live["process"], live["domain"])
        for scope in ("computer", "all"):
            totals[scope][category_id] = totals[scope].get(category_id, 0) + seconds

    weekday = str(time.localtime(now).tm_wday + 1)
    items = []
    for g in db.list_goals(conn):
        target = g["minutes"] * 60
        seconds = int(totals[g["scope"]].get(g["category_id"], 0))
        items.append({
            "id": g["id"],
            "kind": g["kind"],
            "category_id": g["category_id"],
            "category": g["category"],
            "color": g["color"],
            "minutes": g["minutes"],
            "scope": g["scope"],
            "warn_percent": g["warn_percent"],
            "enabled": bool(g["enabled"]),
            "days": g["days"],
            # цель может действовать не каждый день: например, только по будням
            "active": weekday in g["days"],
            "seconds": seconds,
            "target": target,
            "state": state_of(g["kind"], seconds, target, g["warn_percent"]),
        })
    return items


def due_events(item):
    if item["kind"] == "goal":
        return ["reached"] if item["seconds"] >= item["target"] else []
    events = []
    if item["seconds"] * 100 >= item["target"] * item["warn_percent"]:
        events.append("warning")
    if item["seconds"] >= item["target"]:
        events.append("exceeded")
    return events


def fmt(seconds):
    minutes = int(seconds) // 60
    h, m = divmod(minutes, 60)
    if h and m:
        return f"{h} ч {m} мин"
    return f"{h} ч" if h else f"{m} мин"


def message(item, event):
    name, done, target = item["category"], fmt(item["seconds"]), fmt(item["target"])
    if event == "reached":
        return "Цель выполнена", f"{name}: {done} сегодня, цель — {target}"
    if event == "exceeded":
        return "Лимит исчерпан", f"{name}: {done} сегодня при лимите {target}"
    return "Лимит почти исчерпан", f"{name}: {done} из {target}"


# Проверка порогов на компьютере. Здесь уведомляются цели «компьютер» и «компьютер и телефон»;
# цели только для телефона проверяет сам телефон — так одно событие не приходит на оба устройства.
# Отметка в базе ставится до показа и только один раз за день, поэтому перезапуск программы
# и повторно присланные телефоном часы не вызывают повторных уведомлений.
def check(conn, now, live, notify):
    _, _, day = day_bounds(now)
    for item in progress(conn, now, live):
        if not item["enabled"] or not item["active"] or item["scope"] == "phones":
            continue
        new = [e for e in due_events(item) if db.mark_notified(conn, item["id"], day, e, int(now))]
        # если порог предупреждения и сам лимит пройдены одновременно (например, после синхронизации),
        # показываем только главное — о превышении
        for event in ("exceeded", "warning", "reached"):
            if event in new:
                notify(*message(item, event))
                break
