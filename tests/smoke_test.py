"""Проверка всей цепочки без интернета: пост-заявка в группе → водителям в личку, с учётом выбранного времени.
Настоящий код бота, только отправка в Telegram подменена.
Запуск: python -m tests.smoke_test
"""
import asyncio
import os
import tempfile
import time
from types import SimpleNamespace

from app.bot import DriverBot
from app.config import Config
from app.core import Core
from app.db import DB
from app.pricing import Pricing

CFG = {
    "timezone": "Europe/Podgorica", "admins": [1],
    "drivers": {"require_approval": True},
    "leads": {"default_window_minutes": 90, "window_options": [30, 60, 90, 180, 360, 1440], "collect_hours": 24},
    "routes": [
        {"city": "Будва", "from": ["тиват", "tivat"], "to": ["будва", "budva"]},
        {"city": "Бар", "from": ["тиват", "tivat"], "to": ["бар", "sutomore"]},
    ],
    "filters": {"keywords": ["трансфер", "такси", "водител", "aerodrom", "prevoz"]},
}
NOW = int(time.time())


class FakeLLM:
    enabled = True

    async def classify_lead(self, text, today):
        low = text.lower()
        if "предлагаю" in low:
            return {"is_request": False}
        info = {"is_request": True, "kind": "no_price", "lang": "ru", "text_ru": None}
        if "будв" in low:
            info.update({"from": "аэропорт Тиват", "to": "Будва", "date": "2030-10-08", "time": "14:30", "pax": 2})
        if "prevoz" in low:
            info.update({"lang": "sr", "kind": "price", "price": 40, "currency": "EUR",
                         "text_ru": "Нужен трансфер из аэропорта Тиват в Будву, 40 евро"})
        return info


class FakeTelegram:
    """Вместо Telegram: запоминает, что бот отправил."""

    def __init__(self):
        self.sent = []

    async def send_message(self, chat_id, text, reply_markup=None, **kw):
        self.sent.append(SimpleNamespace(chat_id=chat_id, text=text, kb=reply_markup, message_id=len(self.sent)))
        return self.sent[-1]

    def to(self, chat_id):
        return [m for m in self.sent if m.chat_id == chat_id]


def buttons(msg):
    return {b.text: (b.url or b.callback_data) for row in (msg.kb.inline_keyboard if msg.kb else []) for b in row}


async def main():
    db = DB(os.path.join(tempfile.mkdtemp(), "t.db"))
    await db.open()
    try:
        await run(db)
    finally:
        await db.close()  # иначе поток aiosqlite не даст процессу завершиться при ошибке


