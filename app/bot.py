"""Telegram-бот: каждый водитель получает свежие посты-заявки себе в личку; админ включает и выключает водителей."""
from __future__ import annotations

import logging
import time

from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import (CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton, Message,
                           ReplyKeyboardMarkup)

from .config import env
from .core import esc

log = logging.getLogger("bot")

BTN_POSTS = "📋 Заявки за период"
BTN_WINDOW = "⏱ Присылать за…"
MENU = ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text=BTN_POSTS), KeyboardButton(text=BTN_WINDOW)]],
                           resize_keyboard=True, is_persistent=True)

DRIVER_HELP = (
    "Сюда приходят свежие посты, где люди ищут трансфер, — из групп Telegram и Facebook.\n"
    "Пишете или звоните сами: под постом кнопки «Написать автору» и «Открыть пост».\n\n"
    f"«{BTN_POSTS}» — все найденные посты за выбранное время одним списком\n"
    f"«{BTN_WINDOW}» — посты не старше какого времени присылать\n"
    "/stop — не присылать заявки · /start — снова присылать"
)
ADMIN_HELP = (
    "<b>Команды администратора</b>\n"
    "/drivers — водители: включить / выключить кнопкой\n"
    "/on @username или id — включить водителя\n"
    "/off @username или id — выключить водителя\n"
    "/stats — статистика\n"
    "/groups — сколько групп читает бот и какие нашёл сам\n"
    "/fb — состояние Facebook-групп · /resume — снять паузу с Facebook\n"
    "/test — пример заявки"
)


