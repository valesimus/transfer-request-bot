"""Автопоиск новых групп Черногории — бот сам пополняет списки, которые читает.

Три источника:
1. ссылки t.me/… в сообщениях групп — в чатах постоянно делятся ссылками на другие чаты;
2. поиск Telegram по ~200 запросам на всех языках — понемногу каждый день;
3. поиск Facebook-групп — несколько запросов в день (это делает модуль Facebook, в пределах лимита страниц).

Новые группы дописываются в tg_groups.txt / fb_groups.txt и сразу начинают читаться.
Строку, закомментированную «#», бот больше не добавит — так можно выключить ненужную группу навсегда.
"""
from __future__ import annotations

import asyncio
import json
import logging
import random
import re
import time
from datetime import date
from pathlib import Path

from .core import esc
from .montenegro import is_relevant, tg_queries
from .sources.fb_extract import group_key

log = logging.getLogger("discovery")

TG_LINK = re.compile(r"(?:https?://)?(?:t\.me|telegram\.me)/(?!joinchat|\+|c/|s/|addlist|share)"
                     r"([A-Za-z][A-Za-z0-9_]{4,31})(?![A-Za-z0-9_])", re.I)


# ================================================================ файлы со списками

def tg_names(path: Path) -> set[str]:
    """Все @имена из файла, включая закомментированные (их не добавляем повторно)."""
    if not path.is_file():
        return set()
    return {m.group(1).lower() for m in re.finditer(r"@([A-Za-z][A-Za-z0-9_]{3,31})", path.read_text(encoding="utf-8"))}


def append_tg(path: Path, groups: list[dict], how: str) -> list[dict]:
    """Дописывает новые открытые группы. Возвращает то, что реально добавлено."""
    have = tg_names(path)
    new = [g for g in groups if g.get("username") and g["username"].lower() not in have]
    if not new:
        return []
    if not path.is_file():
        path.write_text("# Telegram-группы Черногории, которые бот читает без вступления.\n"
                        "# Ненужную группу выключите, поставив # в начале строки.\n", encoding="utf-8")
    with path.open("a", encoding="utf-8") as f:
        f.write(f"\n# {how}, {date.today():%d.%m.%Y}\n")
        f.writelines(f"@{g['username']:<34} # {g.get('title', '')[:60]} · {g.get('members') or '?'} уч.\n" for g in new)
    return new


def fb_keys(path: Path) -> set[str]:
    if not path.is_file():
        return set()
    return {k for k in (group_key(line) for line in path.read_text(encoding="utf-8").splitlines()) if k}


def append_fb(path: Path, groups: list[dict], how: str) -> list[dict]:
    have = fb_keys(path)
    new = [g for g in groups if g["key"] not in have and g.get("privacy") != "private"]
    if not new:
        return []
    with path.open("a", encoding="utf-8") as f:
        f.write(f"\n# {how}, {date.today():%d.%m.%Y}\n")
        f.writelines(f"{g['url']:<60} # {g['name'][:60]} · {g.get('members') or '?'} уч.\n" for g in new)
    return new


# ================================================================ поиск Telegram

def is_people_group(entity) -> bool:
    """Группа или чат, где пишут люди (не канал-вещание)."""
    from telethon.tl.types import Channel, Chat
    return isinstance(entity, Chat) or (isinstance(entity, Channel) and (entity.megagroup or entity.gigagroup))


async def tg_search(client, queries: list[str], limit: int = 50, pause: tuple[float, float] = (2.5, 5),
                    progress=None) -> tuple[dict[str, dict], list[str], str | None]:
    """Поиск открытых групп по фразам. Возвращает (группы, выполненные запросы, причина остановки)."""
    from telethon import errors, utils
    from telethon.tl.functions.contacts import SearchRequest
    found: dict[str, dict] = {}
    done: list[str] = []
    for q in queries:
        try:
            res = await client(SearchRequest(q=q, limit=limit))
        except errors.FloodWaitError as e:
            if e.seconds <= 90:
                await asyncio.sleep(e.seconds + 2)
                continue
            return found, done, f"Telegram ограничил поиск на {e.seconds // 60} мин"
        except errors.RPCError as e:
            log.info("поиск «%s» не удался: %s", q, e)
            done.append(q)
            continue
        new = 0
        for entity in res.chats:
            if not is_people_group(entity):
                continue
            title, username = getattr(entity, "title", "") or "", getattr(entity, "username", None)
            if not is_relevant(title, username):
                continue
            pid = str(utils.get_peer_id(entity))
            new += pid not in found
            found[pid] = {"id": pid, "title": title, "username": username,
                          "members": getattr(entity, "participants_count", None)}
        done.append(q)
        if progress:
            progress(q, new, len(found))
        await asyncio.sleep(random.uniform(*pause))
    return found, done, None


# ================================================================ автопоиск внутри бота

