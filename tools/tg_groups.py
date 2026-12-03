"""Список групп Telegram-аккаунта бренда — для config.yaml → telegram.groups.

    python -m tools.tg_groups          # таблица групп
    python -m tools.tg_groups --yaml   # готовый фрагмент для config.yaml

Аккаунт должен быть уже авторизован: python -m app.login_telegram
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

from dotenv import load_dotenv
from telethon import TelegramClient

from app.config import data_dir, env
from app.lock import refuse_if_bot_running

ROOT = Path(__file__).resolve().parent.parent


def current_config() -> tuple[set[str], str | None]:
    """Что уже указано в config.yaml: список групп и чат группы водителей."""
    path = ROOT / "config.yaml"
    if not path.exists():
        return set(), None
    try:
        import yaml
        cfg = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except Exception:
        return set(), None
    only = {str(g).lower().lstrip("@") for g in (cfg.get("telegram") or {}).get("groups", [])}
    return only, str((cfg.get("drivers_group") or {}).get("chat_id") or "")


async def main() -> int:
    if refuse_if_bot_running():
        return 1
    load_dotenv(ROOT / ".env")
    api_id, api_hash = env("TG_API_ID"), env("TG_API_HASH")
    if not api_id or not api_hash:
        print("Нет TG_API_ID/TG_API_HASH в .env — возьмите их на https://my.telegram.org")
        return 1

    client = TelegramClient(str(data_dir() / "brand"), int(api_id), api_hash)
    await client.connect()
    if not await client.is_user_authorized():
        print("Аккаунт бренда не авторизован. Сначала выполните: python -m app.login_telegram")
        await client.disconnect()
        return 1
    me = await client.get_me()
    print(f"Аккаунт: {me.first_name} (@{me.username or '-'}, id {me.id})\n")

    only, drivers_chat = current_config()
    groups = []
    async for d in client.iter_dialogs():
        if d.is_group:
            entity = d.entity
            groups.append({
                "id": d.id,
                "username": getattr(entity, "username", None),
                "title": d.name,
                "members": getattr(entity, "participants_count", None),
            })
    groups.sort(key=lambda g: -(g["members"] or 0))

    if not groups:
        print("Групп нет. Вступите аккаунтом бренда в группы, где ищут трансферы.")
        await client.disconnect()
        return 0

    print(f"Групп найдено: {len(groups)}\n")
    print(f"{'id':>16}  {'участники':>9}  название")
    for g in groups:
        mark = ""
        if str(g["id"]) == drivers_chat:
            mark = "  ← группа водителей (не отслеживается)"
        elif not only:
            mark = "  ← отслеживается (в config telegram.groups пусто = все)"
        elif str(g["id"]).lower() in only or (g["username"] or "").lower() in only:
            mark = "  ← отслеживается"
        members = g["members"] if g["members"] is not None else "?"
        print(f"{g['id']:>16}  {members:>9}  {g['title']}{mark}")

    if "--yaml" in sys.argv:
        print("\nФрагмент config.yaml (скопируйте вместо текущего telegram:):\n")
        print("telegram:")
        print("  enabled: true")
        print("  groups:            # пусто = все группы аккаунта; ниже — отслеживать только эти")
        print("    - " + "\n    - ".join(str(g["id"]) for g in groups if str(g["id"]) != drivers_chat))
        print("  ignore_groups: []")

    await client.disconnect()
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
