"""Браузер для Facebook: один постоянный профиль, как у обычного человека.

Почему так (опыт github.com/liubimba/groupwatch): Facebook реже подозревает автоматизацию, когда видит
одно и то же «устройство» — тот же профиль браузера с теми же cookies, кэшем и настройками, — а не новый
пустой браузер при каждом запуске. Поэтому:
- профиль хранится в data/fb_profile, вход выполняется в нём один раз («Войти в Facebook.bat»);
- браузер обычный (не «невидимый» headless — его Facebook распознаёт по подписи HeadlessChrome),
  но окно вынесено за край экрана, чтобы не мешать. facebook.show_browser: true — показать окно;
- подпись браузера (User-Agent) не подменяется: она совпадает с настоящей версией Chromium.
"""
from __future__ import annotations

import json
import os
import sys

from ..config import data_dir

PROFILE_DIR = data_dir() / "fb_profile"
STATE_FILE = data_dir() / "fb_state.json"   # копия входа (для проверки настроек и переноса на другой компьютер)


def has_login() -> bool:
    """Вход выполнялся: «Войти в Facebook.bat» сохраняет копию сессии (сама папка профиля появляется и без входа)."""
    return STATE_FILE.exists()


def use_headless(cfg) -> bool:
    value = cfg.get("facebook.headless")
    if isinstance(value, bool):
        return value
    # на сервере без экрана (Linux без DISPLAY) окно открыть негде — только тогда «невидимый» режим
    return sys.platform != "win32" and sys.platform != "darwin" and not os.environ.get("DISPLAY")


def launch_args(show: bool) -> list[str]:
    args = ["--disable-blink-features=AutomationControlled",
            # окно за краем экрана Chromium считает «спрятанным» и притормаживает — отключаем это
            "--disable-backgrounding-occluded-windows", "--disable-renderer-backgrounding",
            "--disable-background-timer-throttling"]
    if not show:
        args += ["--window-position=-32000,-32000"]
    return args


async def logged_in(ctx) -> bool:
    return any(c["name"] == "c_user" for c in await ctx.cookies("https://www.facebook.com"))


async def open_context(pw, cfg, show: bool | None = None, headless: bool | None = None):
    """Постоянный профиль Facebook. Если в нём ещё нет входа, но есть fb_state.json — переносим вход оттуда."""
    show = bool(cfg.get("facebook.show_browser", False)) if show is None else show
    headless = use_headless(cfg) if headless is None else headless
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    ctx = await pw.chromium.launch_persistent_context(
        str(PROFILE_DIR), headless=headless, args=launch_args(show),
        locale=cfg.get("facebook.locale", "ru-RU"), timezone_id=cfg.get("timezone", "UTC"),
        viewport={"width": 1366, "height": 850},
        **({"user_agent": cfg.get("facebook.user_agent")} if cfg.get("facebook.user_agent") else {}),
    )
    if not await logged_in(ctx) and STATE_FILE.exists():
        try:
            cookies = json.loads(STATE_FILE.read_text(encoding="utf-8")).get("cookies", [])
            if cookies:
                await ctx.add_cookies(cookies)
        except Exception:
            pass
    return ctx


async def first_page(ctx):
    return ctx.pages[0] if ctx.pages else await ctx.new_page()
