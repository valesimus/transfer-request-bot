"""Проверка Facebook-модуля без браузера и без интернета: разбор данных и обход групп.
Запуск: python -m tests.test_facebook
"""
import asyncio
import json
import os
import tempfile
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from app.config import Config
from app.db import DB
from app.sources import facebook as fbmod
from app.sources.fb_extract import extract_posts, group_key, parse_graphql_body, rate_limit_error

NOW = int(time.time())


def story(post_id, text, group_id="111", group_name="Трансферы Будва", slug=None, age_h=1.0, author=("42", "Анна")):
    """Узел поста в духе настоящего ответа Facebook: текст и дата глубоко внутри comet_sections."""
    return {
        "__typename": "Story", "post_id": post_id, "id": f"S:{post_id}",
        "comet_sections": {
            "content": {"story": {"message": {"text": text}}},
            "context_layout": {"story": {"comet_sections": {
                "actor_photo": {"story": {"actors": [{"__typename": "User", "id": author[0], "name": author[1]}]}},
                "metadata": [{"story": {"creation_time": NOW - int(age_h * 3600),
                                        "url": f"https://www.facebook.com/groups/{slug or group_id}/posts/{post_id}/?x=1"}}],
            }}},
            # комментарии и наш собственный аккаунт — их нельзя принять за пост или автора
            "feedback": {"comment_list_renderer": {"comments": [{"__typename": "Comment",
                                                                 "body": {"text": "Пишите в личку, отвезу!"}}]}},
        },
        "to": {"__typename": "Group", "id": group_id, "name": group_name},
        "viewer_actor": {"__typename": "User", "id": "999", "name": "Наш аккаунт"},
    }


def graphql_body(*stories):
    """Ответ /api/graphql: префикс и несколько JSON-документов построчно."""
    docs = [{"data": {"node": {"group_feed": {"edges": [{"node": s} for s in stories]}}}},
            {"label": "deferred", "data": {"x": 1}}]
    return "for (;;);" + "\n".join(json.dumps(d, ensure_ascii=False) for d in docs)


def check_extract():
    body = graphql_body(story("1001", "Нужен трансфер Тиват — Будва завтра в 10:00", slug="budva.transfer"))
    payloads = parse_graphql_body(body)
    assert len(payloads) == 2, payloads
    # тот же пост во встроенном JSON — без ссылки, но с текстом: поля должны склеиться
    embedded = {"require": [["ScheduledServerJS", "handle", None, [{"__bbox": {"result": {"data": {
        "node": {"__typename": "Story", "post_id": "1001", "message": {"text": "Нужен трансфер Тиват — Будва завтра в 10:00"}}}}}}]]]}
    posts = extract_posts([embedded] + payloads)
    assert len(posts) == 1, posts
    p = posts[0]
    assert p["text"].startswith("Нужен трансфер"), p
    assert p["author_name"] == "Анна" and p["author_id"] == "42", p
    assert p["group_id"] == "111" and p["group_name"] == "Трансферы Будва", p
    assert p["url"] == "https://www.facebook.com/groups/budva.transfer/posts/1001/", p
    assert p["group_key"] == "budva.transfer"
    assert abs(p["created_at"] - (NOW - 3600)) < 5
    assert rate_limit_error({"errors": [{"code": 1675004, "message": "Rate limit exceeded"}]})
    assert rate_limit_error({"data": {}}) is None
    assert group_key("https://m.facebook.com/groups/Budva.Transfer/?ref=share") == "budva.transfer"
    assert group_key("https://www.facebook.com/groups/feed/") is None
    print("✓ разбор: текст, автор (не наш аккаунт), группа, дата и ссылка; комментарии не путаются с постом")


class FakeCore:
    def __init__(self, cfg, db):
        self.cfg, self.db = cfg, db
        self.tz = ZoneInfo("Europe/Podgorica")
        self.sources, self.admin = [], []
        self.llm = type("L", (), {"enabled": False})()

    def now(self):
        return datetime.now(self.tz).replace(hour=12)

    async def notify_admin(self, text):
        self.admin.append(text)

    async def on_source_message(self, **kw):
        self.sources.append(kw)
        return {"id": len(self.sources)} if "трансфер" in kw["text"].lower() else None

    def route_text(self, lead):
        return ""


