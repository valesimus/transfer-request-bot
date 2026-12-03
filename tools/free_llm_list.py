"""Свежий список бесплатных нейросетей (LLM API) с GitHub — в один файл docs/free_llm_providers.md.

    python -m tools.free_llm_list            # скачать списки и обновить docs/free_llm_providers.md
    python -m tools.free_llm_list --print    # только показать таблицу в консоли
    python -m tools.free_llm_list --no-check # не проверять, открываются ли ссылки (быстрее)

Источники (обновляются почти каждый день):
- github.com/mnfst/awesome-free-llm-apis          — постоянно бесплатные API, модели и лимиты (CC0)
- github.com/open-free-llm-api/awesome-freellm-apis — адреса API, ссылки на ключи, нужна ли карта (MIT)
- github.com/public-apis/public-apis              — раздел Machine Learning, только сервисы с текстовыми нейросетями (MIT)

Ничего не отправляет и ключей не требует. Какие провайдеры реально отвечают — python -m tools.llm_check.
"""
from __future__ import annotations

import re
import ssl
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

import yaml

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "free_llm_providers.md"
SOURCES = {
    "mnfst": "https://raw.githubusercontent.com/mnfst/awesome-free-llm-apis/main/README.md",
    "openfree": "https://raw.githubusercontent.com/open-free-llm-api/awesome-freellm-apis/main/README.md",
    "publicapis": "https://raw.githubusercontent.com/public-apis/public-apis/master/README.md",
}
LLM_WORDS = re.compile(r"\b(llm|llms|gpt|chat|text generation|language model|openai[- ]compatible|inference)\b", re.I)
HTML_LINK = re.compile(r'<a href="([^"]*)"[^>]*>([^<]*)</a>')
MD_LINK = re.compile(r"\[([^\]]*)\]\(([^)]*)\)")
CARD_RU = {"No": "не нужна", "Registration": "регистрация", "Phone verification": "подтверждение телефона"}
NO_KEY = {"kilocode", "ovhcloudaiendpoints", "llm7io"}   # отвечают вообще без ключа (лимит по IP)
# китайская площадка Z AI требует китайский телефон — даём международную с теми же бесплатными моделями
KEY_URL_FIX = {"zai": "https://z.ai/manage-apikey/apikey-list"}
BASE_URL_FIX = {"zai": "https://api.z.ai/api/paas/v4"}
BROWSER_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36"


