import pytest

from tracklet import db
from tracklet.defaults import DEFAULT_CATEGORIES, DEFAULTS_VERSION, DOMAIN_RULES, PROCESS_RULES


@pytest.fixture
def conn(tmp_path):
    return db.connect(tmp_path / "d.db")


def by_category(conn):
    return {r["category"]: r["seconds"] for r in db.time_by_category(conn, 0, 10**10)}


def test_domain_rule_applies_to_subdomains(conn):
    study = db.add_category(conn, "Учёба")
    db.set_domain_category(conn, "wikipedia.org", study)
    db.add_activity(conn, "pc", "chrome.exe", "", "https://ru.wikipedia.org/wiki/X", 0, 60)
    db.add_activity(conn, "pc", "chrome.exe", "", "https://notwikipedia.org/", 60, 90)

    assert by_category(conn) == {"Учёба": 60, "Без категории": 30}


def test_most_specific_domain_rule_wins_without_double_counting(conn):
    study = db.add_category(conn, "Учёба")
    chat = db.add_category(conn, "Общение")
    other = db.add_category(conn, "Прочее")
    db.set_domain_category(conn, "google.com", other)
    db.set_domain_category(conn, "docs.google.com", study)
    db.set_domain_category(conn, "mail.google.com", chat)
    db.add_activity(conn, "pc", "chrome.exe", "", "https://docs.google.com/d/1", 0, 100)
    db.add_activity(conn, "pc", "chrome.exe", "", "https://mail.google.com/", 100, 130)
    db.add_activity(conn, "pc", "chrome.exe", "", "https://google.com/search", 130, 140)

    assert by_category(conn) == {"Учёба": 100, "Общение": 30, "Прочее": 10}
    assert sum(r["seconds"] for r in db.time_by_domain(conn, 0, 10**10)) == 140


def test_fresh_database_gets_everything(conn):
    db.seed_defaults(conn)
    names = {r["name"] for r in db.list_categories(conn)}
    assert names == {name for name, _, _ in DEFAULT_CATEGORIES}
    rules = db.list_rules(conn)
    assert {r["name"]: r["category"] for r in rules["domains"]}["ozon.ru"] == "Покупки"
    assert {r["name"]: r["category"] for r in rules["processes"]}["com.zhiliaoapp.musically"] == "Соцсети"


def test_upgrade_from_version_2(conn):
    # база пользователя на версии 2: базовые категории, одно правило удалено, одно своё
    for name, color, since in DEFAULT_CATEGORIES:
        if since == 1:
            db.add_category(conn, name, color)
    ids = {r["name"]: r["id"] for r in db.list_categories(conn)}
    for since in (1, 2):
        for process, name in PROCESS_RULES[since].items():
            if name in ids:
                db.set_process_category(conn, process, ids[name])
    db.delete_process_rule(conn, "org.telegram.messenger")
    db.set_process_category(conn, "code.exe", ids["Прочее"])
    db.set_meta(conn, "defaults_version", 2)

    db.seed_defaults(conn)

    names = {r["name"] for r in db.list_categories(conn)}
    assert {"Соцсети", "Покупки", "Новости"} <= names
    processes = {r["name"]: r["category"] for r in db.list_rules(conn)["processes"]}
    assert "org.telegram.messenger" not in processes  # удалённое пользователем не вернулось
    assert processes["code.exe"] == "Прочее"  # своё правило не перезаписано
    assert processes["com.twitter.android"] == "Соцсети"  # новое из версии 3 добавлено


def test_defaults_are_consistent():
    names = {name for name, _, _ in DEFAULT_CATEGORIES}
    for rules in (PROCESS_RULES, DOMAIN_RULES):
        assert max(rules) <= DEFAULTS_VERSION
        seen = set()
        for version_rules in rules.values():
            assert set(version_rules.values()) <= names
            # одно и то же правило в двух версиях означало бы противоречие
            assert not (seen & set(version_rules))
            seen |= set(version_rules)
    for domain in (d for v in DOMAIN_RULES.values() for d in v):
        assert domain == domain.lower() and not domain.startswith("www.")
