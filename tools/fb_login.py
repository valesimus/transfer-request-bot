"""Вход в Facebook для чтения групп. Запускается на компьютере, где есть экран.

    python tools/fb_login.py          # или двойной щелчок по «Войти в Facebook.bat»

Откроется окно браузера с Facebook — это тот же браузерный профиль, которым потом пользуется бот
(data/fb_profile), поэтому Facebook будет видеть одно и то же «устройство». Войдите как обычно
(логин, пароль, код из SMS) — больше ничего нажимать не нужно: как только вход выполнен, окно закроется само.
Бот подхватит вход сам, перезапуск не нужен.

Советы, чтобы Facebook реже просил войти заново:
- запускайте бота на этом же компьютере и в той же сети;
- используйте свой обычный аккаунт, который состоит в нужных группах, а не новый.
"""
import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

try:
    from playwright.async_api import async_playwright
except Exception as e:  # чаще всего: не установлен браузер или путь к проекту слишком длинный
    print(f"❌ Playwright не загрузился: {e}")
    print("Запустите «Установить.bat». Если в ошибке «DLL load failed» и «слишком большую длину» — "
          "перенесите проект в короткий путь (например C:\\transfers).")
    raise SystemExit(1)

from app.config import load_config                                          # noqa: E402
from app.lock import refuse_if_bot_running                                  # noqa: E402
from app.sources.fb_browser import STATE_FILE, first_page, logged_in, open_context   # noqa: E402

WAIT_MINUTES = 15


async def main() -> int:
    if refuse_if_bot_running():
        return 1
    cfg = load_config()
    async with async_playwright() as pw:
        ctx = await open_context(pw, cfg, show=True, headless=False)
        page = await first_page(ctx)
        await page.goto("https://www.facebook.com/")
        print("Окно Facebook открыто. Войдите в аккаунт — окно закроется само.")
        for _ in range(WAIT_MINUTES * 60 // 2):
            if page.is_closed():
                break
            if await logged_in(ctx) and "checkpoint" not in page.url and "login" not in page.url:
                await page.wait_for_timeout(4000)   # дать Facebook дописать все cookies
                await ctx.storage_state(path=str(STATE_FILE))
                print("✅ Вход выполнен и сохранён. Можно запускать бота.")
                await ctx.close()
                return 0
            await asyncio.sleep(2)
        print("❌ Вход не выполнен (окно закрыто или прошло 15 минут). Запустите ещё раз.")
        await ctx.close()
        return 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
