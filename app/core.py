"""Лента заявок: нашли свежий пост-заявку в группе → разослали каждому включённому водителю в личку.

Водитель сам решает, кому писать или звонить: в сообщении короткий текст поста и ссылки.
"""
from __future__ import annotations

import asyncio
import hashlib
import html
import logging
import re
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from .filters import (clean_str, extract_phone, keyword_hit, mask_phones, norm, to_int, to_price, valid_date,
                      valid_time)
from .pricing import Pricing

log = logging.getLogger("core")

WEEKDAYS = ["пн", "вт", "ср", "чт", "пт", "сб", "вс"]
SOURCE_LABEL = {"tg_group": "Telegram", "wa_group": "WhatsApp", "fb_group": "Facebook"}
KIND_LABEL = {"price": "💶 С ценой", "no_price": "🔎 Без цены", "driver": "🙋 Ищет водителя"}
KIND_ORDER = ("price", "no_price", "driver")
LANG_NAME = {"en": "английского", "uk": "украинского", "sr": "сербского", "hr": "хорватского", "bs": "боснийского",
             "me": "черногорского", "cnr": "черногорского", "de": "немецкого", "tr": "турецкого", "sq": "албанского",
             "pl": "польского", "it": "итальянского", "fr": "французского", "es": "испанского", "cs": "чешского",
             "be": "белорусского", "he": "иврита", "ar": "арабского", "zh": "китайского", "kk": "казахского"}
PRICE_RE = re.compile(r"(\d{2,4})\s*(€|eur|евро|euro|e\b)|(€)\s*(\d{2,4})", re.I)


def esc(s) -> str:
    return html.escape(str(s)) if s is not None else ""


