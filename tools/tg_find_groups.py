"""Большой разовый поиск Telegram-групп и чатов Черногории — в основном по-русски.

    python -m tools.tg_find_groups              # все ~215 запросов (20–35 минут), новые группы → tg_groups.txt
    python -m tools.tg_find_groups --fresh      # начать заново, а не продолжать с места остановки
    python -m tools.tg_find_groups --join --max 3   # вступить в 3 найденные группы (обычно не нужно)

Бот и сам ищет группы понемногу каждый день (раздел discovery в config.yaml) — этот скрипт нужен, чтобы
сразу получить большой список. Открытые группы бот читает без вступления. Закрытые (без @имени)
записываются в tg_groups_private.txt — в них нужно вступить вручную, по 3–5 в день.

Если Telegram попросит паузу, прогресс сохранится — запустите скрипт ещё раз позже.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import random
import sys
from pathlib import Path

from dotenv import load_dotenv
from telethon import TelegramClient, errors
from telethon.tl.functions.channels import JoinChannelRequest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import data_dir, env, load_config      # noqa: E402
from app.discovery import append_tg, tg_search         # noqa: E402
from app.lock import refuse_if_bot_running           # noqa: E402
from app.montenegro import tg_queries                  # noqa: E402

STATE = data_dir() / "tg_discover.json"
PRIVATE = ROOT / "tg_groups_private.txt"


async def main() -> int:
    parser = argparse.ArgumentParser(description="Поиск Telegram-групп Черногории (в основном по-русски)")
    parser.add_argument("--fresh", action="store_true", help="начать поиск заново")
    parser.add_argument("--join", action="store_true", help="вступить в найденные группы (осторожно)")
    parser.add_argument("--max", type=int, default=3, help="сколько групп взять в --join (максимум 10)")
    args = parser.parse_args()
    if refuse_if_bot_running():
        return 1

    load_dotenv(ROOT / ".env")
    cfg = load_config()
    out = ROOT / cfg.get("telegram.watch_file", "tg_groups.txt")
    api_id, api_hash = env("TG_API_ID"), env("TG_API_HASH")
    if not api_id or not api_hash:
        print("Нет TG_API_ID/TG_API_HASH в .env")
        return 1
    client = TelegramClient(str(data_dir() / "brand"), int(api_id), api_hash)
    await client.connect()
    if not await client.is_user_authorized():
        print("Аккаунт не авторизован. Сначала: «Войти в Telegram.bat»")
        await client.disconnect()
        return 1

    state = {"done": [], "groups": {}}
    if STATE.exists() and not args.fresh:
        state = json.loads(STATE.read_text(encoding="utf-8"))
    all_q = tg_queries()
    queries = [q for q in all_q if q not in state["done"]]
    print(f"Запросов: {len(all_q)}, осталось: {len(queries)}")

    def progress(q, new, total):
        print(f"  «{q}»: +{new}, за этот запуск {total}")

    try:
        found, done, stopped = await tg_search(client, queries, progress=progress)
        state["done"] += done
        state["groups"].update(found)
        STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")

        groups = sorted(state["groups"].values(), key=lambda g: -(g["members"] or 0))
        added = append_tg(out, [g for g in groups if g["username"]], "найдено поиском tg_find_groups")
        private = [g for g in groups if not g["username"]]
        if private:
            PRIVATE.write_text("# Закрытые Telegram-группы Черногории (без @имени). Бот прочитает их, только если\n"
                               "# аккаунт для чтения вступит в группу. Вступайте вручную, по 3–5 в день.\n\n"
                               + "".join(f"{g['title'][:70]} · {g['members'] or '?'} уч. · id {g['id']}\n"
                                         for g in private), encoding="utf-8")
        print(f"\n{'⏸ ' + stopped + '. Запустите позже — продолжу.' if stopped else '✅ Поиск закончен.'}")
        print(f"Всего найдено групп: {len(groups)}, новых в {out.name}: {len(added)}, закрытых: {len(private)}"
              + (f" (список: {PRIVATE.name})" if private else ""))

        if args.join:
            mine = {d.id for d in await client.get_dialogs() if d.is_group}
            todo = [g for g in groups if g["username"] and int(g["id"]) not in mine][:min(args.max, 10)]
            for i, g in enumerate(todo):
                try:
                    await client(JoinChannelRequest(g["username"]))
                    print(f"  ✅ вступил: {g['title']}")
                except errors.FloodWaitError as e:
                    print(f"⏳ Telegram просит подождать {e.seconds} с — останавливаюсь")
                    break
                except errors.RPCError as e:
                    print(f"  ❌ {g['title']}: {e}")
                if i < len(todo) - 1:
                    await asyncio.sleep(random.uniform(25, 70))
    finally:
        await client.disconnect()
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
