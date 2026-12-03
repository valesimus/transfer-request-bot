"""Telegram-аккаунт для чтения групп. Только читает — никому ничего не пишет."""
from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from telethon import TelegramClient, errors, events, utils
from telethon.tl.types import User

log = logging.getLogger("telegram")


class TelegramUserbot:
    def __init__(self, core, api_id: int, api_hash: str, session_path: str):
        self.core = core
        self.client = TelegramClient(session_path, api_id, api_hash)
        cfg = core.cfg
        self.only = {str(g).lower().lstrip("@") for g in cfg.get("telegram.groups", [])}
        self.ignore = {str(g).lower().lstrip("@") for g in cfg.get("telegram.ignore_groups", [])}
        self.discovery = None    # автопоиск групп: подхватывает ссылки t.me/… из сообщений

    async def start(self):
        await self.client.connect()
        if not await self.client.is_user_authorized():
            raise RuntimeError("Telegram-аккаунт для чтения групп не авторизован. Выполните один раз: "
                               "python -m app.login_telegram")
        me = await self.client.get_me()
        log.info("Telegram: читаю группы от имени %s (@%s)", me.first_name, me.username)
        self.client.add_event_handler(self._on_message, events.NewMessage(incoming=True))

    async def run(self):
        self.core.spawn(self.catch_up())
        self.core.spawn(self.watch_loop())
        await self.client.run_until_disconnected()

    # ---------- открытые группы без вступления (список tg_groups.txt)

    def watch_list(self) -> list[str]:
        path = Path(self.core.cfg.get("telegram.watch_file", "tg_groups.txt") or "")
        if not path.is_file():
            return []
        names = []
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.split("#")[0].strip()
            if line:
                name = line.split()[0].replace("https://t.me/", "").replace("t.me/", "").lstrip("@").strip("/")
                if name and name.lower() not in self.ignore:
                    names.append(name)
        return list(dict.fromkeys(names))

    async def watch_loop(self):
        """Раз в watch_minutes смотрит новые сообщения в открытых группах, куда аккаунт не вступал."""
        minutes = float(self.core.cfg.get("telegram.watch_minutes", 10))
        joined = {d.id async for d in self.client.iter_dialogs() if d.is_group}
        entities: dict[str, object] = {}
        found_first_round: list[int] = []
        first_round, known = True, 0
        while True:
            started = time.time()
            names = self.watch_list()  # список пополняет автопоиск — перечитываем каждый круг
            if len(names) != known:
                known = len(names)
                log.info("Telegram: слежу без вступления за открытыми группами: %s, раз в %g мин", known, minutes)
            for name in names:
                if entities.get(name) is False:
                    continue
                try:
                    entity = entities.get(name)
                    if entity is None:
                        entity = await self.client.get_entity(name)
                        is_group = getattr(entity, "megagroup", False) or getattr(entity, "gigagroup", False)
                        if not is_group or utils.get_peer_id(entity) in joined:
                            entities[name] = False  # канал-вещание или уже читаем как участник
                            continue
                        entities[name] = entity
                    key = f"tgw:{utils.get_peer_id(entity)}"
                    last = int(await self.core.db.kv_get(key, 0))
                    msgs = await self.client.get_messages(entity, limit=100 if last else 50, min_id=last)
                    for msg in sorted(msgs, key=lambda m: m.id):
                        lead = await self._handle(msg, entity, deliver=bool(last), check_wanted=False)
                        if lead and not last:
                            found_first_round.append(lead["id"])
                    if msgs:
                        await self.core.db.kv_set(key, max(m.id for m in msgs))
                except errors.FloodWaitError as e:
                    log.warning("Telegram просит подождать %s с (группа %s)", e.seconds, name)
                    await asyncio.sleep(min(e.seconds + 1, 3600))
                except (ValueError, errors.UsernameInvalidError, errors.UsernameNotOccupiedError,
                        errors.ChannelPrivateError, errors.ChannelInvalidError) as e:
                    log.info("группа @%s недоступна (%s) — пропускаю", name, type(e).__name__)
                    entities[name] = False
                except Exception:
                    log.exception("ошибка чтения @%s", name)
                await asyncio.sleep(1.0)  # не спешим, чтобы Telegram не ограничил аккаунт
            if first_round:
                first_round = False
                await self.core.send_catch_up(found_first_round)
            await asyncio.sleep(max(30.0, minutes * 60 - (time.time() - started)))

    def _wanted(self, chat, chat_id: int) -> bool:
        keys = {str(chat_id), str(getattr(chat, "username", "") or "").lower()}
        if keys & self.ignore:
            return False
        return not self.only or bool(keys & self.only)

    async def catch_up(self):
        """При запуске: пройти все группы за последние часы — пока бот был выключен, что-то могли написать."""
        hours = float(self.core.cfg.get("telegram.catch_up_hours", 24))
        if hours <= 0:
            return
        cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
        found, groups = [], 0
        async for dialog in self.client.iter_dialogs():
            if not dialog.is_group or not self._wanted(dialog.entity, dialog.id):
                continue
            if dialog.date and dialog.date < cutoff:
                continue  # в группе давно ничего не писали
            groups += 1
            try:
                async for msg in self.client.iter_messages(dialog.entity, limit=300):
                    if msg.date < cutoff:
                        break
                    lead = await self._handle(msg, dialog.entity, deliver=False)
                    if lead:
                        found.append(lead["id"])
            except Exception as e:
                log.warning("не удалось прочитать историю %s: %r", dialog.name, e)
            await asyncio.sleep(0.5)  # не спешим, чтобы Telegram не ограничил аккаунт
        log.info("Telegram: просмотрено групп %s за %g ч, найдено заявок %s", groups, hours, len(found))
        await self.core.send_catch_up(found)

    async def _on_message(self, event):
        if event.is_group:
            await self._handle(event.message, await event.get_chat(), deliver=True)

    async def _handle(self, msg, chat, deliver: bool, check_wanted: bool = True):
        try:
            text = msg.raw_text
            if not text or (check_wanted and not self._wanted(chat, msg.chat_id)):
                return None
            if self.discovery:
                self.discovery.offer_links(text)
            sender = await msg.get_sender()
            if not isinstance(sender, User) or sender.bot:
                return None
            if getattr(chat, "username", None):
                link = f"https://t.me/{chat.username}/{msg.id}"
            elif getattr(chat, "megagroup", False):
                link = f"https://t.me/c/{chat.id}/{msg.id}"  # откроется только у участников группы
            else:
                link = None
            name = " ".join(x for x in (sender.first_name, sender.last_name) if x) or None
            return await self.core.on_source_message(
                source="tg_group", chat_id=str(msg.chat_id), chat_title=getattr(chat, "title", ""),
                msg_id=str(msg.id), text=text, link=link, posted_at=int(msg.date.timestamp()), deliver=deliver,
                client=dict(channel="tg", ext_id=str(sender.id), name=name, username=sender.username,
                            phone=("+" + sender.phone) if sender.phone else None),
            )
        except Exception:
            log.exception("ошибка обработки сообщения")
            return None
