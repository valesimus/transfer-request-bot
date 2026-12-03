"""Поиск Facebook-групп через страницу поиска Facebook (под вашим входом).

Используют и инструмент tools/fb_find_groups.py (разовый большой поиск), и сам бот (понемногу каждый день).
"""
from __future__ import annotations

import json
import random
import re
from urllib.parse import quote

from ..montenegro import is_relevant
from .fb_extract import group_key, parse_graphql_body, walk

# карточки результатов поиска: ссылка на группу и текст рядом («Открытая группа · 12 тыс. участников»)
COLLECT_JS = """
() => {
  const out = [];
  for (const a of document.querySelectorAll('a[href*="/groups/"]')) {
    const href = a.href.split('?')[0];
    if (!/\\/groups\\/[^/]+\\/?$/.test(href)) continue;
    const name = (a.innerText || '').trim();
    if (!name || name.length > 120) continue;
    let box = a, text = '';
    for (let i = 0; i < 8 && box; i++) {
      box = box.parentElement;
      text = (box && box.innerText) || '';
      if (/(участник|member|člano|clanov|mitglied|üye|anëtar|członk)/i.test(text)) break;
    }
    out.push({href, name, text: text.slice(0, 400)});
  }
  return out;
}
"""
EMBEDDED_GROUPS_JS = """
() => Array.from(document.querySelectorAll('script[type="application/json"]'))
  .map(s => s.textContent || '').filter(t => t.includes('"Group"'))
"""

PUBLIC = re.compile(r"(public|open group|открыт|публичн|javna|javno|öffentlich|herkese açık|publiczn|publik)", re.I)
PRIVATE = re.compile(r"(private|закрыт|частн|privatna|zatvoren|privat|gizli|prywatn)", re.I)
MEMBERS = re.compile(r"([\d.,]+)\s*(k|тыс|хил|tis|mil|b|m|млн)?\.?\s*(участ|member|člano|clanov|mitglied|üye|anëtar|członk)",
                     re.I)
BLOCK = ["temporarily blocked", "временно заблокир", "you can't use this feature", "вы не можете использовать",
         "we limit how often", "мы ограничиваем частоту"]


class SearchStopped(Exception):
    """Facebook просит войти заново или показал предупреждение — поиск нужно прекратить."""


def members_count(text: str) -> int | None:
    m = MEMBERS.search(text or "")
    if not m:
        return None
    raw = m.group(1)
    num = float(raw.replace(",", ".").replace(" ", "")) if raw.count(".") <= 1 else float(raw.replace(".", ""))
    mult = {"k": 1e3, "тыс": 1e3, "хил": 1e3, "tis": 1e3, "m": 1e6, "млн": 1e6, "mil": 1e6}
    return int(num * mult.get((m.group(2) or "").lower(), 1))


def privacy(text: str) -> str:
    if PRIVATE.search(text or ""):
        return "private"
    if PUBLIC.search(text or ""):
        return "public"
    return "?"


def groups_from_payloads(payloads) -> list[dict]:
    """Группы из внутренних данных Facebook (если вёрстка поменялась, а данные — нет)."""
    out = []
    for p in payloads:
        for d in walk(p):
            if d.get("__typename") == "Group" and d.get("id") and d.get("name"):
                url = d.get("url") if isinstance(d.get("url"), str) else f"https://www.facebook.com/groups/{d['id']}/"
                out.append({"href": url, "name": d["name"], "text": str(d.get("privacy_info") or "")})
    return out


def normalize(raw: list[dict]) -> dict[str, dict]:
    """Только группы про Черногорию: key → {key, url, name, privacy, members}."""
    out: dict[str, dict] = {}
    for g in raw:
        key = group_key(g["href"])
        if not key or not is_relevant(g["name"]):
            continue
        old = out.get(key, {})
        out[key] = {"key": key, "url": f"https://www.facebook.com/groups/{key}/", "name": g["name"],
                    "privacy": privacy(g["text"]) if privacy(g["text"]) != "?" else old.get("privacy", "?"),
                    "members": members_count(g["text"]) or old.get("members")}
    return out


async def search_groups(page, query: str, captured: list[str]) -> dict[str, dict]:
    """Одна страница поиска групп. captured — список, куда обработчик ответов складывает тела /api/graphql."""
    captured.clear()
    await page.goto(f"https://www.facebook.com/search/groups/?q={quote(query)}", wait_until="domcontentloaded",
                    timeout=60000)
    await page.wait_for_timeout(random.randint(3000, 5000))
    if "checkpoint" in page.url or "/login" in page.url:
        raise SearchStopped("Facebook просит войти заново — «Войти в Facebook.bat»")
    try:
        body = (await page.inner_text("body", timeout=5000)).lower()
    except Exception:
        body = ""
    if any(m in body for m in BLOCK):
        raise SearchStopped("Facebook показал предупреждение")
    for _ in range(4):
        await page.mouse.wheel(0, random.randint(900, 1500))
        await page.wait_for_timeout(random.randint(1500, 3000))
    raw = await page.evaluate(COLLECT_JS)
    payloads = []
    for text in await page.evaluate(EMBEDDED_GROUPS_JS):
        try:
            payloads.append(json.loads(text))
        except json.JSONDecodeError:
            pass
    for text in captured:
        payloads += parse_graphql_body(text)
    return normalize(raw + groups_from_payloads(payloads))
