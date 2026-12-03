"""Большой разовый поиск Facebook-групп Черногории на всех языках — через ваш вход в Facebook.

    python -m tools.fb_find_groups            # все ~370 запросов на 12 языках (4–5 часов, можно прерывать), открытые → fb_groups.txt
    python -m tools.fb_find_groups --quick    # без сочетаний «город + тема» (~155 запросов, около 2 часов)
    python -m tools.fb_find_groups --fresh    # начать заново, а не продолжать с места остановки
    python -m tools.fb_find_groups --show     # показывать окно браузера

Бот и сам ищет группы понемногу каждый день (раздел discovery в config.yaml) — этот скрипт нужен, чтобы
сразу получить большой список. Нужен data/fb_state.json («Войти в Facebook.bat»).
Открытые группы бот читает без вступления; закрытые записываются в fb_groups_private.txt — в них нужно вступить.

Между запросами пауза 20–40 секунд. Если Facebook покажет предупреждение, прогресс сохранится —
запустите позже, скрипт продолжит.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import data_dir, load_config                         # noqa: E402
from app.discovery import append_fb                                  # noqa: E402
from app.lock import refuse_if_bot_running                           # noqa: E402
from app.montenegro import fb_queries                                # noqa: E402
from app.sources.fb_browser import first_page, has_login, open_context  # noqa: E402
from app.sources.fb_search import SearchStopped, search_groups       # noqa: E402

STATE_FILE = data_dir() / "fb_discover.json"
FB_STATE = data_dir() / "fb_state.json"
PRIVATE = ROOT / "fb_groups_private.txt"


async def main() -> int:
    parser = argparse.ArgumentParser(description="Поиск Facebook-групп Черногории на всех языках")
    parser.add_argument("--fresh", action="store_true", help="начать заново")
    parser.add_argument("--quick", action="store_true", help="только основные запросы")
    parser.add_argument("--show", action="store_true", help="показывать окно браузера")
    parser.add_argument("--add", action="store_true", help="(оставлено для совместимости — добавляет всегда)")
    args = parser.parse_args()
    if refuse_if_bot_running():
        return 1
    if not has_login():
        print("Нет входа в Facebook. Сначала двойной щелчок по «Войти в Facebook.bat».")
        return 1
    cfg = load_config()
    out = ROOT / cfg.get("facebook.groups_file", "fb_groups.txt")
    state = {"done": [], "groups": {}}
    if STATE_FILE.exists() and not args.fresh:
        state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    queries = [q for q in fb_queries(extended=not args.quick) if q not in state["done"]]
    print(f"Запросов осталось: {len(queries)}. Между запросами пауза 20–40 с.")

    from playwright.async_api import async_playwright
    captured: list[str] = []
    stopped = None
    async with async_playwright() as pw:
        ctx = await open_context(pw, cfg, show=args.show)   # тот же профиль, что у бота
        page = await first_page(ctx)

        async def grab(resp):
            if "/api/graphql" in resp.url:
                try:
                    captured.append(await resp.text())
                except Exception:
                    pass
        page.on("response", lambda r: asyncio.ensure_future(grab(r)))
        try:
            for i, q in enumerate(queries, 1):
                try:
                    found = await search_groups(page, q, captured)
                except SearchStopped as e:
                    stopped = str(e)
                    break
                except Exception as e:
                    print(f"  «{q}»: ошибка {e!r}")
                    found = {}
                new = sum(1 for k in found if k not in state["groups"])
                state["groups"].update(found)
                state["done"].append(q)
                STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
                print(f"  [{i}/{len(queries)}] «{q}»: +{new}, всего {len(state['groups'])}")
                await asyncio.sleep(random.uniform(20, 40))
            await ctx.storage_state(path=str(FB_STATE))
        finally:
            await ctx.close()

    groups = sorted(state["groups"].values(), key=lambda g: -(g.get("members") or 0))
    added = append_fb(out, groups, "найдено поиском fb_find_groups")
    private = [g for g in groups if g.get("privacy") == "private"]
    if private:
        PRIVATE.write_text("# Закрытые Facebook-группы Черногории. Вступите в Facebook, потом перенесите ссылку "
                           "в fb_groups.txt.\n\n" + "".join(f"{g['url']:<60} # {g['name'][:60]} · "
                                                          f"{g.get('members') or '?'} уч.\n" for g in private),
                           encoding="utf-8")
    print(f"\n{'⏸ ' + stopped + '. Запустите позже — продолжу.' if stopped else '✅ Поиск закончен.'}")
    print(f"Найдено групп: {len(groups)}, новых открытых в {out.name}: {len(added)}, закрытых: {len(private)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
