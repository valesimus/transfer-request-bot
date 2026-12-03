"""Проверка автопоиска групп без интернета: ссылки из сообщений, поиск Telegram, поиск Facebook, списки.
Запуск: python -m tests.test_discovery
"""
import asyncio
import os
import tempfile
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

from telethon.tl.types import Channel, ChatPhotoEmpty, User

from app import discovery as disc
from app.config import Config
from app.db import DB
from app.sources import facebook as fbmod
from app.sources.telegram_user import TelegramUserbot


def channel(cid, title, username, megagroup=True, members=500):
    return Channel(id=cid, title=title, photo=ChatPhotoEmpty(), date=datetime.now(), megagroup=megagroup,
                   broadcast=not megagroup, username=username, access_hash=cid, participants_count=members)


class FakeClient:
    """Вместо Telegram: get_entity по имени и поиск по фразе."""

    def __init__(self, entities, search):
        self.entities, self.search, self.resolved = entities, search, []

    async def get_entity(self, name):
        self.resolved.append(name)
        if name not in self.entities:
            raise ValueError("нет такой группы")
        return self.entities[name]

    async def __call__(self, request):  # SearchRequest
        return SimpleNamespace(chats=self.search.get(request.q, []))


class FakeCore:
    def __init__(self, cfg, db):
        self.cfg, self.db, self.admin = cfg, db, []

    async def notify_admin(self, text):
        self.admin.append(text)


async def main():
    tmp = Path(tempfile.mkdtemp())
    db = DB(str(tmp / "t.db"))
    await db.open()
    try:
        await run(tmp, db)
    finally:
        await db.close()


