"""Мастер первого запуска (вызывается из СТАРТ.bat): спрашивает недостающее и открывает окна входа.
Telegram: вход в аккаунт-читатель; Facebook: окно браузера. Всё, что уже сделано, пропускается.
"""
from __future__ import annotations

import asyncio
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv, set_key   # noqa: E402

ENV_FILE = ROOT / ".env"

HELP = {
    "TG_API_ID": ("Telegram API ID (число).\n"
                  "   Откройте https://my.telegram.org → войдите по номеру → API development tools →\n"
                  "   создайте приложение (любое название) → скопируйте api_id."),
    "TG_API_HASH": "Telegram API hash (там же, на странице my.telegram.org, строка api_hash).",
}
CHECK = {
    "TG_API_ID": lambda v: v.isdigit(),
    "TG_API_HASH": lambda v: re.fullmatch(r"[0-9a-fA-F]{32}", v) is not None,
}


def step_env() -> bool:
    """Ключи Telegram нужны только для чтения Telegram-групп. Enter — пропустить (останется Facebook)."""
    import os
    from app.config import data_dir
    ENV_FILE.touch(exist_ok=True)
    load_dotenv(ENV_FILE, override=True)
    skip = data_dir() / "tg_skip"
    if skip.exists():
        return False
    for name in ("TG_API_ID", "TG_API_HASH"):
        if os.getenv(name):
            continue
        print(f"\n▶ Нужно для чтения Telegram-групп: {name}\n   {HELP[name]}\n   (Enter без ввода — не читать Telegram)")
        while True:
            value = input("   Вставьте значение и нажмите Enter: ").strip().strip("'\"")
            if not value:
                skip.write_text("1")
                print("   Telegram отключён. Чтобы включить позже — удалите файл data\\tg_skip.")
                return False
            if CHECK[name](value):
                break
            print("   Похоже на ошибку, проверьте и вставьте ещё раз.")
        set_key(str(ENV_FILE), name, value, quote_mode="never")
        os.environ[name] = value
    return True


async def step_telegram() -> None:
    import os
    from telethon import TelegramClient
    from app.config import data_dir
    client = TelegramClient(str(data_dir() / "brand"), int(os.environ["TG_API_ID"]), os.environ["TG_API_HASH"])
    await client.connect()
    try:
        if await client.is_user_authorized():
            print("✅ Telegram: вход уже выполнен.")
            return
        print("\n▶ Вход в Telegram-аккаунт, который будет читать группы (лучше отдельный номер).\n"
              "   Введите номер телефона с кодом страны (+382…), затем код, который придёт в Telegram.")
        await client.start()
        me = await client.get_me()
        print(f"✅ Telegram: вошли как {me.first_name}.")
    finally:
        await client.disconnect()


async def fb_login_safe() -> int:
    """Открывает окно входа в Facebook; если браузер не установлен — доустанавливает; ошибки показывает словами."""
    import subprocess
    for attempt in (1, 2):
        try:
            from tools.fb_login import main as fb_login
            return await fb_login()
        except SystemExit as e:
            print(f"❌ Окно Facebook не открылось (код {e.code}). Текст ошибки выше.")
            return 1
        except Exception as e:
            if attempt == 1 and "xecutable doesn't exist" in str(e):
                print("Браузер для Facebook не установлен — ставлю (1–2 минуты)...")
                subprocess.run([sys.executable, "-m", "playwright", "install", "chromium"])
                continue
            print(f"❌ Окно Facebook не открылось: {str(e).splitlines()[0] if str(e) else type(e).__name__}")
            if "DLL" in str(e) or "длин" in str(e):
                print("   Путь к папке слишком длинный — перенесите папку в C:\\transfers и запустите СТАРТ.bat оттуда.")
            return 1
    return 1


async def step_facebook() -> None:
    from app.config import data_dir, load_config
    from app.sources.fb_browser import has_login
    cfg = load_config()
    if not cfg.get("facebook.enabled", False):
        return
    skip = data_dir() / "fb_skip"
    if has_login():
        print("✅ Facebook: вход уже выполнен.")
        return
    if skip.exists():
        return
    print("\n▶ Facebook: сейчас откроется окно браузера. Войдите в свой аккаунт — окно закроется само.")
    answer = input("   Enter — открыть окно, «n» — не использовать Facebook: ").strip().lower()
    if answer == "n":
        skip.write_text("1")
        print("   Facebook отключён. Чтобы включить позже — удалите файл data\\fb_skip.")
        return
    if await fb_login_safe() != 0:
        print("⚠ Facebook не подключён — бот будет работать только с Telegram. "
              "При следующем запуске окно откроется снова.")


async def main() -> int:
    from app.lock import refuse_if_bot_running
    if refuse_if_bot_running():
        return 1
    if step_env():
        await step_telegram()
    await step_facebook()
    print("\n✅ Всё готово. Сейчас откроется страница с заявками (ссылки на посты и авторов).")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(asyncio.run(main()))
    except (KeyboardInterrupt, EOFError):
        raise SystemExit(1)
