"""Проверка ИИ на реальной задаче бота: заявки на разных языках, реклама водителей, перевод и тип заявки.

    python -m tools.llm_selftest

Прогоняет тот же промпт, что использует бот (app/llm.py), через цепочку провайдеров из config.yaml
и показывает: распознана ли заявка, тип (с ценой / без цены / ищет водителя) и перевод на русский.
Ничего никому не отправляет.
"""
from __future__ import annotations

import asyncio
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import load_config          # noqa: E402
from app.llm import LLM                     # noqa: E402

# (текст, ожидаемый is_request, ожидаемый kind)
CASES = [
    ("Ищу трансфер аэропорт Тиват - Будва завтра в 14:30, 2 человека, чемодан", True, "no_price"),
    ("Hi! We need a taxi from Podgorica airport to Kotor on Friday evening, 4 people, budget 60 EUR", True, "price"),
    ("Treba mi prevoz sutra od Bara do aerodroma Podgorica u 6 ujutru, plaćam 40 eura", True, "price"),
    ("Потрібен трансфер з Тивата в Херцег-Нові 12 жовтня, двоє дорослих і дитина", True, "no_price"),
    ("Wir suchen einen Fahrer vom Flughafen Tivat nach Budva, Samstag 10 Uhr, 3 Personen", True, "no_price"),
    ("Посоветуйте надёжного водителя в Будве, пожалуйста", True, "driver"),
    ("Kërkoj taksi nga Ulqini në aeroportin e Podgoricës nesër", True, "no_price"),
    ("Предлагаю трансфер! Свободная машина, недорого, звоните, работаем 24/7", False, None),
    ("Nudim prevoz Budva - Podgorica, Mercedes, povoljno, pozovite", False, None),
    ("Еду завтра из Будвы в Подгорицу, возьму 2 пассажиров, 10 евро с человека", False, None),
    ("Сдаю квартиру в Бечичи, 400 евро в месяц", False, None),
]


async def main() -> int:
    llm = LLM(load_config())
    print(f"Провайдеры по порядку: {', '.join(p.get('name', '?') for p in llm.providers)}\n")
    today = time.strftime("%Y-%m-%d")
    ok = 0
    for text, want_req, want_kind in CASES:
        started = time.monotonic()
        r = await llm.classify_lead(text, today)
        secs = time.monotonic() - started
        if r is None:
            print(f"❌ нет ответа ({secs:.1f} с): {text[:60]}")
            continue
        good = bool(r.get("is_request")) == want_req and (not want_req or r.get("kind") == want_kind)
        ok += good
        mark = "✅" if good else "⚠️ "
        what = (f"заявка · {r.get('kind')}" + (f" · {r.get('price')} {r.get('currency') or ''}" if r.get("price") else "")
                if r.get("is_request") else "не заявка")
        print(f"{mark} [{secs:4.1f} с] {what:28} ← {text[:58]}")
        if r.get("is_request"):
            print(f"      🇷🇺 {r.get('text_ru')}  (язык: {r.get('lang')})")
    print(f"\nИтог: {ok} из {len(CASES)} как ожидалось. Если модели нет — бот работает по ключевым словам.")
    await llm.close()
    return 0 if ok >= len(CASES) - 1 else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