async def run(tmp: Path, db):
    tg_file, fb_file = tmp / "tg_groups.txt", tmp / "fb_groups.txt"
    tg_file.write_text("@budva_chat  # уже был\n#@spam_chat  # выключен вручную\n", encoding="utf-8")
    fb_file.write_text("https://www.facebook.com/groups/budvaexpats/\n", encoding="utf-8")
    cfg = Config({"telegram": {"watch_file": str(tg_file)}, "facebook": {"groups_file": str(fb_file)},
                  "discovery": {"enabled": True, "min_members": 30, "max_link_checks_per_hour": 20,
                                "telegram_queries_per_day": 40, "facebook_queries_per_day": 12}})
    core = FakeCore(cfg, db)

    # 1. ссылки из сообщения: группы — в очередь; боты, приглашения и ссылки на сообщения — правильно
    client = FakeClient({
        "kotor_chat": channel(1, "Котор — чат", "kotor_chat"),
        "bar_novosti": channel(2, "Бар новости", "bar_novosti", megagroup=False),        # канал-вещание
        "moscow_chat": channel(3, "Москва чат", "moscow_chat"),                          # не про Черногорию
        "tivat_small": channel(4, "Тиват мамы", "tivat_small", members=5),               # слишком маленькая
        "spam_chat": channel(5, "Будва спам", "spam_chat"),                              # выключен вручную
    }, {})
    d = disc.Discovery(core, client)
    d.offer_links("Заходите: t.me/kotor_chat, https://t.me/bar_novosti/123, t.me/moscow_chat, t.me/tivat_small "
                  "t.me/spam_chat t.me/joinchat/AAAA t.me/+AbCdEf t.me/taxi_montenegro_bot t.me/budva_chat")
    assert d.candidates == {"kotor_chat", "bar_novosti", "moscow_chat", "tivat_small", "spam_chat", "budva_chat"}, \
        d.candidates
    await d.check_links()
    text = tg_file.read_text(encoding="utf-8")
    assert "@kotor_chat" in text and "найдено по ссылке" in text, text
    for name in ("bar_novosti", "moscow_chat", "tivat_small"):
        assert f"@{name}" not in text, name
    assert text.count("@spam_chat") == 1 and text.count("@budva_chat") == 1, text
    assert "spam_chat" not in client.resolved and "budva_chat" not in client.resolved, client.resolved
    assert "Котор — чат" in core.admin[-1], core.admin
    print("✓ ссылки из сообщений: добавлен «Котор — чат»; канал, чужой город, маленькая группа, боты,")
    print("  приглашения и выключенные вручную — нет; уже известные даже не проверялись")

    # повторно та же ссылка — не проверяется второй раз
    before = len(client.resolved)
    d.offer_links("t.me/moscow_chat")
    await d.check_links()
    assert len(client.resolved) == before
    print("✓ одна и та же ссылка проверяется один раз")

    # 2. поиск Telegram по расписанию
    q = disc.tg_queries()[:2]
    client.search = {q[0]: [channel(10, "Русские в Будве", "rus_budva", members=3000),
                            channel(11, "Barcelona chat", "bcn_chat")],
                     q[1]: [channel(12, "Crna Gora oglasi", "cg_oglasi", members=900),
                            channel(13, "Закрытый чат Будвы", None)]}
    orig_sleep = asyncio.sleep
    disc.asyncio.sleep = lambda *_: orig_sleep(0)
    try:
        await d.search_step()
    finally:
        disc.asyncio.sleep = orig_sleep
    text = tg_file.read_text(encoding="utf-8")
    assert "@rus_budva" in text and "@cg_oglasi" in text and "bcn_chat" not in text, text
    assert int(await db.kv_get("disc:tg_cursor")) == 10 and float(await db.kv_get("disc:tg_next")) > 0
    print("✓ поиск Telegram: «Русские в Будве» и «Crna Gora oglasi» добавлены, «Barcelona chat» и закрытая — нет;")
    print("  следующая порция запросов — через", round((float(await db.kv_get('disc:tg_next')) -
                                                    __import__('time').time()) / 3600, 1), "ч")

    # 3. бот перечитывает список и читает новые группы без перезапуска
    reader = TelegramUserbot.__new__(TelegramUserbot)
    reader.core, reader.ignore = SimpleNamespace(cfg=cfg), set()
    names = reader.watch_list()
    assert {"kotor_chat", "rus_budva", "cg_oglasi", "budva_chat"} <= set(names) and "spam_chat" not in names, names
    print("✓ список для чтения сразу включает новые группы:", ", ".join(names))

    # 4. поиск Facebook внутри Facebook-модуля
    async def fake_search(page, query, captured):
        return {"budvaexpats": {"key": "budvaexpats", "url": "https://www.facebook.com/groups/budvaexpats/",
                                "name": "Budva Expats", "privacy": "public", "members": 12000},
                "prevoz.cg": {"key": "prevoz.cg", "url": "https://www.facebook.com/groups/prevoz.cg/",
                              "name": "Prevoz Crna Gora", "privacy": "public", "members": 845},
                "123456": {"key": "123456", "url": "https://www.facebook.com/groups/123456/",
                           "name": "Русские в Черногории", "privacy": "private", "members": 3400}}
    fbmod.search_groups = fake_search
    core.discovery = d
    core.now = lambda: datetime.now()
    fb = fbmod.FacebookGroups(core, tmp / "fb_state.json")
    assert await fb._discover_due()
    await fb._discover(None)
    text = fb_file.read_text(encoding="utf-8")
    assert "prevoz.cg" in text and text.count("budvaexpats") == 1 and "123456" not in text, text
    assert not await fb._discover_due()
    rows = {g["key"] for g in await fb.group_rows()}
    assert {"budvaexpats", "prevoz.cg"} <= rows, rows
    assert "Prevoz Crna Gora" in core.admin[-1]
    print("✓ поиск Facebook: открытая «Prevoz Crna Gora» добавлена и сразу в очереди чтения;")
    print("  закрытая и уже известная — нет; следующий запрос — не раньше, чем через ~2 ч")

    recent = __import__("json").loads(await db.kv_get("disc:recent"))
    print("\n" + disc.groups_status(cfg, recent).replace("<b>", "").replace("</b>", ""))
    print("\nВСЕ ПРОВЕРКИ АВТОПОИСКА ПРОЙДЕНЫ")


if __name__ == "__main__":
    asyncio.run(main())
