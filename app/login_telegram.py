"""Первый вход в Telegram-аккаунт бренда. Запускается один раз:
docker compose run --rm app python -m app.login_telegram
"""
import asyncio

from dotenv import load_dotenv
from telethon import TelegramClient

from .config import data_dir, env


async def main():
    from .lock import refuse_if_bot_running
    if refuse_if_bot_running():
        return
    load_dotenv()
    client = TelegramClient(str(data_dir() / "brand"), int(env("TG_API_ID", "0")), env("TG_API_HASH", ""))
    await client.start()  # спросит номер телефона, код из Telegram и пароль 2FA, если есть
    me = await client.get_me()
    print(f"\nГотово: вошли как {me.first_name} (@{me.username}). Сессия сохранена в data/brand.session")
    print("\nГруппы, в которых состоит аккаунт:")
    async for d in client.iter_dialogs():
        if d.is_group:
            print(f"  {d.id}\t{d.name}")
    await client.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