class Discovery:
    def __init__(self, core, client):
        self.core = core
        self.cfg = core.cfg
        self.db = core.db
        self.client = client
        self.tg_file = Path(self.cfg.get("telegram.watch_file", "tg_groups.txt"))
        self.candidates: set[str] = set()
        self.resolves: list[float] = []

    def offer_links(self, text: str):
        """Ссылки на Telegram-группы из сообщения — в очередь на проверку."""
        if not self.cfg.get("discovery.telegram_from_links", True):
            return
        for m in TG_LINK.finditer(text or ""):
            name = m.group(1).lower()
            if not name.endswith("bot"):
                self.candidates.add(name)

    async def run(self):
        if not self.cfg.get("discovery.enabled", True):
            return
        await asyncio.sleep(120)  # сначала пусть бот догонит пропущенное
        while True:
            try:
                await self.check_links()
                await self.search_step()
            except Exception:
                log.exception("ошибка автопоиска групп")
            await asyncio.sleep(600)

    async def check_links(self):
        """Проверяем ссылки из сообщений: открытая группа про Черногорию — добавляем."""
        from telethon import errors
        limit = int(self.cfg.get("discovery.max_link_checks_per_hour", 20))
        min_members = int(self.cfg.get("discovery.min_members", 30))
        known = tg_names(self.tg_file)
        added = []
        while self.candidates:
            self.resolves = [t for t in self.resolves if time.time() - t < 3600]
            if len(self.resolves) >= limit:
                break
            name = self.candidates.pop()
            if name in known or not await self.db.mark_seen(f"tglink:{name}"):
                continue
            self.resolves.append(time.time())
            try:
                entity = await self.client.get_entity(name)
            except errors.FloodWaitError as e:
                self.candidates.add(name)
                await self.db.execute("DELETE FROM seen WHERE key=?", (f"tglink:{name}",))
                log.info("проверка ссылок: Telegram просит подождать %s с", e.seconds)
                break
            except Exception:
                continue  # нет такой группы или она закрыта
            title = getattr(entity, "title", "") or ""
            members = getattr(entity, "participants_count", None)
            if is_people_group(entity) and is_relevant(title, name) and (members is None or members >= min_members):
                added += append_tg(self.tg_file, [{"username": getattr(entity, "username", None) or name,
                                                   "title": title, "members": members}], "найдено по ссылке в чате")
            await asyncio.sleep(random.uniform(3, 8))
        if added:
            await report_new(self.core, "Telegram", [f"@{g['username']} — {g['title']}" for g in added])

    async def search_step(self):
        """Порция поисковых запросов Telegram — раз в несколько часов, за сутки проходит запросов per_day."""
        per_day = int(self.cfg.get("discovery.telegram_queries_per_day", 40))
        if per_day <= 0 or time.time() < float(await self.db.kv_get("disc:tg_next", 0)):
            return
        batch = 10
        queries = tg_queries()
        cursor = int(await self.db.kv_get("disc:tg_cursor", 0)) % len(queries)
        part = (queries + queries)[cursor:cursor + batch]
        found, done, stopped = await tg_search(self.client, part)
        await self.db.kv_set("disc:tg_cursor", (cursor + len(done)) % len(queries))
        await self.db.kv_set("disc:tg_next", time.time() + (6 * 3600 if stopped else 86400 * batch / per_day))
        min_members = int(self.cfg.get("discovery.min_members", 30))
        groups = [g for g in found.values() if g["username"] and (g["members"] or min_members) >= min_members]
        added = append_tg(self.tg_file, groups, "найдено автопоиском")
        log.info("автопоиск Telegram: запросов %s, найдено %s, новых %s%s", len(done), len(found), len(added),
                 f" ({stopped})" if stopped else "")
        if added:
            await report_new(self.core, "Telegram",
                             [f"@{g['username']} — {g['title']} · {g['members'] or '?'} уч." for g in added])


async def report_new(core, where: str, lines: list[str]):
    """Запомнить новые группы для /groups и сообщить администратору."""
    recent = json.loads(await core.db.kv_get("disc:recent", "[]"))
    recent = ([f"{date.today():%d.%m} {where}: {l}" for l in lines] + recent)[:30]
    await core.db.kv_set("disc:recent", json.dumps(recent, ensure_ascii=False))
    if core.cfg.get("discovery.notify_admin", True):
        shown = "\n".join(f"• {esc(l)}" for l in lines[:15])
        more = f"\n…и ещё {len(lines) - 15}" if len(lines) > 15 else ""
        await core.notify_admin(f"🔍 Новые группы ({where}): {len(lines)}\n{shown}{more}\n"
                                f"Уже читаю. Выключить группу — поставить # в начале строки в списке.")


def groups_status(cfg, recent: list[str]) -> str:
    tg = Path(cfg.get("telegram.watch_file", "tg_groups.txt"))
    fb = Path(cfg.get("facebook.groups_file", "fb_groups.txt"))

    def active(path: Path, is_fb: bool) -> int:
        if not path.is_file():
            return 0
        lines = [l.split("#")[0].strip() for l in path.read_text(encoding="utf-8").splitlines()]
        return sum(1 for l in lines if l and (group_key(l) if is_fb else l.startswith("@")))
    lines = [f"🔍 <b>Группы под наблюдением</b>",
             f"Telegram (без вступления): {active(tg, False)} — {tg.name}",
             f"Facebook: {active(fb, True)} — {fb.name}",
             "Плюс все Telegram-группы, где состоит аккаунт для чтения."]
    if recent:
        lines += ["", "Последние найденные:"] + [f"• {esc(r)}" for r in recent[:15]]
    return "\n".join(lines)
