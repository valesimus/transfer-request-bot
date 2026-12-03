"""Проверка Facebook-модуля на настоящем Chromium, но без похода в Facebook.

    python -m tools.fb_selftest

Поднимает у вас на компьютере поддельную страницу группы: один пост встроен в страницу (как
Facebook отдаёт свежие посты при первой загрузке), второй приходит ответом /api/graphql при
прокрутке, третий виден только в вёрстке. Модуль должен найти первые два по данным и не
перепутать их с комментарием. Ничего не отправляет и никуда не логинится.
"""
from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from types import SimpleNamespace

from aiohttp import web

ROOT = Path(__file__).resolve().parent.parent
NOW = int(time.time())


def story(post_id: str, text: str) -> dict:
    return {
        "__typename": "Story", "post_id": post_id,
        "comet_sections": {
            "content": {"story": {"message": {"text": text}}},
            "context_layout": {"story": {"comet_sections": {
                "actor_photo": {"story": {"actors": [{"__typename": "User", "id": "42", "name": "Анна"}]}},
                "metadata": [{"story": {"creation_time": NOW - 600,
                                        "url": f"https://www.facebook.com/groups/budva.transfer/posts/{post_id}/"}}],
            }}},
            "feedback": {"comment_list_renderer": {"comments": [{"body": {"text": "Отвезу, пишите в личку"}}]}},
        },
        "to": {"__typename": "Group", "id": "111", "name": "Трансферы Будва"},
    }


EMBEDDED = {"require": [["ScheduledServerJS", "handle", None, [{"__bbox": {"result": {"data": {
    "node": {"group_feed": {"edges": [{"node": story("1001", "Нужен трансфер Тиват — Будва завтра в 10:00, 2 человека")}]}}}}}}]]]}
GRAPHQL = "for (;;);" + json.dumps({"data": {"node": {"group_feed": {"edges": [
    {"node": story("1002", "Ищу такси из аэропорта Подгорица в Котор в пятницу")}]}}}}, ensure_ascii=False)

PAGE = f"""<!doctype html><html><head><meta charset="utf-8"><title>Трансферы Будва | Facebook</title>
<script type="application/json" data-sjs>{json.dumps(EMBEDDED, ensure_ascii=False)}</script></head>
<body style="height:6000px"><div role="feed"><div><a href="https://www.facebook.com/groups/budva.transfer/posts/1003/">3 ч</a>
<div>Пост, который виден только в вёрстке: нужен трансфер в Ульцинь</div></div></div>
<script>
let asked = false;
window.addEventListener('scroll', () => {{
  if (asked) return; asked = true;
  fetch('/api/graphql/', {{method: 'POST', body: 'fb_api_req_friendly_name=GroupsCometFeedRegularStoriesPaginationQuery'}});
}});
</script></body></html>"""


async def main() -> int:
    try:
        from playwright.async_api import async_playwright
    except Exception as e:
        print(f"❌ Playwright не загрузился: {e}")
        print("Установите: pip install -r requirements.txt && python -m playwright install chromium")
        print("Если в ошибке «DLL load failed» и «слишком большую длину» — путь к проекту слишком длинный "
              "для Windows: перенесите проект в короткий путь (например C:\\transfers) и запускайте оттуда.")
        return 1

    from app.config import Config
    from app.sources.facebook import COLLECT_POSTS_JS, FacebookGroups

    app = web.Application()
    app.router.add_get("/groups/budva.transfer/", lambda r: web.Response(text=PAGE, content_type="text/html"))
    app.router.add_post("/api/graphql/", lambda r: web.Response(text=GRAPHQL, content_type="text/javascript"))
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]

    core = SimpleNamespace(cfg=Config({}), db=None)
    fb = FacebookGroups(core, ROOT / "data" / "fb_state.json")
    try:
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True)
            page = await browser.new_page()
            page.on("response", fb._on_response)
            posts, title = await fb._load(page, f"http://127.0.0.1:{port}/groups/budva.transfer/", scrolls=2)
            dom = await page.evaluate(COLLECT_POSTS_JS)
            version = browser.version
            await browser.close()
    finally:
        await runner.cleanup()

    by_id = {p["id"]: p for p in posts}
    ok = True
    print(f"Chromium {version}, страница «{title}»")
    for pid, how in (("1001", "встроен в страницу"), ("1002", "пришёл через /api/graphql при прокрутке")):
        p = by_id.get(pid)
        if p and p["author_name"] == "Анна" and p["created_at"] and "Отвезу" not in p["text"]:
            print(f"✅ пост {pid} ({how}): «{p['text'][:45]}…», автор {p['author_name']}, "
                  f"группа {p['group_name']}, ссылка {p['url']}")
        else:
            ok = False
            print(f"❌ пост {pid} ({how}) не найден или разобран неверно: {p}")
    if dom:
        print(f"✅ запасной разбор вёрстки тоже работает: постов на странице {len(dom)}")
    else:
        ok = False
        print("❌ запасной разбор вёрстки ничего не нашёл")

    if (ROOT / "data" / "fb_state.json").exists():
        print("✅ сессия Facebook на месте: data/fb_state.json")
    else:
        print("⚠️  нет data/fb_state.json — без него группы не читаются: python tools/fb_login.py")
    print("\nИтог: модуль готов" if ok else "\nИтог: есть ошибки — пришлите этот вывод разработчику")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