async def run(db):
    core = Core(Config(CFG), db, FakeLLM())
    bot = DriverBot(core, "123456:AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA")
    tg = FakeTelegram()
    bot.bot = tg
    core.bot = bot
    tg_author = lambda uid, **kw: dict(channel="tg", ext_id=str(uid), **kw)

    # водители: Иван — по умолчанию 1,5 ч, Пётр выбрал 30 мин, Новичок ждёт подключения, Отдых выключил /stop
    for uid, name, active in ((900, "Иван", True), (901, "Пётр", True), (902, "Новичок", False), (903, "Отдых", True)):
        await db.add_driver(uid, name, None, active=active)
    await db.set_driver(901, window_min=30)
    await db.set_driver(903, muted=1)

    # 1. свежий пост → обоим включённым; текст, телефон, ссылки
    lead = await core.on_source_message(
        "tg_group", "-1001", "Черногория чат", "10",
        "Нужен трансфер из аэропорта Тиват в Будву завтра в 14:30, нас двое. +382 67 123 456",
        tg_author(501, name="Анна", username="anna_m"), "https://t.me/montenegro_chat/10", posted_at=NOW - 120)
    assert lead and lead["city"] == "Будва", lead
    assert {m.chat_id for m in tg.sent} == {900, 901}, [m.chat_id for m in tg.sent]
    msg = tg.to(900)[0]
    assert "аэропорт Тиват → Будва" in msg.text and "+382 67 123 456" in msg.text and "2 мин назад" in msg.text, msg.text
    assert msg.text.startswith("<b>🔎 Без цены</b>") and "Оригинал" not in msg.text, msg.text
    assert buttons(msg) == {"✉️ Написать автору": "https://t.me/anna_m",
                            "🔗 Открыть пост": "https://t.me/montenegro_chat/10"}, buttons(msg)
    print("✓ свежий пост ушёл двум включённым водителям: текст, телефон, «2 мин назад», ссылки на автора и пост")
    print("  ", msg.text.replace("\n", " | ")[:170])

    # 2. пост часовой давности: Ивану (1,5 ч) — да, Петру (30 мин) — нет
    before = len(tg.sent)
    await core.on_source_message("tg_group", "-1002", "Будва чат", "20", "Ищу такси Тиват — Бар, 3 человека",
                                 tg_author(502, name="Олег"), None, posted_at=NOW - 3600)
    assert [m.chat_id for m in tg.sent[before:]] == [900], [m.chat_id for m in tg.sent[before:]]
    print("✓ пост часовой давности получил только Иван (окно 1,5 ч), Пётр (окно 30 мин) — нет")

    # 3. старше суток, реклама, повтор текста, тот же автор в другой группе — не рассылаются
    before = len(tg.sent)
    await core.on_source_message("tg_group", "-1003", "", "30", "Нужен трансфер в Будву, срочно",
                                 tg_author(503), None, posted_at=NOW - 25 * 3600)
    await core.on_source_message("tg_group", "-1001", "", "11", "Предлагаю трансфер, свободная машина, водитель",
                                 tg_author(777), None, posted_at=NOW)
    await core.on_source_message("tg_group", "-1004", "", "12",
                                 "Нужен трансфер из аэропорта Тиват в Будву завтра в 14:30, нас двое. +382 67 123 456",
                                 tg_author(501), None, posted_at=NOW)
    await core.on_source_message("tg_group", "-1005", "", "13", "Срочно нужен трансфер Тиват Будва, 3 человека",
                                 tg_author(501), None, posted_at=NOW)
    assert len(tg.sent) == before, [m.text[:40] for m in tg.sent[before:]]
    print("✓ пост старше суток, реклама водителя, повтор текста и повтор от того же автора отфильтрованы")

    # 4. WhatsApp и Facebook: правильные ссылки «Написать автору»
    wa = await core.on_source_message("wa_group", "123@g.us", "", "w1", "Treba mi prevoz od aerodroma Tivat do Budve",
                                      dict(channel="wa", ext_id="38267000111@c.us", name="Marko", phone="+38267000111"),
                                      None, posted_at=NOW)
    fb = await core.on_source_message("fb_group", "https://www.facebook.com/groups/budva/", "Будва — объявления", "p1",
                                      "Ищу такси из Будвы в аэропорт Тиват в субботу утром",
                                      dict(channel="fb", ext_id="10001234", name="Ольга"),
                                      "https://www.facebook.com/groups/budva/posts/1/", posted_at=NOW - 300)
    assert wa["contact_url"] == "https://wa.me/38267000111", wa["contact_url"]
    wa_msg = tg.to(900)[-2].text
    assert "💶 С ценой: 40 €" in wa_msg and "📝 Нужен трансфер из аэропорта Тиват в Будву, 40 евро" in wa_msg, wa_msg
    assert "<blockquote expandable>🌐 Оригинал (с сербского)" in wa_msg and "Treba mi prevoz" in wa_msg, wa_msg
    print("✓ заявка на сербском: тип «💶 С ценой: 40 €», перевод на русский, оригинал под спойлером")
    print("  ", wa_msg.replace(chr(10), " | ")[:230])
    assert fb["contact_url"] == "https://www.facebook.com/10001234", fb["contact_url"]
    print("✓ WhatsApp → wa.me/номер, Facebook → профиль автора и ссылка на пост")

    # 5. «Заявки за период»: список со ссылками, новые сверху
    leads = await db.recent_leads(90)
    assert len(leads) == 4 and leads[0]["id"] == wa["id"], [l["id"] for l in leads]
    assert len(await db.recent_leads(30)) == 3
    digest = core.digest(leads, "📋 Заявки за 1,5 ч")
    assert len(digest) == 1 and "Заявки за 1,5 ч: 4" in digest[0] and 'href="https://t.me/anna_m">написать' in digest[0]
    d = digest[0]
    assert d.index("💶 С ценой — 1") < d.index("🔎 Без цены — 3"), d
    print("✓ «Заявки за период»: за 1,5 ч — 4, за 30 мин — 3; по типам («💶 С ценой», потом «🔎 Без цены»), со ссылками")
    print("  ", " | ".join(digest[0].split(chr(10))[:6])[:240])

    # 6. сводка после запуска: каждому — за его окно
    old = await core.on_source_message("tg_group", "-1006", "Котор чат", "40", "Нужен водитель Тиват — Будва вечером",
                                       tg_author(504, name="Ира"), None, posted_at=NOW - 2 * 3600, deliver=False)
    fresh = await core.on_source_message("tg_group", "-1006", "Котор чат", "41", "Ищу трансфер Тиват — Бар сегодня",
                                         tg_author(505, name="Лена"), None, posted_at=NOW - 600, deliver=False)
    before = len(tg.sent)
    await db.set_driver(900, window_min=180)
    await core.send_catch_up([old["id"], fresh["id"]])
    got = {m.chat_id: m.text for m in tg.sent[before:]}
    assert set(got) == {900, 901} and ": 2" in got[900] and ": 1" in got[901], got
    print("✓ после запуска: Иван (окно 3 ч) получил сводку из 2 постов, Пётр (30 мин) — из 1")

    # 7. админ: включение и выключение водителей
    assert await bot.is_admin(1) and not await bot.is_admin(900)
    await bot.set_active(902, True)
    assert "подключили" in tg.to(902)[-1].text
    await bot.set_active(901, False)
    _, kb = await bot.drivers_view()
    labels = [row[0].text for row in kb.inline_keyboard]
    assert "✅ Новичок" in labels and "⛔ Пётр" in labels and "🔕 Отдых" in labels, labels
    kb = bot.window_keyboard("win", 90)
    assert [b.text for row in kb.inline_keyboard for b in row] == ["30 мин", "1 ч", "✅ 1,5 ч", "3 ч", "6 ч", "сутки"]
    print("✓ админ включает и выключает водителей; кнопки времени:",
          [b.text for row in kb.inline_keyboard for b in row])

    # 8. города: короткое «бар» больше не путается с «барахло»
    p = Pricing(Config(CFG))
    assert p.match(None, None, "Нужен трансфер Тиват — Бар завтра")["city"] == "Бар"
    assert p.match(None, None, "Тиват, продаю барахло, нужен трансфер") is None
    print("✓ город «Бар» находится, «барахло» — нет")

    print("\n" + (await core.stats_text()).replace("<b>", "").replace("</b>", ""))
    print("\nВСЕ ПРОВЕРКИ ПРОЙДЕНЫ")


if __name__ == "__main__":
    asyncio.run(main())