async def check_rotation():
    tmp = tempfile.mkdtemp()
    groups_file = os.path.join(tmp, "groups.txt")
    with open(groups_file, "w", encoding="utf-8") as f:
        f.write("# список групп\nhttps://www.facebook.com/groups/222/\n\nkotor.taxi  # комментарий\n")
    cfg = Config({"timezone": "Europe/Podgorica", "facebook": {
        "groups": ["https://www.facebook.com/groups/budva.transfer/?ref=bookmarks"],
        "groups_file": groups_file, "group_interval_minutes": [45, 360], "max_pages_per_hour": 3,
        "max_post_age_hours": 24, "active_hours": [0, 24], "page_pause_seconds": [0, 0]}})
    db = DB(os.path.join(tmp, "t.db"))
    await db.open()
    try:
        core = FakeCore(cfg, db)
        fb = fbmod.FacebookGroups(core, os.path.join(tmp, "fb_state.json"))
        assert set(fb.configured_groups()) == {"budva.transfer", "222", "kotor.taxi"}, fb.configured_groups()
        await fb.sync_groups()
        rows = {g["key"]: g for g in await fb.group_rows()}
        assert len(rows) == 3 and all(g["next_check_at"] >= NOW for g in rows.values())
        print("✓ список групп: из config.yaml и из файла, первые проверки размазаны по времени")

        # подменяем браузер: что «вернула» страница
        pages = {}

        async def fake_load(page, url, scrolls):
            fb.page_times.append(time.time())
            return pages[url.split("?")[0]], "Трансферы Будва"

        async def fake_body(page):
            return pages.get("body", "")
        fb._load = fake_load
        fb._body_text = fake_body

        g = rows["budva.transfer"]
        pages[g["url"]] = extract_posts(parse_graphql_body(graphql_body(
            story("1", "Нужен трансфер Тиват — Будва", slug="budva.transfer"),
            story("2", "Трансфер вчерашний", slug="budva.transfer", age_h=48),            # старый
            story("3", "Трансфер в чужой группе", group_id="777", slug="777"),            # рекомендация
        ))) + [{"id": "dom1", "text": "трансфер без даты", "url": None, "group_key": None, "created_at": None}]
        await fb._scan_group(None, g)
        assert [s["msg_id"] for s in core.sources] == ["1"], core.sources
        src = core.sources[0]
        assert src["chat_title"] == "Трансферы Будва", src
        assert src["client"] == {"channel": "fb", "ext_id": "42", "name": "Анна"}, src
        row = (await db.one("SELECT * FROM fb_groups WHERE key='budva.transfer'"))
        assert row["group_id"] == "111" and row["leads"] == 1 and row["interval_min"] == 45, row
        print("✓ группа: взята только свежая заявка этой группы; старый пост, чужая рекомендация и пост без даты "
              "при первом заходе пропущены; группа с заявкой — каждые 45 мин")

        # повторный заход без новых постов — проверять реже
        await fb._scan_group(None, row)
        row2 = await db.one("SELECT * FROM fb_groups WHERE key='budva.transfer'")
        assert row2["interval_min"] == 67.5 and len(core.sources) == 1, row2
        print("✓ тихая группа: интервал растёт (45 → 67 мин), повторно ничего не отправлено")

        # не участник группы
        pages[rows["kotor.taxi"]["url"]] = []
        pages["body"] = "Это закрытая группа. Вступить в группу"
        await fb._scan_group(None, rows["kotor.taxi"])
        row3 = await db.one("SELECT * FROM fb_groups WHERE key='kotor.taxi'")
        assert row3["last_error"] and row3["interval_min"] == 360, row3
        pages["body"] = ""
        print("✓ закрытая группа без членства: отмечена в /fb, проверяется раз в 6 ч")

        # лента групп: только группы из настроек, первая лента — без постов без даты
        pages[fbmod.FEED_URL] = extract_posts(parse_graphql_body(graphql_body(
            story("10", "Ищу трансфер Тиват — Котор", group_id="222", slug="222"),
            story("11", "Трансфер из группы не из списка", group_id="555", slug="555"),
        )))
        await fb._scan_feed(None)
        assert [s["msg_id"] for s in core.sources][-1] == "10" and len(core.sources) == 2, core.sources
        assert fb.feed_last["new"] == 1
        print("✓ лента групп: заявка из группы 222 взята, группа не из списка отброшена")

        # лимит страниц в час (в тесте 3): дальше страницы не грузятся
        fb.next_feed_at = 0
        assert not fb._budget_ok() or len(fb.page_times) < 3
        while fb._budget_ok():
            fb.page_times.append(time.time())
        assert await fb._step(None, None) is False
        print("✓ лимит страниц в час соблюдается")

        # отказ Facebook по лимиту — пауза
        fb.page_times.clear()

        async def limited(page, url, scrolls):
            raise fbmod.FBRateLimited("Rate limit exceeded")
        fb._load = limited
        await fb._step(None, None)
        assert await fb._paused() and "лимиту" in core.admin[-1], core.admin
        print("✓ отказ по лимиту: чтение групп на паузе, админу пришло уведомление")

        print("\n" + (await fb.status_text()).replace("<b>", "").replace("</b>", ""))
    finally:
        await db.close()


async def main():
    check_extract()
    await check_rotation()
    print("\nВСЕ ПРОВЕРКИ FACEBOOK ПРОЙДЕНЫ")


if __name__ == "__main__":
    asyncio.run(main())
