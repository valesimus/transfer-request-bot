"""Страница заявок на этом компьютере: http://127.0.0.1:8765 — все найденные посты со ссылками, фильтры и сортировка.
Работает без бота в Telegram. Данные — таблица feed (см. app/core.py → create_lead).
Параметры отбора (query-строка): h, kind, src, city, lang, pmin, pmax, pax, phone, dated, q, sort.
"""
from __future__ import annotations

import asyncio
import html
import logging
import time
import webbrowser
from pathlib import Path

from aiohttp import web

from .core import KIND_LABEL, SOURCE_LABEL

log = logging.getLogger("leads_page")

PORT = 8765
PERIODS = [("30 мин", 0.5), ("1 ч", 1), ("3 ч", 3), ("6 ч", 6), ("сутки", 24), ("неделя", 168), ("всё", 0)]
SORTS = {
    "new": ("Сначала новые", "COALESCE(posted_at, created_at) DESC"),
    "old": ("Сначала старые", "COALESCE(posted_at, created_at) ASC"),
    "price_desc": ("Дороже", "price IS NULL, price DESC"),
    "price_asc": ("Дешевле", "price IS NULL, price ASC"),
    "trip": ("Ближайшая поездка", "trip_date IS NULL, trip_date ASC, trip_time ASC"),
    "pax": ("Больше людей", "pax IS NULL, pax DESC"),
}
LANGS = {"ru": "русский", "uk": "украинский", "en": "английский", "sr": "сербский", "hr": "хорватский", "bs": "боснийский",
         "me": "черногорский", "de": "немецкий", "tr": "турецкий", "sq": "албанский", "pl": "польский",
         "it": "итальянский", "fr": "французский", "cs": "чешский", "he": "иврит", "es": "испанский"}
KIND_CLASS = {"price": "k-price", "no_price": "k-noprice", "driver": "k-driver"}
SRC_CLASS = {"tg_group": "s-tg", "fb_group": "s-fb", "wa_group": "s-wa"}

CSS = """
:root{--bg:#f3f0ff;--card:#fff;--text:#1f2337;--muted:#6b7190;--line:#e4e0f7;--brand:#7c3aed;--brand2:#ec4899;
--green:#10b981;--blue:#3b82f6;--orange:#f59e0b;--tg:#229ed9;--fb:#4267b2;--wa:#25d366}
@media (prefers-color-scheme:dark){:root{--bg:#15122b;--card:#201c3d;--text:#ece9ff;--muted:#a29ec9;--line:#332e5c}}
*{box-sizing:border-box}
body{font:15px/1.45 system-ui,"Segoe UI",sans-serif;margin:0;background:var(--bg);color:var(--text)}
header{background:linear-gradient(120deg,var(--brand),var(--brand2));color:#fff;padding:18px 16px 14px}
header h1{margin:0 0 10px;font-size:22px}
.chips{display:flex;gap:8px;flex-wrap:wrap}
.chip{background:#ffffff2e;border-radius:20px;padding:4px 12px;font-size:13px;white-space:nowrap}
.chip b{font-size:15px}
form.f{position:sticky;top:0;z-index:5;background:var(--card);border-bottom:2px solid var(--line);padding:10px 16px;
display:flex;gap:8px;flex-wrap:wrap;align-items:center}
form.f select,form.f input{font:inherit;padding:6px 10px;border-radius:10px;border:1px solid var(--line);
background:var(--bg);color:var(--text);min-width:0}
form.f input[type=number]{width:84px}form.f input[type=search]{flex:1;min-width:150px}
form.f label{font-size:13px;color:var(--muted);display:flex;align-items:center;gap:4px}
.per{display:flex;gap:6px;flex-wrap:wrap;width:100%}
.per a{padding:4px 12px;border-radius:16px;background:var(--bg);color:var(--text);text-decoration:none;font-size:13px;border:1px solid var(--line)}
.per a.on{background:var(--brand);color:#fff;border-color:var(--brand)}
button.reset,a.reset{padding:6px 12px;border-radius:10px;background:var(--bg);color:var(--text);border:1px solid var(--line);text-decoration:none;font-size:13px}
main{max-width:820px;margin:0 auto;padding:6px 16px 40px}
.card{background:var(--card);border-radius:14px;padding:12px 14px;margin:12px 0;border-left:6px solid var(--blue);box-shadow:0 2px 8px #7c3aed1a}
.card.k-price{border-color:var(--green)}.card.k-noprice{border-color:var(--blue)}.card.k-driver{border-color:var(--orange)}
.top{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.tag{padding:2px 10px;border-radius:12px;font-size:12px;color:#fff;font-weight:600}
.k-price .tag.kind{background:var(--green)}.k-noprice .tag.kind{background:var(--blue)}.k-driver .tag.kind{background:var(--orange)}
.s-tg{background:var(--tg)}.s-fb{background:var(--fb)}.s-wa{background:var(--wa)}
.price{font-weight:700;color:var(--green)}
.route{font-size:17px;font-weight:700;margin:6px 0 2px}
.m{color:var(--muted);font-size:13px}
.t{margin:6px 0;white-space:pre-wrap;word-break:break-word}
details summary{cursor:pointer;color:var(--muted);font-size:13px}
.btn{display:inline-block;margin:6px 8px 0 0;padding:6px 14px;border-radius:10px;background:linear-gradient(120deg,var(--brand),var(--brand2));color:#fff;text-decoration:none;font-weight:600}
.btn.g{background:var(--bg);color:var(--text);border:1px solid var(--line);font-weight:500}
.empty{text-align:center;padding:40px 10px;color:var(--muted)}
"""
JS = """
const f=document.getElementById('f');
f.addEventListener('change',()=>f.submit());
let t;f.q.addEventListener('input',()=>{clearTimeout(t);t=setTimeout(()=>f.submit(),700)});
setInterval(()=>{if(document.activeElement!==f.q&&!document.activeElement.matches('input[type=number]'))location.reload()},30000);
"""