def fetch(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "free-llm-list"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")


def link_status(url: str) -> str:
    """Пустая строка — ссылка открывается (в том числе переход на страницу входа), иначе пометка."""
    req = urllib.request.Request(url, headers={"User-Agent": BROWSER_UA, "Accept": "text/html,*/*"})
    try:
        with urllib.request.urlopen(req, timeout=25):
            return ""
    except urllib.error.HTTPError as e:
        if e.code < 400 or e.code in (401, 403, 405, 429):   # вход, защита от ботов — в браузере откроется
            return ""
        if e.code in (404, 410):
            return "⚠️ страница не найдена"
        return f"⚠️ сайт не отвечает ({e.code})" if e.code >= 500 else f"⚠️ ошибка {e.code}"
    except urllib.error.URLError as e:
        if isinstance(e.reason, ssl.SSLError):
            return "⚠️ у сайта ошибка сертификата — может не открыться"
        return "⚠️ сайт не открылся"
    except Exception:
        return "⚠️ сайт не открылся"


def check_links(urls) -> dict[str, str]:
    urls = sorted({u for u in urls if u.startswith("http")})
    with ThreadPoolExecutor(12) as ex:
        return dict(zip(urls, ex.map(link_status, urls)))


def norm(name: str) -> str:
    name = re.sub(r"\(.*?\)", "", name).lower()
    return re.sub(r"[^a-z0-9]", "", name.replace("grok", "xai"))


def cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def link_of(cell: str) -> str:
    m = HTML_LINK.search(cell) or MD_LINK.search(cell)
    if not m:
        return ""
    return m.group(1) if cell.lstrip().startswith("<a") else m.group(2)


def block(text: str, name: str) -> list[str]:
    m = re.search(rf"<!-- BEGIN_{name} -->(.*?)<!-- END_{name} -->", text, re.S)
    return [l for l in (m.group(1).splitlines() if m else []) if l.startswith("|") and not l.startswith("|---")][1:]


# ---------------------------------------------------------------- разбор источников

def parse_openfree(text: str) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for line in block(text, "QUICK_REF"):
        c = cells(line)
        if len(c) >= 4 and c[1].strip("`"):
            out[norm(c[0])] = {"name": c[0], "base_url": c[1].strip("`"), "key_url": link_of(c[2]), "card": c[3]}
    for kind, tag in (("постоянно бесплатно", "PERMANENT_FREE"), ("обновляемые кредиты", "RENEWABLE")):
        for line in block(text, tag):
            c = cells(line)
            if len(c) >= 6:
                p = out.setdefault(norm(c[0]), {"name": c[0]})
                p.update({"free_models": c[1], "context": c[3], "kind": kind})
                p.setdefault("key_url", link_of(c[5]))
                if kind == "постоянно бесплатно":
                    p.setdefault("card", c[2])
                else:
                    p["credit"] = c[2]
    return out


def parse_mnfst(text: str) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for sec in re.split(r"\n### ", text)[1:]:
        head = sec.splitlines()[0]
        m = MD_LINK.search(head)
        if not m:
            continue
        name, key_url = m.group(1), m.group(2)
        body = sec.split("\n## ")[0]
        desc = next((l.strip() for l in body.splitlines()[1:] if l.strip() and not l.startswith(("|", "Base URL"))), "")
        base = re.search(r"Base URL: `([^`]+)`", body)
        models = []
        for line in body.splitlines():
            if line.startswith("|") and not line.startswith(("| Model", "| --", "|--")):
                c = cells(line)
                if c and c[0] and not c[0].startswith("+"):
                    models.append({"model": c[0].strip("`"), "context": c[1] if len(c) > 1 else "",
                                   "limit": c[-1] if len(c) > 4 else ""})
        out[norm(name)] = {"name": name, "key_url": key_url, "desc": desc,
                           "base_url": base.group(1) if base else "", "models": models}
    return out


def parse_publicapis(text: str) -> list[dict]:
    m = re.search(r"### Machine Learning\n(.*?)\n### ", text, re.S)
    rows = []
    for line in (m.group(1).splitlines() if m else []):
        if not line.startswith("| ["):
            continue
        c = cells(line)
        lm = MD_LINK.search(c[0])
        if lm and LLM_WORDS.search(c[1]):
            rows.append({"name": lm.group(1), "url": lm.group(2), "desc": c[1], "auth": c[2].strip("`")})
    return rows


def configured() -> dict[str, str]:
    path = ROOT / "config.yaml"
    if not path.exists():
        path = ROOT / "config.example.yaml"
    cfg = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return {host(p.get("base_url", "")): p.get("name", "") for p in (cfg.get("llm") or {}).get("providers") or []}


def host(url: str) -> str:
    return urlparse(url).netloc.lower()


# ---------------------------------------------------------------- вывод

def build(sources: dict[str, str], check: bool = True) -> tuple[str, list[dict]]:
    mn = parse_mnfst(sources.get("mnfst", ""))
    of = parse_openfree(sources.get("openfree", ""))
    pub = parse_publicapis(sources.get("publicapis", ""))
    ours = configured()

    providers = []
    for key in list(dict.fromkeys(list(mn) + list(of))):
        a, b = mn.get(key, {}), of.get(key, {})
        base = BASE_URL_FIX.get(key) or a.get("base_url") or b.get("base_url", "")
        providers.append({
            "name": a.get("name") or b.get("name"), "base_url": base,
            "key_url": KEY_URL_FIX.get(key) or a.get("key_url") or b.get("key_url", ""),
            "card": CARD_RU.get(b.get("card", ""), b.get("card", "")) + (" · работает без ключа" if key in NO_KEY else ""),
            "kind": b.get("kind", "постоянно бесплатно" if a else ""), "credit": b.get("credit", ""),
            "free_models": b.get("free_models", str(len(a.get("models", []))) if a else ""),
            "desc": a.get("desc", ""), "models": a.get("models", []),
            "in_config": (ours.get(host(base), "") if base else "") or next(
                (n for n in ours.values() if n and norm(n) == key), ""),
        })
    providers.sort(key=lambda p: (not p["in_config"], -int(re.sub(r"\D", "", p["free_models"]) or 0)))

    known = {norm(p["name"]) for p in providers}
    extra = [r for r in pub if norm(r["name"]) not in known]
    status = check_links([p["key_url"] for p in providers] + [r["url"] for r in extra]) if check else {}
    broken = sum(1 for v in status.values() if v)

    lines = [
        "# Бесплатные нейросети (LLM API)",
        "",
        f"Собрано {date.today():%d.%m.%Y} командой `python -m tools.free_llm_list` из списков на GitHub:",
        "[mnfst/awesome-free-llm-apis](https://github.com/mnfst/awesome-free-llm-apis), "
        "[open-free-llm-api/awesome-freellm-apis](https://github.com/open-free-llm-api/awesome-freellm-apis), "
        "[public-apis](https://github.com/public-apis/public-apis).",
        "Лимиты и модели меняются каждую неделю — перед подключением сверяйтесь со страницей провайдера.",
        "",
        "## Как подключить к боту",
        "",
        "1. Получите ключ по ссылке из таблицы и впишите его в `.env` (например `NVIDIA_API_KEY=...`).",
        "2. Если провайдера ещё нет в `config.yaml` → `llm.providers`, добавьте блок:",
        "",
        "```yaml",
        "    - name: cerebras",
        '      base_url: "https://api.cerebras.ai/v1"   # «Base URL» из таблицы',
        '      model: "имя-модели"                       # из списка моделей ниже',
        "      api_key_env: CEREBRAS_API_KEY",
        "```",
        "",
        "3. Проверьте: `python -m tools.llm_check` — кто отвечает и отдаёт ли JSON.",
        "",
        "Бот перебирает провайдеров сверху вниз: первый ответивший и используется. "
        "Провайдеры без ключа в `.env` пропускаются молча.",
        "",
        "⚠️ Бесплатные тарифы часто разрешают провайдеру сохранять запросы и учиться на них. "
        "Телефоны бот вырезает сам, остальной текст заявок уходит провайдеру.",
        "",
        f"## Провайдеры ({len(providers)})",
        "",
        "✅ — уже есть в `config.yaml`. Колонка «Ключ» — ссылка на страницу, где выдают ключ "
        "(обычно сначала попросит войти).",
        (f"Ссылки проверены {date.today():%d.%m.%Y}: открываются {len(status) - broken} из {len(status)}, "
         "⚠️ — не открылась при проверке." if status else "Ссылки не проверялись (запуск с --no-check)."),
        "",
        "| | Провайдер | Base URL | Ключ | Карта / проверка | Бесплатно | Моделей | Контекст |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for p in providers:
        free = p["kind"] + (f" ({p['credit']})" if p["credit"] else "")
        lines.append(
            f"| {'✅ ' + p['in_config'] if p['in_config'] else ''} | {p['name']} | `{p['base_url'] or '—'}` | "
            f"{('[получить ключ](' + p['key_url'] + ') ' + status.get(p['key_url'], '')).strip() if p['key_url'] else '—'} | "
            f"{p['card'] or '—'} | {free or '—'} | "
            f"{p['free_models'] or '—'} | {next((m['context'] for m in p['models'] if m['context']), '') or '—'} |")

    lines += ["", "## Модели и лимиты по провайдерам", ""]
    for p in providers:
        if not p["models"]:
            continue
        lines += [f"### {p['name']}", ""]
        if p["desc"]:
            lines += [f"_{p['desc']}_", ""]
        lines += ["| Модель | Контекст | Лимит |", "|---|---|---|"]
        lines += [f"| `{m['model']}` | {m['context'] or '—'} | {m['limit'] or '—'} |" for m in p["models"]]
        lines.append("")

    if extra:
        lines += ["## Ещё из public-apis (раздел Machine Learning)", "",
                  "Не все из них бесплатны постоянно — смотрите условия на сайте.", "",
                  "| Сервис | Описание | Доступ |", "|---|---|---|"]
        lines += [f"| [{r['name']}]({r['url']}) {status.get(r['url'], '')} | {r['desc']} | {r['auth']} |" for r in extra]
        lines.append("")
    return "\n".join(lines), providers


def main() -> int:
    texts = {}
    for name, url in SOURCES.items():
        try:
            texts[name] = fetch(url)
            print(f"✅ {name}: {len(texts[name]) // 1024} КБ")
        except Exception as e:
            print(f"⚠️  {name}: не скачался ({e}) — продолжаю без него")
    if not texts:
        print("❌ ни один список не скачался — проверьте интернет")
        return 1
    check = "--no-check" not in sys.argv
    if check:
        print("Проверяю ссылки (около минуты)…")
    doc, providers = build(texts, check)
    print(f"\nПровайдеров: {len(providers)}\n")
    for p in providers:
        mark = f"✅ {p['in_config']}" if p["in_config"] else "  "
        print(f"{mark:16} {p['name'][:28]:28} {p['base_url'][:58]:58} {p['card'][:20]}")
    if "--print" not in sys.argv:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(doc + "\n", encoding="utf-8")
        print(f"\nЗаписано: {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
