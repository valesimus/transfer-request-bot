"""Facebook-группы через браузер (Playwright) под вашей сохранённой сессией.

Как читаются посты (по порядку, пока что-то не найдётся):
1. JSON, встроенный в первую загрузку страницы, — там самые свежие посты;
2. ответы /api/graphql, которые браузер получает при прокрутке;
3. запасной разбор видимой страницы (если Facebook поменял формат данных).

Как обходятся 100–200 групп:
- общая лента групп (facebook.com/groups/feed/) раз в 10–20 минут — свежие посты сразу из многих групп;
- каждая группа по очереди: активные чаще (от 45 минут), тихие реже (до 6 часов);
- общий лимит страниц в час и паузы между ними, работа только в active_hours.

Официального API для чтения групп нет — это автоматизация браузера, она нарушает правила Facebook
и может привести к ограничениям аккаунта. При предупреждении или отказе по лимиту модуль сам встаёт на паузу.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import random
import time
from collections import Counter, deque
from datetime import datetime
from pathlib import Path

from ..core import esc
from ..montenegro import fb_queries
from .fb_extract import extract_posts, group_key, parse_graphql_body, rate_limit_error
from .fb_search import SearchStopped, search_groups

log = logging.getLogger("facebook")

FEED_URL = "https://www.facebook.com/groups/feed/"

# запасной способ: разбор видимой страницы
COLLECT_POSTS_JS = """
() => {
  const out = [];
  const seen = new Set();
  let nodes = Array.from(document.querySelectorAll('div[role="feed"] > div'));
  if (!nodes.length) nodes = Array.from(document.querySelectorAll('div[role="article"]'));
  for (const n of nodes) {
    if (n.parentElement && n.parentElement.closest('div[role="article"]')) continue;
    const links = Array.from(n.querySelectorAll('a[href]')).map(a => a.href);
    let link = links.find(h => /\\/groups\\/[^/]+\\/(posts|permalink)\\/\\d+/.test(h)) || null;
    let id = null;
    if (link) {
      const m = link.match(/\\/(posts|permalink)\\/(\\d+)/);
      id = m ? m[2] : null;
      link = link.split('?')[0];
    }
    const text = (n.innerText || '').trim();
    if (text.length < 15) continue;
    const key = id || text.slice(0, 200);
    if (seen.has(key)) continue;
    seen.add(key);
    out.push({id, link, text: text.slice(0, 3000)});
  }
  return out;
}
"""

# JSON, который Facebook встраивает в страницу при первой загрузке
EMBEDDED_JSON_JS = """
() => Array.from(document.querySelectorAll('script[type="application/json"]'))
  .map(s => s.textContent || '')
  .filter(t => t.includes('post_id'))