def _num(value, default=None):
    try:
        return float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default


class LeadsPage:
    def __init__(self, core, port: int = PORT):
        self.core = core
        self.port = port

    async def run(self):
        app = web.Application()
        app.router.add_get("/", self.index)
        runner = web.AppRunner(app)
        await runner.setup()
        for port in range(self.port, self.port + 10):
            try:
                await web.TCPSite(runner, "127.0.0.1", port).start()
                break
            except OSError:
                continue
        else:
            log.warning("не удалось открыть страницу заявок: порты %s–%s заняты", self.port, self.port + 9)
            return
        url = f"http://127.0.0.1:{port}"
        log.info("страница заявок: %s", url)
        print(f"\n📋 Заявки — в браузере: {url}\n")
        try:
            webbrowser.open(url)
        except Exception:
            pass
        await asyncio.Event().wait()

    # ------------------------------------------------------------ отбор

    def build_query(self, q) -> tuple[str, list]:
        where, args = [], []
        hours = _num(q.get("h"), 24)
        if hours:
            where.append("COALESCE(posted_at, created_at) >= ?")
            args.append(self.core.ts() - hours * 3600)
        for field, col in (("kind", "kind"), ("src", "source"), ("city", "city"), ("lang", "lang")):
            if q.get(field):
                where.append(f"{col} = ?")
                args.append(q[field])
        if _num(q.get("pmin")) is not None:
            where.append("price >= ?")
            args.append(_num(q["pmin"]))
        if _num(q.get("pmax")) is not None:
            where.append("price <= ?")
            args.append(_num(q["pmax"]))
        if _num(q.get("pax")) is not None:
            where.append("pax >= ?")
            args.append(_num(q["pax"]))
        if q.get("phone"):
            where.append("(author_phone IS NOT NULL AND author_phone != '')")
        if q.get("dated"):
            where.append("trip_date IS NOT NULL")
        order = SORTS.get(q.get("sort"), SORTS["new"])[1]
        sql = "SELECT * FROM feed" + (" WHERE " + " AND ".join(where) if where else "") + f" ORDER BY {order} LIMIT 1000"
        return sql, args

    async def index(self, request: web.Request) -> web.Response:
        q = request.query
        sql, args = self.build_query(q)
        leads = await self.core.db.all(sql, tuple(args))
        needle = (q.get("q") or "").strip().lower()
        if needle:
            leads = [l for l in leads if needle in " ".join(str(l.get(k) or "") for k in (
                "text", "text_ru", "summary", "source_title", "route_from", "route_to", "city", "author_name")).lower()]
        leads = leads[:300]
        cities = [r["city"] for r in await self.core.db.all(
            "SELECT DISTINCT city FROM feed WHERE city IS NOT NULL AND city != '' ORDER BY city")]
        langs = [r["lang"] for r in await self.core.db.all(
            "SELECT DISTINCT lang FROM feed WHERE lang IS NOT NULL AND lang != '' ORDER BY lang")]
        hours = _num(q.get("h"), 24) or 0

        def opt(value, label, current):
            return f'<option value="{html.escape(str(value))}"{" selected" if str(current) == str(value) else ""}>{html.escape(label)}</option>'

        def select(name, title, options):
            cur = q.get(name, "")
            return f'<select name="{name}" title="{title}">{opt("", title + ": любой", cur)}{"".join(opt(v, l, cur) for v, l in options)}</select>'

        per = "".join(f'<a class="{"on" if h == hours else ""}" href="{self.link(q, h=("%g" % h))}">{label}</a>' for label, h in PERIODS)
        form = (f'<form class="f" id="f" method="get"><div class="per">{per}</div><input type="hidden" name="h" value="{hours:g}">'
                f'<input type="search" name="q" placeholder="🔍 Поиск по тексту, маршруту, группе" value="{html.escape(q.get("q", ""))}">'
                + select("kind", "Тип", [(k, v) for k, v in KIND_LABEL.items()])
                + select("src", "Источник", list(SOURCE_LABEL.items()))
                + select("city", "Город", [(c, c) for c in cities])
                + select("lang", "Язык", [(c, LANGS.get(c, c)) for c in langs])
                + f'<label>€ от <input type="number" name="pmin" min="0" value="{html.escape(q.get("pmin", ""))}"></label>'
                  f'<label>до <input type="number" name="pmax" min="0" value="{html.escape(q.get("pmax", ""))}"></label>'
                  f'<label>👥 от <input type="number" name="pax" min="1" max="99" value="{html.escape(q.get("pax", ""))}"></label>'
                  f'<label><input type="checkbox" name="phone" value="1"{" checked" if q.get("phone") else ""}> с телефоном</label>'
                  f'<label><input type="checkbox" name="dated" value="1"{" checked" if q.get("dated") else ""}> с датой</label>'
                + f'<select name="sort" title="Сортировка">{"".join(opt(k, "↕ " + v[0], q.get("sort", "new")) for k, v in SORTS.items())}</select>'
                + '<a class="reset" href="/">Сбросить</a></form>')
        body = "".join(self.card(l) for l in leads) or \
            '<div class="empty">😴 Подходящих заявок пока нет.<br>Бот ищет — страница обновляется сама. Попробуйте период «сутки» или «всё».</div>'
        page = (f'<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
                f'<title>Заявки на трансфер</title><style>{CSS}</style>'
                f'<header><h1>🚕 Заявки на трансфер · Черногория</h1>{await self.status_chips(len(leads))}</header>'
                f'{form}<main>{body}</main><script>{JS}</script>')
        return web.Response(text=page, content_type="text/html")

    @staticmethod
    def link(q, **over) -> str:
        from urllib.parse import urlencode
        params = {k: v for k, v in q.items() if v}
        params.update({k: v for k, v in over.items()})
        return "/?" + urlencode(params)

    async def status_chips(self, shown: int) -> str:
        db, now = self.core.db, self.core.ts()
        day = (await db.one("SELECT COUNT(*) n FROM feed WHERE created_at>=?", (now - 86400,)))["n"]
        hour = (await db.one("SELECT COUNT(*) n FROM feed WHERE created_at>=?", (now - 3600,)))["n"]
        by = await db.all("SELECT source, COUNT(*) n FROM feed WHERE created_at>=? GROUP BY source", (now - 86400,))
        chips = [f"<span class='chip'>Показано <b>{shown}</b></span>",
                 f"<span class='chip'>За час <b>{hour}</b></span>", f"<span class='chip'>За сутки <b>{day}</b></span>"]
        chips += [f"<span class='chip'>{html.escape(SOURCE_LABEL.get(r['source'], r['source']))} <b>{r['n']}</b></span>" for r in by]
        chips.append(f"<span class='chip'>ИИ: <b>{'включён' if self.core.llm.enabled else 'нет, по словам'}</b></span>")
        fb = getattr(self.core, "fb", None)
        if fb:
            pause = int(await db.kv_get("pause:fb_groups", 0))
            state = "пауза" if pause > now else "читает"
            chips.append(f"<span class='chip'>Facebook: <b>{state}</b> · групп {len(fb.configured_groups())}</span>")
        tg = Path(str(self.core.cfg.get("telegram.watch_file", "tg_groups.txt")))
        if tg.is_file():
            n = sum(1 for line in tg.read_text(encoding="utf-8").splitlines() if line.split("#")[0].strip())
            chips.append(f"<span class='chip'>Telegram: групп <b>{n}</b></span>")
        return f"<div class='chips'>{''.join(chips)}</div>"

    # ------------------------------------------------------------ карточка

    def card(self, l: dict) -> str:
        c, e = self.core, html.escape
        kind = l.get("kind") or "no_price"
        price = c.price_text(l) if kind == "price" else ""
        route = c.route_text(l) if (l["route_from"] or l["route_to"]) else ""
        meta = " · ".join(x for x in (f"📅 {c.when_text(l)}" if c.when_text(l) else "",
                                      f"👥 {l['pax']}" if l["pax"] else "", f"✈️ {l['flight']}" if l["flight"] else "",
                                      c.age_text(l)) if x)
        src = SOURCE_LABEL.get(l["source"], l["source"])
        where = " · ".join(x for x in (l["source_title"] or "", l["city"] or "",
                                       LANGS.get(l["lang"] or "", l["lang"] or "")) if x)
        who = " · ".join(x for x in (l["author_name"] or "", f"@{l['author_username']}" if l["author_username"] else "",
                                     f"📞 {l['author_phone']}" if l["author_phone"] else "") if x)
        text = l.get("text_ru") or l["text"] or ""
        orig = (f'<details><summary>🌐 Оригинал</summary><div class="t">{e(l["text"] or "")}</div></details>'
                if l.get("text_ru") and l["text_ru"] != l["text"] else "")
        btns = ""
        if l["contact_url"]:
            btns += f'<a class="btn" href="{e(l["contact_url"])}" target="_blank" rel="noopener">✉️ Написать автору</a>'
        if l["link"] and l["link"].startswith("http"):
            btns += f'<a class="btn g" href="{e(l["link"])}" target="_blank" rel="noopener">🔗 Открыть пост</a>'
        return (f'<div class="card {KIND_CLASS.get(kind, "")}"><div class="top">'
                f'<span class="tag kind">{e(KIND_LABEL.get(kind, ""))}</span>'
                f'<span class="tag {SRC_CLASS.get(l["source"], "")}">{e(src)}</span>'
                + (f'<span class="price">{e(price)}</span>' if price else "") + '</div>'
                + (f'<div class="route">🚕 {e(route)}</div>' if route else "")
                + (f'<div class="m">{e(meta)}</div>' if meta else "")
                + f'<div class="t">{e(text[:900])}</div>{orig}'
                f'<div class="m">📍 {e(where)}</div>' + (f'<div class="m">👤 {e(who)}</div>' if who else "")
                + f'{btns}</div>')
