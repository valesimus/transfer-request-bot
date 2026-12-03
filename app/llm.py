"""Подключение к бесплатным нейросетям через OpenAI-совместимый API.

Работает с Groq, Google Gemini, OpenRouter, Ollama (своя модель на сервере) и любым
другим сервисом с адресом /chat/completions. Провайдеры перебираются по порядку:
если первый упёрся в лимит или недоступен — берётся следующий.
"""
from __future__ import annotations

import json
import logging
import re
import time

import aiohttp

from .config import env

log = logging.getLogger("llm")

CLASSIFY_PROMPT = """Ты помогаешь водителям трансфера и такси в Черногории находить клиентов. Сегодня %TODAY%.
Тебе дают сообщение из группы или чата в соцсети. Язык может быть любой: русский, украинский, сербский,
черногорский, английский, немецкий, турецкий, албанский, польский и т.д.

is_request=true ТОЛЬКО если автор ИЩЕТ для себя (или своих близких) машину с водителем: трансфер, такси,
водителя, «кто отвезёт», «кто встретит в аэропорту», «нужна машина до…» — то есть он пассажир, клиент.
is_request=false, если:
- водитель, таксист или компания ПРЕДЛАГАЕТ свои услуги, рекламирует себя, «свободная машина», «вожу», «трансферы недорого»;
- водитель ищет пассажиров или попутчиков в свою машину («еду в Подгорицу, возьму 2 человек»);
- аренда авто без водителя, посылки без пассажира, вопрос не о поездке, новости, спам.

kind (только если is_request=true):
- "price" — клиент назвал цену или бюджет («за 30 евро», «бюджет 50€», «сколько… не больше 40»);
- "no_price" — есть маршрут, время или другие детали поездки, но цены нет;
- "driver" — просто ищет водителя/таксиста/контакты, без маршрута и деталей («посоветуйте водителя», «нужен таксист»).

text_ru — суть заявки на русском (переведи, если язык другой), коротко, до 200 символов.
Сохрани маршрут, дату, время, количество людей, багаж, детей, цену. Телефоны не пиши.
Относительные даты («завтра», «в пятницу», «sutra», «tomorrow») переведи в YYYY-MM-DD.

Ответь ТОЛЬКО JSON без пояснений:
{"is_request": true/false, "kind": "price"|"no_price"|"driver"|null, "price": число или null, "currency": "EUR"|"USD"|... или null,
 "from": "откуда по-русски или null", "to": "куда по-русски или null", "city": "город по-русски или null",
 "date": "YYYY-MM-DD или null", "time": "HH:MM или null", "pax": число или null, "luggage": "багаж по-русски или null",
 "flight": "номер рейса или null", "lang": "код языка оригинала: ru/uk/sr/en/de/tr/sq/pl/...", "text_ru": "..."}"""


def parse_json(content: str | None) -> dict | None:
    if not content:
        return None
    content = re.sub(r"<(think|thought)>.*?</(think|thought)>", "", content, flags=re.S)  # рассуждения моделей
    start, end = content.find("{"), content.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        data = json.loads(content[start:end + 1])
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


class LLM:
    def __init__(self, cfg):
        self.providers: list[dict] = cfg.get("llm.providers", [])
        self.cooldown: dict[str, float] = {}
        self._session: aiohttp.ClientSession | None = None

    @property
    def enabled(self) -> bool:
        return bool(self.providers)

    async def _sess(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=45))
        return self._session

    async def close(self):
        """Закрывает HTTP-сессию (нужно коротким скриптам, чтобы не было предупреждений при выходе)."""
        if self._session and not self._session.closed:
            await self._session.close()

    async def chat(self, system: str, user: str, json_out: bool = False, temperature: float = 0.1) -> str | None:
        for p in self.providers:
            name = p.get("name") or p["model"]
            if self.cooldown.get(name, 0) > time.time():
                continue
            if p.get("enabled") is False:
                continue
            key = env(p["api_key_env"]) if p.get("api_key_env") else None
            if p.get("api_key_env") and not key and not p.get("key_optional"):
                continue  # ключ не указан в .env — пропускаем провайдера
            body = {
                "model": p["model"],
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                "temperature": temperature,
                "max_tokens": p.get("max_tokens", 900),
            }
            if json_out and p.get("json_mode", True):
                body["response_format"] = {"type": "json_object"}
            body.update(p.get("extra") or {})   # доп. поля провайдера (reasoning_effort, models и т.п.)
            headers = {"Content-Type": "application/json"}
            if key:
                headers["Authorization"] = f"Bearer {key}"
            # ${VAR} в адресе берётся из .env (например id аккаунта Cloudflare)
            base = re.sub(r"\$\{(\w+)\}", lambda m: env(m.group(1)) or "", p["base_url"])
            url = base.rstrip("/") + "/chat/completions"
            # локальным моделям нужно больше времени, особенно на первый (холодный) ответ
            req_timeout = aiohttp.ClientTimeout(total=float(p["timeout"])) if p.get("timeout") else None
            try:
                session = await self._sess()
                async with session.post(url, json=body, headers=headers, timeout=req_timeout) as r:
                    if r.status == 429 or r.status >= 500:
                        self.cooldown[name] = time.time() + (60 if r.status == 429 else 30)
                        log.warning("%s: HTTP %s, пробую следующего провайдера", name, r.status)
                        continue
                    if r.status != 200:
                        self.cooldown[name] = time.time() + 300
                        log.warning("%s: HTTP %s %s", name, r.status, (await r.text())[:300])
                        continue
                    data = await r.json()
                content = data["choices"][0]["message"]["content"]
                if content:
                    return content.strip()
            except Exception as e:  # сеть, таймаут, неожиданный ответ
                self.cooldown[name] = time.time() + 30
                log.warning("%s: %r", name, e)
        return None

    async def ask_json(self, system: str, user: str) -> dict | None:
        return parse_json(await self.chat(system, user, json_out=True))

    # ---------- задачи

    async def classify_lead(self, text: str, today: str) -> dict | None:
        return await self.ask_json(CLASSIFY_PROMPT.replace("%TODAY%", today), text[:2500])