class DriverBot:
    def __init__(self, core, token: str):
        self.core = core
        self.db = core.db
        self.bot = Bot(token=token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
        self.dp = Dispatcher()
        self.config_admins = {int(a) for a in core.cfg.get("admins", []) if str(a).lstrip("-").isdigit()}
        self.admin_code = env("ADMIN_CODE")
        router = Router()
        self._setup(router)
        self.dp.include_router(router)

    async def run(self):
        await self.dp.start_polling(self.bot, handle_signals=False)

    # ================================================================ отправка

    async def admins(self) -> set[int]:
        return self.config_admins | await self.db.admin_ids()

    async def is_admin(self, user_id: int) -> bool:
        return user_id in await self.admins()

    async def send(self, chat_id, text: str, kb=None) -> Message | None:
        try:
            return await self.bot.send_message(chat_id, text, reply_markup=kb, disable_web_page_preview=True)
        except TelegramAPIError as e:
            log.warning("не отправлено в %s: %s", chat_id, e)
            return None

    async def notify_admins(self, text: str, kb=None):
        for admin in await self.admins():
            await self.send(admin, text, kb)

    @staticmethod
    def lead_keyboard(lead: dict) -> InlineKeyboardMarkup | None:
        row = []
        if lead["contact_url"]:
            row.append(InlineKeyboardButton(text="✉️ Написать автору", url=lead["contact_url"]))
        if lead["link"] and lead["link"].startswith("http"):
            row.append(InlineKeyboardButton(text="🔗 Открыть пост", url=lead["link"]))
        return InlineKeyboardMarkup(inline_keyboard=[row]) if row else None

    async def send_lead(self, driver_id: int, lead: dict) -> Message | None:
        return await self.send(driver_id, self.core.lead_text(lead), self.lead_keyboard(lead))

    def window_keyboard(self, prefix: str, current: int | None = None) -> InlineKeyboardMarkup:
        buttons = [InlineKeyboardButton(text=("✅ " if m == current else "") + self.core.window_label(m),
                                        callback_data=f"{prefix}:{m}") for m in self.core.window_options()]
        return InlineKeyboardMarkup(inline_keyboard=[buttons[i:i + 3] for i in range(0, len(buttons), 3)])

    # ================================================================ водители

    @staticmethod
    def driver_line(d: dict) -> str:
        state = "✅" if d["active"] else "⛔"
        if d["active"] and d.get("muted"):
            state = "🔕"
        return f"{state} {d['name']}" + (f" @{d['username']}" if d["username"] else "")

    async def drivers_view(self) -> tuple[str, InlineKeyboardMarkup | None]:
        rows = await self.db.all("SELECT * FROM drivers ORDER BY active DESC, created_at")
        if not rows:
            return "Водителей пока нет. Отправьте им ссылку на бота — пусть нажмут «Start».", None
        text = ("<b>Водители</b> — нажмите, чтобы включить или выключить\n"
                "✅ получает заявки · 🔕 сам выключил /stop · ⛔ выключен")
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=self.driver_line(d)[:60], callback_data=f"tog:{d['tg_id']}")] for d in rows])
        return text, kb

    async def set_active(self, tg_id: int, active: bool) -> dict | None:
        d = await self.db.get_driver(tg_id)
        if not d:
            return None
        await self.db.set_driver(tg_id, active=1 if active else 0)
        if bool(d["active"]) != active:
            if active:
                await self.send(tg_id, "✅ Вас подключили. Свежие заявки будут приходить сюда.\n\n" + DRIVER_HELP, MENU)
            else:
                await self.send(tg_id, "⛔ Администратор отключил вам заявки.")
        return await self.db.get_driver(tg_id)

    async def active_driver(self, user_id: int) -> dict | None:
        d = await self.db.get_driver(user_id)
        return d if d and d["active"] else None

    # ================================================================ обработчики

    def _setup(self, r: Router):
        core, db = self.core, self.db

        @r.message(CommandStart(), F.chat.type == "private")
        async def start(m: Message):
            u = m.from_user
            if not await self.admins():     # админов ещё нет — первый нажавший Start становится администратором
                await db.add_admin(u.id)
            admin = await self.is_admin(u.id)
            need_approval = core.cfg.get("drivers.require_approval", True) and not admin
            d, new = await db.add_driver(u.id, u.full_name, u.username, active=not need_approval)
            if admin and not d["active"]:
                await db.set_driver(u.id, active=1)
                d = await db.get_driver(u.id)
            if d["active"]:
                if d["muted"]:
                    await db.set_driver(u.id, muted=0)
                    await m.answer("🔔 Заявки снова будут приходить сюда.", reply_markup=MENU)
                else:
                    await m.answer(f"Привет, {esc(u.first_name)}! Вы подключены.\n\n{DRIVER_HELP}", reply_markup=MENU)
                if admin:
                    await m.answer(ADMIN_HELP)
                return
            await m.answer(f"Привет, {esc(u.first_name)}! Заявка на подключение отправлена администратору — "
                           f"как только он вас включит, сюда начнут приходить заказы.\n"
                           f"Ваш Telegram ID: <code>{u.id}</code>")
            if new:
                kb = InlineKeyboardMarkup(inline_keyboard=[[
                    InlineKeyboardButton(text="✅ Включить", callback_data=f"on:{u.id}"),
                    InlineKeyboardButton(text="❌ Не включать", callback_data=f"off:{u.id}")]])
                await self.notify_admins(f"🆕 Водитель хочет получать заявки: {esc(u.full_name)}"
                                         f"{' @' + esc(u.username) if u.username else ''} (id <code>{u.id}</code>)", kb)

        @r.message(Command("stop"), F.chat.type == "private")
        async def stop(m: Message):
            if await db.get_driver(m.from_user.id):
                await db.set_driver(m.from_user.id, muted=1)
            await m.answer("🔕 Заявки больше не присылаю. Чтобы снова получать — /start")

        @r.message(Command("admin"), F.chat.type == "private")
        async def become_admin(m: Message, command: CommandObject):
            if not self.admin_code or (command.args or "").strip() != self.admin_code:
                await m.answer("Неверный код.")
                return
            await db.add_admin(m.from_user.id)
            await db.add_driver(m.from_user.id, m.from_user.full_name, m.from_user.username, active=True)
            await db.set_driver(m.from_user.id, active=1)
            await m.answer(f"✅ Вы администратор (id <code>{m.from_user.id}</code>).\n\n{ADMIN_HELP}", reply_markup=MENU)

        @r.message(Command("ids"))
        async def ids(m: Message):
            await m.answer(f"chat_id: <code>{m.chat.id}</code>\nваш user_id: <code>{m.from_user.id}</code>")

        # ---------- период: «Заявки за период» и «Присылать за…»

        @r.message(F.text == BTN_POSTS)
        @r.message(Command("posts"))
        async def posts_menu(m: Message):
            d = await self.active_driver(m.from_user.id)
            if not d:
                await m.answer("Вы ещё не подключены — дождитесь, пока администратор вас включит.")
                return
            await m.answer("За какое время показать найденные заявки?",
                           reply_markup=self.window_keyboard("posts", core.driver_window(d)))

        @r.callback_query(F.data.startswith("posts:"))
        async def posts(cb: CallbackQuery):
            if not await self.active_driver(cb.from_user.id):
                await cb.answer("Вы не подключены", show_alert=True)
                return
            minutes = int(cb.data.split(":")[1])
            leads = await db.recent_leads(minutes, limit=int(core.cfg.get("leads.digest_limit", 40)))
            await cb.answer()
            if not leads:
                await cb.message.answer(f"За {core.window_label(minutes)} заявок не найдено.")
                return
            for chunk in core.digest(leads, f"📋 Заявки за {core.window_label(minutes)}"):
                await cb.message.answer(chunk, disable_web_page_preview=True)

        @r.message(F.text == BTN_WINDOW)
        @r.message(Command("time"))
        async def window_menu(m: Message):
            d = await self.active_driver(m.from_user.id)
            if not d:
                await m.answer("Вы ещё не подключены — дождитесь, пока администратор вас включит.")
                return
            await m.answer(f"Сейчас присылаю посты не старше <b>{core.window_label(core.driver_window(d))}</b>.\n"
                           "Выберите другое время:", reply_markup=self.window_keyboard("win", core.driver_window(d)))

        @r.callback_query(F.data.startswith("win:"))
        async def set_window(cb: CallbackQuery):
            if not await self.active_driver(cb.from_user.id):
                await cb.answer("Вы не подключены", show_alert=True)
                return
            minutes = int(cb.data.split(":")[1])
            await db.set_driver(cb.from_user.id, window_min=minutes)
            await cb.answer(f"Буду присылать посты не старше {core.window_label(minutes)}")
            try:
                await cb.message.edit_text(f"✅ Присылаю посты не старше <b>{core.window_label(minutes)}</b>.",
                                           reply_markup=self.window_keyboard("win", minutes))
            except TelegramBadRequest:
                pass

        # ---------- админ: включение водителей

        @r.callback_query(F.data.regexp(r"^(on|off|tog):-?\d+$"))
        async def toggle(cb: CallbackQuery):
            if not await self.is_admin(cb.from_user.id):
                await cb.answer("Только для администратора", show_alert=True)
                return
            action, tg_id = cb.data.split(":")
            d = await db.get_driver(int(tg_id))
            if not d:
                await cb.answer("Водитель не найден", show_alert=True)
                return
            active = {"on": True, "off": False}.get(action, not d["active"])
            d = await self.set_active(int(tg_id), active)
            await cb.answer(f"{d['name']}: {'включён' if active else 'выключен'}")
            try:
                if action == "tog":
                    text, kb = await self.drivers_view()
                    await cb.message.edit_text(text, reply_markup=kb)
                else:
                    await cb.message.edit_text(cb.message.html_text + f"\n\n{'✅ Включён' if active else '❌ Не включён'}")
            except TelegramBadRequest:
                pass

        async def admin_only(m: Message) -> bool:
            if not await self.is_admin(m.from_user.id):
                await m.answer("Команда только для администратора")
                return False
            return True

        @r.message(Command("drivers"))
        async def drivers(m: Message):
            if await admin_only(m):
                text, kb = await self.drivers_view()
                await m.answer(text, reply_markup=kb)

        async def switch(m: Message, command: CommandObject, active: bool):
            if not await admin_only(m):
                return
            d = await db.find_driver(command.args or "")
            if not d:
                await m.answer("Водитель не найден. Он должен сначала нажать «Start» у бота. Формат: /on @username")
                return
            d = await self.set_active(d["tg_id"], active)
            await m.answer(f"{self.driver_line(d)} — {'включён' if active else 'выключен'}")

        @r.message(Command("on"))
        async def on(m: Message, command: CommandObject):
            await switch(m, command, True)

        @r.message(Command("off"))
        async def off(m: Message, command: CommandObject):
            await switch(m, command, False)

        @r.message(Command("stats"))
        async def stats(m: Message):
            if await admin_only(m):
                await m.answer(await core.stats_text())

        @r.message(Command("fb"))
        async def fb_status(m: Message):
            if await admin_only(m):
                await m.answer(await core.fb.status_text() if core.fb else "Facebook-группы выключены (facebook.enabled)")

        @r.message(Command("groups"))
        async def groups(m: Message):
            if await admin_only(m):
                import json
                from .discovery import groups_status
                await m.answer(groups_status(core.cfg, json.loads(await db.kv_get("disc:recent", "[]"))),
                               disable_web_page_preview=True)

        @r.message(Command("resume"))
        async def resume(m: Message):
            if await admin_only(m):
                await db.kv_set("pause:fb_groups", 0)
                await m.answer("Пауза с Facebook снята")

        @r.message(Command("test"))
        async def test(m: Message):
            if not await admin_only(m):
                return
            sample = {"id": 0, "source": "tg_group", "source_title": "Черногория чат",
                      "link": "https://t.me/telegram", "text": "Ищу трансфер из аэропорта Тиват в Будву завтра "
                      "в 14:30, нас двое, 2 чемодана. Пишите +382 67 123 456", "summary": None,
                      "route_from": "аэропорт Тиват", "route_to": "Будва", "city": "Будва",
                      "trip_date": time.strftime("%Y-%m-%d"), "trip_time": "14:30", "pax": 2, "flight": None,
                      "author_name": "Анна", "author_username": "telegram", "author_phone": "+38267123456",
                      "contact_url": "https://t.me/telegram", "posted_at": int(time.time()) - 600,
                      "created_at": int(time.time())}
            await m.answer("Так водители видят заявку:\n\n" + core.lead_text(sample),
                           reply_markup=self.lead_keyboard(sample), disable_web_page_preview=True)

        @r.message(Command("help"))
        async def help_(m: Message):
            await m.answer(DRIVER_HELP, reply_markup=MENU)
            if await self.is_admin(m.from_user.id):
                await m.answer(ADMIN_HELP)

        @r.message(F.chat.type == "private", F.text)
        async def other(m: Message):
            await m.answer(DRIVER_HELP, reply_markup=MENU)
