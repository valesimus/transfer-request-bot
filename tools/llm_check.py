"""Проверка нейросетей: кто реально отвечает прямо сейчас.

    python -m tools.llm_check

Проходит по config.yaml → llm.providers: есть ли ключ, отвечает ли сервис, за сколько секунд,
вернул ли он JSON. Если в списке есть локальный шлюз Free Router — показывает и его состояние
(сколько провайдеров с ключами он видит). Ничего не отправляет клиентам и не меняет настройки.
"""
from __future__ import annotations

import json
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import yaml

from ._env import read_env

ROOT = Path(__file__).resolve().parent.parent
ENV_PATH = ROOT / ".env"
PROMPT = 'Ответь ровно одним JSON и без пояснений: {"ok": true, "city": "Будва"}'


def gateway_status(base_url: str) -> dict | None:
    """Состояние шлюза Free Router по адресу вида http://127.0.0.1:8787/v1."""
    root = base_url.rstrip("/")
    if root.endswith("/v1"):
        root = root[:-3]
    try:
        with urllib.request.urlopen(f"{root}/health", timeout=8) as r:
            return json.loads(r.read().decode("utf-8", "replace"))
    except Exception:
        return None


def build_request(provider: dict, key: str | None) -> urllib.request.Request:
    env = read_env(ENV_PATH)
    base = re.sub(r"\$\{(\w+)\}", lambda m: env.get(m.group(1), ""), provider["base_url"])
    url = base.rstrip("/") + "/chat/completions"
    body = {
        "model": provider["model"],
        "messages": [{"role": "user", "content": PROMPT}],
        "temperature": 0,
        # как в самом боте: «думающим» моделям нужен запас, иначе рассуждения съедают весь ответ
        "max_tokens": provider.get("max_tokens", 600),
    }
    if provider.get("json_mode") is not False:
        body["response_format"] = {"type": "json_object"}
    body.update(provider.get("extra") or {})
    # стандартную подпись Python-urllib Cloudflare у Groq блокирует (ошибка 1010) — представляемся явно
    headers = {"Content-Type": "application/json", "User-Agent": "transfer-bot/1.0"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    return urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), headers=headers)


def ask(provider: dict, key: str | None, timeout: int = 60) -> tuple[bool, str, float]:
    started = time.monotonic()
    try:
        with urllib.request.urlopen(build_request(provider, key), timeout=timeout) as r:
            payload = json.loads(r.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:220]
        return False, f"HTTP {e.code}: {detail}", time.monotonic() - started
    except OSError as e:
        return False, f"нет связи: {e}", time.monotonic() - started
    elapsed = time.monotonic() - started
    try:
        content = payload["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        return False, f"неожиданный ответ: {str(payload)[:220]}", elapsed
    content = (content or "").strip()
    if not content:
        return False, "пустой ответ (модель всё потратила на рассуждения или упёрлась в max_tokens)", elapsed
    return True, content[:200], elapsed


def main() -> int:
    print("Проверка нейросетей из config.yaml")
    cfg_path = ROOT / "config.yaml"
    if not cfg_path.exists():
        print(f"❌ нет {cfg_path}")
        return 1
    cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
    providers = (cfg.get("llm") or {}).get("providers") or []
    env = read_env(ENV_PATH)
    if not providers:
        print("❌ в config.yaml → llm.providers ничего нет")
        return 1
    print(f"Провайдеров в настройках: {len(providers)}\n")

    working: list[str] = []
    for p in providers:
        name = p.get("name") or p.get("model", "?")
        env_name = p.get("api_key_env")
        key = env.get(env_name) if env_name else None

        if p.get("enabled") is False:
            print(f"⏭  {name}: выключен (enabled: false)")
            continue
        if env_name and not key and not p.get("key_optional"):
            print(f"⏭  {name}: в .env нет {env_name} — пропущен")
            continue
        if not env_name:
            status = gateway_status(p["base_url"])
            if status:
                ready = [k for k, v in (status.get("providers") or {}).items() if v.get("configured")]
                print(f"   {name}: шлюз отвечает, провайдеров с ключами — {len(ready)}"
                      f"{' (' + ', '.join(ready) + ')' if ready else ' (ни одного!)'}")
                if not ready:
                    print("      подсказка: впишите GEMINI_API_KEY или OPENROUTER_API_KEY в .env шлюза "
                          "и перезапустите его — иначе он будет отдавать 503")
        ok, detail, secs = ask(p, key, timeout=int(p.get("timeout", 60)))
        if ok:
            json_ok = "да" if detail.lstrip().startswith("{") else "текстом"
            print(f"✅ {name} ({p.get('model')}): {secs:.1f} с, JSON — {json_ok}")
            print(f"   ответ: {detail[:160]}")
            working.append(name)
        else:
            print(f"❌ {name} ({p.get('model')}): {secs:.1f} с — {detail}")

    print()
    if working:
        print(f"Итог: нейросеть работает ({', '.join(working)}) — фильтр и переписка будут с ИИ")
        return 0
    print("Итог: ни одна нейросеть не ответила.")
    print("Система продолжит работать: заявки ищутся по filters.keywords, а бот отвечает шаблонами.")
    print("Чтобы оживить ИИ — добавьте ключ (Groq/Gemini/OpenRouter бесплатны) или поднимите шлюз Free Router.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