"""

BLOCK_MARKERS = ["temporarily blocked", "временно заблокир", "you can't use this feature", "вы не можете использовать",
                 "we limit how often", "мы ограничиваем частоту", "account has been locked", "аккаунт заблокирован"]
NOT_MEMBER_MARKERS = ["join group", "вступить в группу", "this group is private", "это закрытая группа",
                      "private group", "закрытая группа"]



class FBBlocked(Exception):
    pass


class FBRateLimited(Exception):
    pass


class FBLoggedOut(Exception):
    pass


class FacebookGroups:
    def __init__(self, core, state_path: Path):
        self.core = core
        self.cfg = core.cfg
        self.db = core.db
        self.state_path = state_path
        self.next_feed_at = 0.0
        self.page_times: deque[float] = deque()
        self._caps: dict[int, list[str]] = {}          # ответы GraphQL по вкладкам (id страницы → тела ответов)
        self._pends: dict[int, set[asyncio.Task]] = {}
        self._busy: set[str] = set()                   # группы, которые сейчас читает одна из вкладок
        self._discovering = False
        self.feed_last: dict = {}

    # ================================================================ список групп

    def configured_groups(self) -> dict[str, str]:
        """key → url из config.yaml (facebook.groups) и файла facebook.groups_file."""
        urls = [str(u) for u in self.cfg.get("facebook.groups", [])]
        path = self.cfg.get("facebook.groups_file")
        if path and Path(path).is_file():
            for line in Path(path).read_text(encoding="utf-8").splitlines():
                line = line.split("#")[0].strip()
                if line:
                    urls.append(line)
        groups = {}
        for url in urls:
            key = group_key(url) or (url.strip("/").lower() if "/" not in url.strip("/") else None)
            if key:
                groups[key] = f"https://www.facebook.com/groups/{key}/"
        return groups

    async def sync_groups(self):
        """Новые группы из настроек — в таблицу, первые проверки равномерно размазаны по времени."""
        groups = self.configured_groups()
        lo, _ = self.cfg.get("facebook.group_interval_minutes", [45, 360])
        spread = max(len(groups) / max(self.pages_per_hour(), 1) * 3600, 600)
        now = int(time.time())
        for key, url in groups.items():
            await self.db.execute(
                "INSERT OR IGNORE INTO fb_groups (key, url, interval_min, next_check_at) VALUES (?, ?, ?, ?)",
                (key, url, lo * 2, now + int(random.uniform(0, spread))))
        log.info("Facebook: групп в настройках %s", len(groups))

    async def group_rows(self) -> list[dict]:
        keys = set(self.configured_groups())
        return [g for g in await self.db.all("SELECT * FROM fb_groups") if g["key"] in keys]

    # ================================================================ главный цикл

    def _cap(self, page) -> list[str]:
        return self._caps.setdefault(id(page), [])

    def _pend(self, page) -> set:
        return self._pends.setdefault(id(page), set())

    def tabs(self) -> int:
        """Сколько вкладок читают Facebook одновременно (facebook.parallel_tabs, 1–6)."""
        return max(1, min(6, int(self.cfg.get("facebook.parallel_tabs", 3))))

    def pages_per_hour(self) -> int:
        return int(self.cfg.get("facebook.max_pages_per_hour", 30))

    def _budget_ok(self) -> bool:
        now = time.time()
        while self.page_times and now - self.page_times[0] > 3600:
            self.page_times.popleft()
        return len(self.page_times) < self.pages_per_hour()

    async def _paused(self) -> bool:
        return int(await self.db.kv_get("pause:fb_groups", 0)) > time.time()

    async def run(self):
        while True:
            try:
                await self._run_browser()
            except FBLoggedOut:
                await self._wait_for_new_session()
            except Exception:
                log.exception("Facebook-модуль упал, перезапуск через 5 минут")
                await asyncio.sleep(300)

    async def _wait_for_new_session(self):
        await self.core.notify_admin("📘 Сессия Facebook закончилась (нужен повторный вход). Выполните "
                                     "<code>python tools/fb_login.py</code> — модуль продолжит сам, как только "
                                     "появится новый data/fb_state.json.")
        mtime = self.state_path.stat().st_mtime if self.state_path.exists() else 0
        while not self.state_path.exists() or self.state_path.stat().st_mtime == mtime:
            await asyncio.sleep(300)

    async def _run_browser(self):
        from .fb_browser import first_page, has_login, logged_in, open_context
        if not has_login():
            log.error("нет входа в Facebook — двойной щелчок по «Войти в Facebook.bat»")
            await self.core.notify_admin("📘 Facebook не подключён: нет входа. Двойной щелчок по «Войти в Facebook.bat».")
            while not has_login():
                await asyncio.sleep(300)
            return
        try:
            from playwright.async_api import async_playwright
        except Exception as e:
            log.error("Playwright недоступен: %r", e)
            await self.core.notify_admin(
                "📘 Facebook не подключён: не загружается Playwright.\n"
                "Установите: pip install -r requirements.txt && python -m playwright install chromium\n"
                "Если в ошибке «DLL load failed» и «слишком большую длину» — путь к проекту слишком "
                "длинный для Windows: перенесите его в короткий путь (например C:\\transfers)."
            )
            await asyncio.sleep(3600)
            return

        async with async_playwright() as pw:
            ctx = await open_context(pw, self.cfg)   # постоянный профиль: Facebook видит то же «устройство»
            try:
                if not await logged_in(ctx):
                    raise FBLoggedOut()
                pages = [await first_page(ctx)]
                while len(pages) < self.tabs():
                    pages.append(await ctx.new_page())
                for pg in pages:
                    pg.on("response", lambda resp, pg=pg: self._on_response(pg, resp))
                await self.sync_groups()
                log.info("Facebook: вкладок одновременно %s", len(pages))
                workers = [asyncio.create_task(self._worker(ctx, pg, i)) for i, pg in enumerate(pages)]
                try:
                    await asyncio.gather(*workers)      # любая ошибка (выход из аккаунта и т.п.) останавливает всех
                finally:
                    for w in workers:
                        w.cancel()
                    await asyncio.gather(*workers, return_exceptions=True)
            finally:
                await ctx.close()

    async def _worker(self, ctx, page, index: int):
        """Одна вкладка: берёт следующее дело (лента, поиск групп или очередная группа) и читает его."""
        await asyncio.sleep(index * random.uniform(8, 20))     # вкладки стартуют не разом
        saved_at = time.time()
        while True:
            worked = await self._step(ctx, page)
            if index == 0 and time.time() - saved_at > 600:
                await ctx.storage_state(path=str(self.state_path))
                saved_at = time.time()
            lo, hi = self.cfg.get("facebook.page_pause_seconds", [20, 60])
            await asyncio.sleep(random.uniform(lo, hi) if worked else 30)

    async def _step(self, ctx, page) -> bool:
        """Одно действие: лента групп или следующая по очереди группа. True — страница загружалась."""
        if await self._paused():
            await asyncio.sleep(600)
            return False
        lo, hi = self.cfg.get("facebook.active_hours", [7, 23])
        if not lo <= self.core.now().hour < hi or not self._budget_ok():
            return False
        try:
            if self.cfg.get("facebook.use_feed", True) and time.time() >= self.next_feed_at:
                flo, fhi = self.cfg.get("facebook.feed_every_minutes", [10, 20])
                self.next_feed_at = time.time() + random.uniform(flo, fhi) * 60   # занимаем сразу, чтобы лентой не занялись две вкладки
                await self._scan_feed(page)
                return True
            if not self._discovering and await self._discover_due():
                self._discovering = True
                try:
                    await self._discover(page)
                finally:
                    self._discovering = False
                return True
            group = await self._due_group()
            if group:
                self._busy.add(group["key"])
                try:
                    await self._scan_group(page, group)
                finally:
                    self._busy.discard(group["key"])
                return True
        except FBRateLimited as e:
            await self._on_blocked(f"Facebook отказал по лимиту запросов: {e}",
                                   self.cfg.get("facebook.rate_limit_pause_hours", 6))
        except FBBlocked as e:
            await self._on_blocked(str(e), self.cfg.get("facebook.pause_hours_on_block", 48))
        return False

    # ---------- автопоиск новых групп

    async def _discover_due(self) -> bool:
        per_day = int(self.cfg.get("discovery.facebook_queries_per_day", 40))
        return (self.cfg.get("discovery.enabled", True) and per_day > 0
                and time.time() >= float(await self.db.kv_get("disc:fb_next", 0)))

    async def _discover(self, page):
        """Один запрос в поиске групп Facebook; новые открытые группы про Черногорию — в fb_groups.txt."""
        from ..discovery import append_fb, report_new
        queries = fb_queries()
        cursor = int(await self.db.kv_get("disc:fb_cursor", 0)) % len(queries)
        per_day = int(self.cfg.get("discovery.facebook_queries_per_day", 40))
        self.page_times.append(time.time())
        try:
            found = await search_groups(page, queries[cursor], self._cap(page))
        except SearchStopped as e:
            await self.db.kv_set("disc:fb_next", time.time() + 86400)
            if "войти" in str(e):
                raise FBLoggedOut()
            raise FBBlocked(str(e))
        await self.db.kv_set("disc:fb_cursor", cursor + 1)
        await self.db.kv_set("disc:fb_next", time.time() + 86400 / per_day * random.uniform(0.8, 1.2))
        path = Path(self.cfg.get("facebook.groups_file", "fb_groups.txt"))
        added = append_fb(path, list(found.values()), "найдено автопоиском")
        log.info("автопоиск Facebook «%s»: найдено %s, новых %s", queries[cursor], len(found), len(added))
        if added:
            await self.sync_groups()
            await report_new(self.core, "Facebook",
                             [f"{g['name']} · {g.get('members') or '?'} уч. — {g['url']}" for g in added])

    async def _due_group(self) -> dict | None:
        now = time.time()
        due = [g for g in await self.group_rows() if (g["next_check_at"] or 0) <= now and g["key"] not in self._busy]
        return min(due, key=lambda g: g["next_check_at"] or 0) if due else None

    async def _on_blocked(self, reason: str, hours: float):
        await self.db.kv_set("pause:fb_groups", int(time.time() + hours * 3600))
        await self.core.notify_admin(f"⛔ Facebook: {esc(reason)}. Чтение групп остановлено на {hours:g} ч. "
                                     f"Возобновить раньше: /resume fb")

    # ================================================================ загрузка страницы

    def _on_response(self, page, resp):
        if "/api/graphql" not in resp.url:
            return
        pend = self._pend(page)
        task = asyncio.ensure_future(self._read_response(page, resp))
        pend.add(task)
        task.add_done_callback(pend.discard)

    async def _read_response(self, page, resp):
        try:
            self._cap(page).append(await resp.text())
        except Exception:
            pass  # тело уже недоступно — пропускаем

    async def _check_blocked(self, page):
        url = page.url
        if "/login" in url or "login.php" in url:
            raise FBLoggedOut()
        if "checkpoint" in url:
            raise FBBlocked("checkpoint — Facebook просит подтвердить аккаунт")
        body = await self._body_text(page)
        for marker in BLOCK_MARKERS:
            if marker in body:
                raise FBBlocked(marker)

    @staticmethod
    async def _body_text(page) -> str:
        try:
            return (await page.inner_text("body", timeout=5000)).lower()
        except Exception:
            return ""

    async def _load(self, page, url: str, scrolls: int) -> tuple[list[dict], str]:
        """Открывает страницу и возвращает посты: встроенный JSON + GraphQL, иначе видимая страница."""
        self._cap(page).clear()
        self.page_times.append(time.time())
        await page.goto(url, wait_until="domcontentloaded", timeout=60000)
        await page.wait_for_timeout(random.randint(2500, 5000))
        await self._check_blocked(page)

        payloads = []
        for raw in await page.evaluate(EMBEDDED_JSON_JS):
            try:
                payloads.append(json.loads(raw))
            except json.JSONDecodeError:
                continue
        for _ in range(scrolls):
            await page.mouse.wheel(0, random.randint(700, 1400))
            await page.wait_for_timeout(random.randint(1500, 3500))
        if self._pend(page):
            await asyncio.wait(set(self._pend(page)), timeout=10)
        for body in self._cap(page):
            payloads.extend(parse_graphql_body(body))
        for payload in payloads:
            err = rate_limit_error(payload)
            if err:
                raise FBRateLimited(err)

        posts = extract_posts(payloads)
        if not posts:  # формат данных поменялся — берём то, что видно на странице
            for p in await page.evaluate(COLLECT_POSTS_JS):
                posts.append({"id": p["id"] or hashlib.md5(p["text"][:200].encode()).hexdigest(),
                              "text": p["text"], "url": p["link"], "group_key": group_key(p["link"]),
                              "created_at": None, "dom": True})
        title = (await page.title()).replace(" | Facebook", "").strip()
        return posts, title

    # ================================================================ лента и группы

    async def _known_keys(self) -> set[str] | None:
        """Ключи и id групп из настроек. None — настройки пусты, берём все группы аккаунта."""
        rows = await self.group_rows()
        if not rows:
            return None
        return {g["key"] for g in rows} | {g["group_id"] for g in rows if g["group_id"]}

    async def _scan_feed(self, page):
        posts, _ = await self._load(page, FEED_URL, self.cfg.get("facebook.feed_scrolls", 6))
        allowed = await self._known_keys()
        if allowed is not None:
            posts = [p for p in posts if p.get("group_key") in allowed or p.get("group_id") in allowed]
        first = not await self.db.kv_get("fb:feed_baseline")
        new, leads = await self._process(posts, None, "", first_visit=first)
        await self.db.kv_set("fb:feed_baseline", 1)
        self.feed_last = {"at": time.time(), "posts": len(posts), "new": new, "leads": leads}
        log.info("Facebook лента групп: постов %s, новых %s, заявок %s", len(posts), new, leads)

    async def _scan_group(self, page, g: dict):
        sep = "&" if "?" in g["url"] else "?"
        posts, title = await self._load(page, f"{g['url']}{sep}sorting_setting=CHRONOLOGICAL",
                                        self.cfg.get("facebook.scrolls", 2))
        # пост из этой группы, а не рекомендация из чужой
        ids = Counter(p["group_id"] for p in posts if p.get("group_id"))
        group_id = g["group_id"] or (ids.most_common(1)[0][0] if ids else None)
        if not group_id and g["key"].isdigit():
            group_id = g["key"]
        keys = {g["key"], group_id} - {None}
        own = [p for p in posts
               if not (p.get("group_key") or p.get("group_id")) or p.get("group_key") in keys or p.get("group_id") in keys]
        error = None
        if not own:
            body = await self._body_text(page)
            if any(m in body for m in NOT_MEMBER_MARKERS):
                error = "аккаунт не состоит в группе или группа закрыта"

        new, leads = await self._process(own, g["key"], title, first_visit=not g["last_checked_at"])

        lo, hi = self.cfg.get("facebook.group_interval_minutes", [45, 360])
        interval = g["interval_min"] or lo * 2
        if leads:
            interval = lo
        elif new:
            interval = max(lo, interval * 0.75)
        else:
            interval = min(hi, interval * 1.5)
        if error:
            interval = hi
        now = int(time.time())
        await self.db.execute(
            """UPDATE fb_groups SET group_id=?, title=?, interval_min=?, next_check_at=?, last_checked_at=?,
                   last_new_at=CASE WHEN ? > 0 THEN ? ELSE last_new_at END,
                   checks=checks+1, posts=posts+?, leads=leads+?, last_error=? WHERE key=?""",
            (group_id, title or g["title"], interval, now + int(interval * 60 * random.uniform(0.85, 1.15)), now,
             new, now, new, leads, error, g["key"]))
        log.info("Facebook группа %s: постов %s, новых %s, заявок %s, следующая проверка через %.0f мин%s",
                 g["key"], len(own), new, leads, interval, f" ({error})" if error else "")

    async def _process(self, posts: list[dict], default_key: str | None, title: str, first_visit: bool) -> tuple[int, int]:
        """Новые свежие посты — в общую воронку заявок. Возвращает (новых постов, заявок)."""
        max_age = float(self.cfg.get("facebook.max_post_age_hours", self.cfg.get("leads.collect_hours", 24))) * 3600
        new = leads = 0
        for p in posts:
            if not p.get("text") or not await self.db.mark_seen(f"fbpost:{p['id']}"):
                continue
            created = p.get("created_at")
            if created and time.time() - created > max_age:
                continue
            if not created and first_visit:
                continue  # первый заход: посты без даты считаем старыми, чтобы не завалить заявками
            new += 1
            key = p.get("group_key") or default_key
            chat = f"https://www.facebook.com/groups/{key}/" if key else FEED_URL
            author = dict(channel="fb", ext_id=p.get("author_id"), name=p.get("author_name")) \
                if p.get("author_id") or p.get("author_name") else None
            lead = await self.core.on_source_message(source="fb_group", chat_id=chat,
                                                     chat_title=p.get("group_name") or title, msg_id=p["id"],
                                                     text=p["text"], client=author, link=p.get("url"),
                                                     posted_at=created)
            if lead:
                leads += 1
                if key and key != default_key:  # заявка пришла из ленты — эту группу стоит проверять чаще
                    lo, _ = self.cfg.get("facebook.group_interval_minutes", [45, 360])
                    await self.db.execute("UPDATE fb_groups SET leads=leads+1, interval_min=? WHERE key=? OR group_id=?",
                                          (lo, key, key))
        return new, leads

    # ================================================================ состояние для /fb

    async def status_text(self) -> str:
        rows = await self.group_rows()
        now = time.time()
        checked = [g for g in rows if g["last_checked_at"] and now - g["last_checked_at"] < 86400]
        lines = ["📘 <b>Facebook-группы</b>",
                 f"Групп в настройках: {len(rows)} · проверено за сутки: {len(checked)}",
                 f"Страниц за последний час: {len(self.page_times)} из {self.pages_per_hour()}"]
        if self.feed_last:
            at = datetime.fromtimestamp(self.feed_last["at"], self.core.tz)
            lines.append(f"Лента групп: {at:%H:%M}, постов {self.feed_last['posts']}, новых {self.feed_last['new']}, "
                         f"заявок {self.feed_last['leads']}")
        leads_day = await self.db.one("SELECT COUNT(*) n FROM feed WHERE source='fb_group' AND created_at>=?",
                                      (int(now) - 86400,))
        lines.append(f"Заявок из Facebook за сутки: {leads_day['n']}")
        pause = int(await self.db.kv_get("pause:fb_groups", 0))
        if pause > now:
            lines.append(f"⛔ Пауза до {datetime.fromtimestamp(pause, self.core.tz):%d.%m %H:%M}")
        top = sorted((g for g in rows if g["leads"]), key=lambda g: -g["leads"])[:5]
        if top:
            lines.append("\nБольше всего заявок:")
            lines += [f"  {g['leads']} — {esc(g['title'] or g['key'])}" for g in top]
        broken = [g for g in rows if g["last_error"]][:10]
        if broken:
            lines.append("\nПроблемы:")
            lines += [f"  {esc(g['title'] or g['key'])}: {esc(g['last_error'])}" for g in broken]
        return "\n".join(lines)