class Core:
    def __init__(self, cfg, db, llm):
        self.cfg = cfg
        self.db = db
        self.llm = llm
        self.pricing = Pricing(cfg)
        self.tz = ZoneInfo(cfg.get("timezone", "UTC"))
        self.bot = None          # DriverBot
        self.fb = None           # FacebookGroups
        self.discovery = None    # автопоиск групп
        self._tasks: set[asyncio.Task] = set()

    # ================================================================ утилиты

    def spawn(self, coro):
        task = asyncio.create_task(self._guard(coro))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    @staticmethod
    async def _guard(coro):
        try:
            await coro
        except Exception:
            log.exception("фоновая задача упала")

    @staticmethod
    def ts() -> int:
        return int(time.time())

    def now(self) -> datetime:
        return datetime.now(self.tz)

    def today_str(self) -> str:
        n = self.now()
        return f"{n:%Y-%m-%d}, {WEEKDAYS[n.weekday()]}"

    @staticmethod
    def route_text(lead: dict) -> str:
        if lead.get("route_from") and lead.get("route_to"):
            return f"{lead['route_from']} → {lead['route_to']}"
        return lead.get("summary") or "Трансфер"

    def when_text(self, lead: dict) -> str:
        if not lead.get("trip_date"):
            return lead.get("trip_time") or ""
        d = datetime.strptime(lead["trip_date"], "%Y-%m-%d")
        day = f"{d:%d.%m} ({WEEKDAYS[d.weekday()]})"
        return f"{day} в {lead['trip_time']}" if lead.get("trip_time") else day

    async def maintenance(self):
        """Раз в 6 часов чистим базу, иначе при сотнях групп она растёт на десятки тысяч записей в день."""
        while True:
            now = self.ts()
            keep_seen = int(self.cfg.get("cleanup.seen_days", 7)) * 86400
            keep_feed = int(self.cfg.get("cleanup.feed_days", 30)) * 86400
            try:
                cur = await self.db.execute("DELETE FROM seen WHERE created_at < ? AND key NOT LIKE 'tglink:%'",
                                            (now - keep_seen,))
                links = await self.db.execute("DELETE FROM seen WHERE created_at < ? AND key LIKE 'tglink:%'",
                                              (now - 60 * 86400,))   # проверенные ссылки помним 2 месяца
                feed = await self.db.execute("DELETE FROM feed WHERE created_at < ?", (now - keep_feed,))
                if cur.rowcount or feed.rowcount or links.rowcount:
                    log.info("чистка базы: отметок %s, ссылок %s, старых заявок %s",
                             cur.rowcount, links.rowcount, feed.rowcount)
            except Exception:
                log.exception("ошибка чистки базы")
            await asyncio.sleep(6 * 3600)

    async def notify_admin(self, text: str):
        if self.bot:
            await self.bot.notify_admins(text)

    # ================================================================ заявки из групп

    async def classify(self, text: str) -> dict | None:
        if self.llm.enabled:
            res = await self.llm.classify_lead(mask_phones(text), self.today_str())
            if res is not None:
                return res
        # нейросеть недоступна — работаем по ключевым словам, без перевода
        if keyword_hit(text, self.cfg.get("filters.keywords", []), self.cfg.get("filters.stop_words", [])):
            m = PRICE_RE.search(text)
            price = (m.group(1) or m.group(4)) if m else None
            return {"is_request": True, "kind": "price" if price else "no_price", "price": price,
                    "currency": "EUR" if price else None, "text_ru": None}
        return None

    async def on_source_message(self, source: str, chat_id: str, chat_title: str, msg_id: str, text: str,
                                client: dict | None, link: str | None, posted_at: int | None = None,
                                deliver: bool = True) -> dict | None:
        """Новое сообщение в группе (Telegram / WhatsApp / Facebook). Возвращает заявку, если она создана.

        client — автор: {channel, ext_id, name, username, phone}, что известно.
        posted_at — когда опубликован пост (unix-время); старше leads.collect_hours — не заявка.
        deliver=False — только сохранить (догоняем пропущенное при запуске, водителям уйдёт сводка).
        """
        if posted_at and self.ts() - posted_at > float(self.cfg.get("leads.collect_hours", 24)) * 3600:
            return None
        if not await self.db.mark_seen(f"{source}:{chat_id}:{msg_id}"):
            return None
        text = (text or "").strip()
        if not 12 <= len(text) <= 2500:
            return None
        if not keyword_hit(text, self.cfg.get("filters.keywords", [])):
            return None
        # одно и то же объявление часто кидают сразу в несколько групп
        digest = hashlib.md5(norm(text)[:300].encode()).hexdigest()
        if not await self.db.mark_seen(f"text:{digest}"):
            return None

        info = await self.classify(text)
        if not info or not info.get("is_request"):
            return None

        author = client or {}
        if author.get("ext_id") and await self.db.recent_from_author(source, str(author["ext_id"]), 6):
            return None  # тот же человек повторил заявку в другой группе

        lead = await self.create_lead(source, chat_id, chat_title, msg_id, link, text, author, info, posted_at)
        log.info("заявка #%s из %s: %s", lead["id"], source, self.route_text(lead))
        if deliver:
            await self.deliver(lead)
        return lead

    def contact_url(self, source: str, author: dict, phone: str | None) -> str | None:
        """Ссылка «написать автору» для кнопки в Telegram."""
        digits = re.sub(r"\D", "", phone or "")
        if source == "tg_group":
            if author.get("username"):
                return f"https://t.me/{author['username']}"
            if digits:
                return f"https://t.me/+{digits}"
        if source == "wa_group" and digits:
            return f"https://wa.me/{digits}"
        if source == "fb_group" and author.get("ext_id"):
            return f"https://www.facebook.com/{author['ext_id']}"
        return None

    async def create_lead(self, source, chat_id, chat_title, msg_id, link, text, author: dict, info: dict,
                          posted_at: int | None = None) -> dict:
        frm, to = clean_str(info.get("from"), 100), clean_str(info.get("to"), 100)
        route = self.pricing.match(frm, to, text) or {}
        phone = author.get("phone") or extract_phone(text)
        lead_id = await self.db.insert("feed", dict(
            source=source, source_chat=chat_id, source_title=chat_title, source_msg_id=msg_id, link=link,
            text=text[:4000], summary=clean_str(info.get("summary"), 150),
            text_ru=clean_str(info.get("text_ru"), 400), lang=clean_str(info.get("lang"), 5),
            kind=info.get("kind") if info.get("kind") in KIND_LABEL else "no_price",
            price=to_price(info.get("price")), currency=clean_str(info.get("currency"), 5),
            route_from=frm, route_to=to, city=route.get("city") or clean_str(info.get("city"), 60),
            trip_date=valid_date(info.get("date")), trip_time=valid_time(info.get("time")),
            pax=to_int(info.get("pax")), flight=clean_str(info.get("flight"), 20),
            author_name=author.get("name"), author_username=author.get("username"),
            author_id=str(author["ext_id"]) if author.get("ext_id") else None, author_phone=phone,
            contact_url=self.contact_url(source, author, phone), posted_at=posted_at, created_at=self.ts(),
        ))
        return await self.db.get_lead(lead_id)

    # ================================================================ окно времени

    def window_options(self) -> list[int]:
        return [int(x) for x in self.cfg.get("leads.window_options", [30, 60, 90, 180, 360, 1440])]

    def driver_window(self, driver: dict) -> int:
        """За сколько минут водитель хочет получать посты."""
        return int(driver.get("window_min") or self.cfg.get("leads.default_window_minutes", 90))

    @staticmethod
    def window_label(minutes: int) -> str:
        if minutes < 60:
            return f"{minutes} мин"
        hours = minutes / 60
        if minutes % 1440 == 0:
            return "сутки" if minutes == 1440 else f"{minutes // 1440} сут"
        return f"{hours:g} ч".replace(".", ",")

    def lead_age_min(self, lead: dict) -> float:
        return (self.ts() - (lead.get("posted_at") or lead["created_at"])) / 60

    async def deliver(self, lead: dict):
        if not self.bot:    # режим без бота в Telegram: заявка уже в базе, её показывает страница заявок
            return
        drivers = await self.db.receivers()
        if not drivers:
            log.warning("заявка #%s: нет ни одного включённого водителя", lead["id"])
            return
        age = self.lead_age_min(lead)
        for d in drivers:
            if age <= self.driver_window(d):
                await self.bot.send_lead(d["tg_id"], lead)
                await asyncio.sleep(0.05)  # лимит Telegram — около 30 сообщений в секунду

    async def send_catch_up(self, lead_ids: list[int]):
        """После запуска: каждому водителю — одна сводка того, что опубликовали, пока бот был выключен."""
        if not lead_ids or not self.bot:
            return
        marks = ",".join("?" for _ in lead_ids)
        leads = await self.db.all(f"SELECT * FROM feed WHERE id IN ({marks}) "
                                  "ORDER BY COALESCE(posted_at, created_at) DESC", tuple(lead_ids))
        for d in await self.db.receivers():
            window = self.driver_window(d)
            mine = [l for l in leads if self.lead_age_min(l) <= window]
            if mine:
                for chunk in self.digest(mine, f"🔄 Пока бот был выключен, за {self.window_label(window)} нашлось"):
                    await self.bot.send(d["tg_id"], chunk)
                    await asyncio.sleep(0.05)

    def digest(self, leads: list[dict], title: str) -> list[str]:
        """Короткий список заявок со ссылками, по типам — одним или несколькими сообщениями (лимит Telegram 4096)."""
        limit = int(self.cfg.get("leads.digest_text", 160))
        parts, cur = [], f"<b>{title}: {len(leads)}</b>\n"
        n = 0
        for kind in KIND_ORDER:
            group = [l for l in leads if (l.get("kind") or "no_price") == kind]
            if not group:
                continue
            block = [f"\n<b>{KIND_LABEL[kind]} — {len(group)}</b>"]
            for l in group:
                n += 1
                about = " ".join((l.get("text_ru") or l["text"] or "").split())
                links = []
                if l["contact_url"]:
                    links.append(f'<a href="{esc(l["contact_url"])}">написать</a>')
                if l["link"] and l["link"].startswith("http"):
                    links.append(f'<a href="{esc(l["link"])}">пост</a>')
                head = " · ".join(x for x in (self.route_text(l) if (l["route_from"] or l["route_to"]) else "",
                                              self.price_text(l) if kind == "price" else "",
                                              self.when_text(l), self.age_text(l)) if x)
                src = " · ".join(x for x in (SOURCE_LABEL.get(l["source"], ""), l["source_title"]) if x)
                block.append(f"{n}. <b>{esc(head) or 'заявка'}</b>\n"
                             f"   {esc(about[:limit])}{'…' if len(about) > limit else ''}\n"
                             f"   <i>{esc(src)}</i>"
                             + (f" · {esc(l['author_phone'])}" if l["author_phone"] else "")
                             + (" · " + " · ".join(links) if links else ""))
            for item in block:
                if len(cur) + len(item) > 3900:
                    parts.append(cur)
                    cur = ""
                cur += item + "\n"
        parts.append(cur)
        return parts

    # ================================================================ тексты

    def age_text(self, lead: dict) -> str:
        posted = lead.get("posted_at")
        if not posted:
            return ""
        minutes = max(0, (self.ts() - posted) // 60)
        if minutes < 1:
            return "только что"
        if minutes < 60:
            return f"{minutes} мин назад"
        return f"{minutes // 60} ч {minutes % 60} мин назад"

    @staticmethod
    def price_text(lead: dict) -> str:
        if lead.get("price") is None:
            return ""
        cur = {"EUR": "€", "USD": "$", "RUB": "₽", None: "€"}.get(lead.get("currency"), lead.get("currency") or "")
        return f"{lead['price']:g} {cur}"

    def kind_text(self, lead: dict) -> str:
        label = KIND_LABEL.get(lead.get("kind") or "no_price", KIND_LABEL["no_price"])
        price = self.price_text(lead)
        return f"{label}: {price}" if lead.get("kind") == "price" and price else label

    def lead_text(self, lead: dict) -> str:
        """Отдельное сообщение водителю о новой заявке."""
        lines = [f"<b>{esc(self.kind_text(lead))}</b> · {esc(self.age_text(lead) or 'только что')}"]
        if lead["route_from"] or lead["route_to"]:
            lines.append(f"🚕 <b>{esc(self.route_text(lead))}</b>")
        details = [x for x in (self.when_text(lead), f"👥 {lead['pax']}" if lead["pax"] else "",
                               f"✈️ {lead['flight']}" if lead["flight"] else "") if x]
        if details:
            lines.append("📅 " + " · ".join(esc(x) for x in details))
        limit = int(self.cfg.get("leads.max_text", 400))
        original = " ".join((lead["text"] if self.cfg.get("leads.show_phone", True)
                             else mask_phones(lead["text"])).split())
        about = lead.get("text_ru") or original
        lines.append(f"📝 {esc(about[:limit])}{'…' if len(about) > limit else ''}")
        translated = lead.get("text_ru") and lead.get("lang") and lead["lang"] != "ru"
        if translated:
            lines.append(f"<blockquote expandable>🌐 Оригинал (с {LANG_NAME.get(lead['lang'], lead['lang'])}):\n"
                         f"{esc(original[:900])}</blockquote>")
        where = " · ".join(x for x in (SOURCE_LABEL.get(lead["source"], lead["source"]),
                                       f"«{lead['source_title']}»" if lead["source_title"] else "", lead["city"]) if x)
        lines.append(f"📍 {esc(where)}")
        who = lead["author_name"] or "автор"
        if lead["author_username"]:
            who += f" (@{lead['author_username']})"
        lines.append(f"👤 {esc(who)}" + (f" · 📞 {esc(lead['author_phone'])}" if lead["author_phone"] else ""))
        if not lead["contact_url"] and lead["source"] == "tg_group":
            lines.append("✉️ у автора нет username — ответьте ему в группе по кнопке «Открыть пост»")
        return "\n".join(lines)

    async def stats_text(self) -> str:
        now = self.ts()
        day = await self.db.one("SELECT COUNT(*) n FROM feed WHERE created_at>=?", (now - 86400,))
        week = await self.db.all("SELECT source, COUNT(*) n FROM feed WHERE created_at>=? GROUP BY source",
                                 (now - 7 * 86400,))
        drivers = await self.db.one("SELECT SUM(active=1) on_, SUM(active=0) off FROM drivers")
        return "\n".join([
            f"📊 <b>Заявки</b>: за сутки {day['n']}",
            "За 7 дней: " + (", ".join(f"{SOURCE_LABEL.get(r['source'], r['source'])} {r['n']}" for r in week) or "0"),
            f"Водители: включено {drivers['on_'] or 0}, выключено {drivers['off'] or 0}",
        ])
