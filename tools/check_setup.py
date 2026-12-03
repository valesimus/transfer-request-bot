"""Проверка настроек перед запуском — ничего и никому не отправляет.

    python -m tools.check_setup
    python -m tools.check_setup --no-net     # только файлы, без обращений в интернет

Смотрите на ✅/⚠️/❌ и подсказки под ними. ❌ нужно исправить до запуска `python -m app`.
"""
from __future__ import annotations

import asyncio
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

from ._env import read_env

ROOT = Path(__file__).resolve().parent.parent
REQUIRED_ENV = ("BOT_TOKEN", "TG_API_ID", "TG_API_HASH")


class Report:
    def __init__(self) -> None:
        self.errors = 0
        self.warnings = 0

    def ok(self, text: str) -> None:
        print(f"✅ {text}")

    def warn(self, text: str, hint: str = "") -> None:
        self.warnings += 1
        print(f"⚠️  {text}" + (f"\n    {hint}" if hint else ""))

    def bad(self, text: str, hint: str = "") -> None:
        self.errors += 1
        print(f"❌ {text}" + (f"\n    {hint}" if hint else ""))


def check_env(rep: Report, env: dict[str, str]) -> None:
    print("\n— .env")
    if not (ROOT / ".env").exists():
        rep.bad("нет файла .env", "скопируйте .env.example в .env и заполните")
        return
    missing = [k for k in REQUIRED_ENV if not env.get(k)]
    if missing:
        rep.bad(f"в .env пусто: {', '.join(missing)}")
    else:
        rep.ok("BOT_TOKEN, TG_API_ID, TG_API_HASH заполнены")


def check_config(rep: Report, env: dict[str, str]) -> dict:
    print("\n— config.yaml")
    path = ROOT / "config.yaml"
    if not path.exists():
        rep.bad("нет файла config.yaml", "скопируйте config.example.yaml в config.yaml")
        return {}
    import yaml
    try:
        cfg = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as e:
        rep.bad(f"config.yaml не разбирается: {e}")
        return {}
    rep.ok("config.yaml разобран")

    try:
        from zoneinfo import ZoneInfo
        ZoneInfo(cfg.get("timezone", "UTC"))
        rep.ok(f"часовой пояс: {cfg.get('timezone', 'UTC')}")
    except Exception:
        rep.bad(f"неизвестный часовой пояс: {cfg.get('timezone')!r}", "например Europe/Podgorica")

    admins = cfg.get("admins") or []
    if not admins or admins == [123456789]:
        rep.bad("admins не заполнен", "напишите боту /ids и впишите свой user_id в config.yaml → admins")
    else:
        rep.ok(f"администраторы: {', '.join(map(str, admins))}")

    rep.ok(f"городов и маршрутов: {len(cfg.get('routes') or [])}")
    if not (cfg.get("filters") or {}).get("keywords"):
        rep.warn("filters.keywords пустой", "заявки будут находиться только с работающей нейросетью")

    providers = (cfg.get("llm") or {}).get("providers") or []
    usable = [p.get("name", "?") for p in providers if p.get("enabled") is not False
              and (not p.get("api_key_env") or p.get("key_optional") or env.get(p["api_key_env"]))]
    if usable:
        rep.ok(f"нейросети, которые будут опрашиваться: {', '.join(usable)}")
    else:
        rep.warn("ни одной нейросети", "заявки будут искаться только по filters.keywords")
    return cfg


def check_facebook(rep: Report, cfg: dict) -> None:
    fb = cfg.get("facebook") or {}
    print("\n— Facebook")
    if not fb.get("enabled"):
        print("    выключен (facebook.enabled: false)")
        return
    state = ROOT / "data" / "fb_state.json"
    if not state.exists():
        rep.warn("нет входа в Facebook (data/fb_state.json)", "двойной щелчок по «Войти в Facebook.bat»")
    else:
        try:
            cookies = json.loads(state.read_text(encoding="utf-8")).get("cookies", [])
            if any(c.get("name") == "c_user" for c in cookies):
                rep.ok("вход в Facebook сохранён")
            else:
                rep.warn("в data/fb_state.json нет входа в аккаунт", "войдите заново: «Войти в Facebook.bat»")
        except Exception as e:
            rep.warn(f"data/fb_state.json не читается: {e}")
    groups = list(fb.get("groups") or [])
    gfile = ROOT / (fb.get("groups_file") or "fb_groups.txt")
    if gfile.is_file():
        groups += [l.split("#")[0].strip() for l in gfile.read_text(encoding="utf-8").splitlines()
                   if l.split("#")[0].strip()]
    if groups:
        rep.ok(f"Facebook-групп в списке: {len(groups)}")
    else:
        rep.warn("список Facebook-групп пуст", "будет читаться только общая лента групп аккаунта; "
                                                 "ссылки на группы — в fb_groups.txt")


def check_telegram(rep: Report, env: dict[str, str], net: bool) -> None:
    print("\n— Telegram")
    if not net:
        print("    проверка через интернет пропущена (--no-net)")
        return
    token = env.get("BOT_TOKEN")
    if token:
        try:
            req = urllib.request.Request(f"https://api.telegram.org/bot{token}/getMe",
                                         headers={"User-Agent": "transfer-bot/1.0"})
            with urllib.request.urlopen(req, timeout=15) as r:
                me = json.loads(r.read())["result"]
            rep.ok(f"бот на связи: @{me.get('username')}")
        except urllib.error.HTTPError as e:
            rep.bad(f"Telegram отклонил токен бота: HTTP {e.code}", "возьмите актуальный токен у @BotFather")
        except OSError as e:
            rep.warn(f"нет связи с api.telegram.org: {e}")
    from app.lock import bot_running
    if bot_running():
        rep.ok("бот сейчас запущен — проверку входа в Telegram пропускаю, чтобы не мешать ему")
        return
    if env.get("TG_API_ID") and env.get("TG_API_HASH"):
        try:
            authorized = asyncio.run(_reader_authorized(int(env["TG_API_ID"]), env["TG_API_HASH"]))
        except Exception as e:
            rep.warn(f"не удалось проверить аккаунт для чтения групп: {e}")
        else:
            if authorized:
                rep.ok("аккаунт для чтения Telegram-групп авторизован")
            else:
                rep.bad("аккаунт для чтения Telegram-групп не авторизован",
                        "двойной щелчок по «Войти в Telegram.bat» (или python -m app.login_telegram)")


async def _reader_authorized(api_id: int, api_hash: str) -> bool:
    from telethon import TelegramClient
    client = TelegramClient(str(ROOT / "data" / "brand"), api_id, api_hash)
    await client.connect()
    try:
        return await client.is_user_authorized()
    finally:
        await client.disconnect()


def main() -> int:
    net = "--no-net" not in sys.argv
    print("Проверка настроек бота заявок")
    if sys.version_info < (3, 11):
        print(f"❌ нужен Python 3.11 или новее, а запущен {sys.version.split()[0]}")
        return 1
    env = read_env(ROOT / ".env")
    rep = Report()
    check_env(rep, env)
    cfg = check_config(rep, env)
    check_facebook(rep, cfg)
    check_telegram(rep, env, net)
    print(f"\nИтог: ошибок {rep.errors}, предупреждений {rep.warnings}")
    if rep.errors:
        print("Исправьте ❌ и запустите проверку снова: python -m tools.check_setup")
        return 1
    print("Можно запускать: «Запустить бота.bat» или python -m app")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
