"""Запуск всей системы: python -m app"""
from __future__ import annotations

import asyncio
import logging

from .bot import DriverBot
from .config import data_dir, env, load_config
from .core import Core
from .db import DB
from .llm import LLM

log = logging.getLogger("main")


async def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("aiogram.event").setLevel(logging.WARNING)
    cfg = load_config()
    data = data_dir()
    from .lock import InstanceLock
    lock = InstanceLock()
    if not lock.acquire():
        raise SystemExit("Бот уже запущен в другом окне — второй экземпляр не нужен.")

    db = DB(str(data / "transfers.db"))
    await db.open()
    llm = LLM(cfg)
    if not llm.enabled:
        log.warning("нейросети не настроены — фильтр работает только по ключевым словам")
    core = Core(cfg, db, llm)

    from .leads_page import LeadsPage
    tasks = [LeadsPage(core).run()]     # страница заявок в браузере — работает всегда, без бота
    token = env("BOT_TOKEN")
    if token:                            # необязательно: рассылка водителям в Telegram через своего бота
        core.bot = DriverBot(core, token)
        tasks.append(core.bot.run())

    if cfg.get("telegram.enabled", True):
        api_id, api_hash = env("TG_API_ID"), env("TG_API_HASH")
        if not api_id or not api_hash or (data / "tg_skip").exists():
            log.warning("Telegram-группы не читаются: не указаны TG_API_ID/TG_API_HASH.")
        else:
            from .sources.telegram_user import TelegramUserbot
            tg = TelegramUserbot(core, int(api_id), api_hash, str(data / "brand"))
            try:
                await tg.start()
            except Exception as e:
                log.warning("Telegram-группы не читаются: %s", e)
                log.warning("Войдите один раз: python -m app.login_telegram (или «Войти в Telegram.bat»)")
            else:
                tasks.append(tg.run())
                from .discovery import Discovery
                core.discovery = tg.discovery = Discovery(core, tg.client)
                tasks.append(core.discovery.run())

    if cfg.get("whatsapp.enabled", False):
        from .sources.whatsapp import WhatsApp
        from .web import WebServer
        tasks.append(WebServer(core, WhatsApp(core)).run())

    if cfg.get("facebook.enabled", False) and not (data / "fb_skip").exists():
        from .sources.facebook import FacebookGroups
        core.fb = FacebookGroups(core, data / "fb_state.json")
        tasks.append(core.fb.run())

    tasks.append(core.maintenance())
    receivers = await db.receivers()
    log.info("система запущена; водителей, получающих заявки: %s", len(receivers))
    await asyncio.gather(*tasks)


if __name__ == "__main__":
    asyncio.run(main())
