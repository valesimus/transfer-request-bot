"""Словарь Черногории для поиска групп: страна и города во всех написаниях, запросы на разных языках.

Telegram-группы Черногории в основном русскоязычные — там ищем по-русски (немного по-украински,
английски и сербски). В Facebook группы на всех языках — там запросов больше и языков больше:
английский, сербский/черногорский, русский, украинский, немецкий, турецкий, албанский, польский,
итальянский, французский, чешский, иврит.
"""
from __future__ import annotations

import re

# город: русское название, латиница, другие написания
CITIES = {
    "Будва": ["Будва", "Budva"],
    "Бар": ["Бар", "Bar"],
    "Котор": ["Котор", "Kotor"],
    "Тиват": ["Тиват", "Tivat"],
    "Подгорица": ["Подгорица", "Podgorica", "Подгориця"],
    "Херцег-Нови": ["Херцег-Нови", "Herceg Novi", "Герцег-Нові", "Херцег Нови"],
    "Ульцинь": ["Ульцинь", "Ulcinj", "Ulqin", "Улцињ"],
    "Петровац": ["Петровац", "Petrovac"],
    "Бечичи": ["Бечичи", "Becici", "Bečići"],
    "Сутоморе": ["Сутоморе", "Sutomore"],
    "Цетинье": ["Цетинье", "Cetinje"],
    "Никшич": ["Никшич", "Niksic", "Nikšić"],
    "Жабляк": ["Жабляк", "Zabljak", "Žabljak"],
    "Колашин": ["Колашин", "Kolasin", "Kolašin"],
    "Игало": ["Игало", "Igalo"],
    "Рафаиловичи": ["Рафаиловичи", "Rafailovici"],
    "Свети-Стефан": ["Свети-Стефан", "Sveti Stefan"],
    "Пераст": ["Пераст", "Perast"],
}


def _latin(names: list[str]) -> str:
    return next((n for n in names if n.isascii()), names[-1])


# ================================================================ Telegram: в основном по-русски

TG_COUNTRY_RU = ["чат", "объявления", "трансфер", "такси", "попутчики", "русские", "русскоязычные", "наши",
                 "барахолка", "аренда", "работа", "жизнь", "форум", "релоканты", "релокация", "туристы", "отдых",
                 "мамы", "водитель", "доска объявлений", "отдам даром", "внж", "недвижимость", "помощь", "общение"]
TG_CITY_RU = ["чат", "объявления", "трансфер", "такси", "барахолка", "аренда", "русские", "мамы"]
TG_OTHER = ["Чорногорія", "Українці в Чорногорії", "Чорногорія оголошення",          # украинский
            "Montenegro chat", "Montenegro expats", "Montenegro russian",             # английский
            "Crna Gora", "Crna Gora oglasi", "prevoz Crna Gora"]                      # сербский


def tg_queries() -> list[str]:
    q = ["Черногория"] + [f"Черногория {t}" for t in TG_COUNTRY_RU] + TG_OTHER
    for names in CITIES.values():
        ru, latin = names[0], _latin(names)
        q += [ru] + [f"{ru} {t}" for t in TG_CITY_RU] + [f"{latin} chat"]
    return _unique(q)


# ================================================================ Facebook: все языки

FB_COUNTRY = {
    "en": ["Montenegro expats", "Expats in Montenegro", "Montenegro transfer", "Montenegro taxi",
           "Montenegro airport transfer", "Montenegro travel", "Montenegro travel tips", "Montenegro holidays",
           "Montenegro living", "Living in Montenegro", "Montenegro buy and sell", "Montenegro buy sell rent",
           "Montenegro rent", "Montenegro apartments", "Montenegro jobs", "Montenegro community",
           "Montenegro digital nomads", "Russians in Montenegro", "Ukrainians in Montenegro",
           "Americans in Montenegro", "British in Montenegro", "Montenegro real estate", "Montenegro tourism",
           "Montenegro marketplace", "Montenegro classifieds", "Montenegro moms", "Montenegro coast",
           "Boka Kotorska", "Bay of Kotor", "Montenegro Riviera"],
    "sr": ["Crna Gora", "Crna Gora oglasi", "oglasi Crna Gora", "prevoz Crna Gora", "prevoz putnika",
           "prevoz aerodrom", "taksi Crna Gora", "Crna Gora kupoprodaja", "kupoprodaja", "buvljak Crna Gora",
           "Crna Gora izdavanje", "izdavanje stanova", "Crna Gora posao", "posao Crna Gora", "Crna Gora turizam",
           "smještaj Crna Gora", "Crna Gora prodaja", "Бока Которска", "Црна Гора", "Црна Гора огласи",
           "превоз Црна Гора", "купопродаја Црна Гора"],
    "ru": ["Черногория", "Русские в Черногории", "Черногория объявления", "Черногория трансфер",
           "Черногория такси", "Черногория барахолка", "Черногория аренда", "Черногория работа",
           "Черногория отдых", "Черногория туристы", "Черногория жизнь", "Черногория недвижимость",
           "Черногория отзывы", "Черногория форум", "Черногория мамы", "Черногория путешествия"],
    "uk": ["Чорногорія", "Українці в Чорногорії", "Чорногорія оголошення", "Чорногорія робота",
           "Чорногорія оренда"],
    "de": ["Montenegro Urlaub", "Deutsche in Montenegro", "Auswandern Montenegro", "Montenegro Reisen",
           "Montenegro Forum", "Leben in Montenegro"],
    "tr": ["Karadağ", "Karadağ Türkler", "Karadağ'da yaşam", "Karadağ tatil", "Karadağ iş", "Karadağ ilan"],
    "sq": ["Mali i Zi", "Shqiptarët në Mal të Zi", "Ulqin", "Ulqini", "Ulqin transport", "Tivar", "Plavë Guci"],
    "pl": ["Czarnogóra", "Polacy w Czarnogórze", "Czarnogóra wakacje", "Czarnogóra porady"],
    "it": ["Montenegro vacanze", "Italiani in Montenegro", "Montenegro viaggi"],
    "fr": ["Monténégro", "Français au Monténégro", "Monténégro voyage", "Monténégro vacances"],
    "cs": ["Černá Hora", "Češi v Černé Hoře", "Černá Hora dovolená", "Čierna Hora"],
    "he": ["מונטנגרו", "ישראלים במונטנגרו", "טיול למונטנגרו"],
}
FB_CITY = ["transfer", "taxi", "expats", "oglasi", "prevoz", "buy sell", "rent", "apartments", "turizam"]
FB_CITY_RU = ["объявления", "трансфер", "такси"]
FB_AIRPORTS = ["Tivat airport transfer", "Tivat airport taxi", "Podgorica airport transfer", "Podgorica airport taxi",
               "Dubrovnik airport Montenegro transfer", "aerodrom Tivat prevoz", "aerodrom Podgorica prevoz",
               "Flughafen Tivat Transfer", "аэропорт Тиват трансфер", "аэропорт Подгорица трансфер"]


def fb_queries(extended: bool = True) -> list[str]:
    q: list[str] = []
    for terms in FB_COUNTRY.values():
        q += terms
    q += FB_AIRPORTS
    for names in CITIES.values():
        ru, latin = names[0], _latin(names)
        q += [latin, ru]
        if extended:
            q += [f"{latin} {t}" for t in FB_CITY] + [f"{ru} {t}" for t in FB_CITY_RU]
    return _unique(q)


# совместимость: раньше был один общий список
search_queries = tg_queries


def _unique(items: list[str]) -> list[str]:
    seen, out = set(), []
    for item in items:
        key = item.lower()
        if key not in seen:
            seen.add(key)
            out.append(item)
    return out


# ================================================================ группа про Черногорию?

_RELEVANT = [
    "черногор", "чорногор", "montenegr", "monténégr", "crna gora", "crnoj gori", "црна гора", "црној гори",
    "karadağ", "karadag", "mali i zi", "mal të zi", "mal te zi", "czarnog", "černá hora", "cerna hora",
    "černé hoře", "čierna hora", "מונטנגרו", "adriatic", "адриат", "балкан", "balkan", "boka", "бока",
] + [v.lower() for names in CITIES.values() for v in names if len(v) > 3]
# падежи: «в Будве», «из Подгорицы», «u Budvi» — отбрасываем последнюю гласную у длинных названий
_RELEVANT += [w[:-1] for w in _RELEVANT if len(w) >= 5 and w[-1] in "аяеиоуыьйaeiou"]
# «Бар»/«Bar»/«Tivar» — только отдельным словом, иначе «бар» найдётся в «барахолка» и «Barcelona»
_SHORT = re.compile(r"(?<!\w)(бар|bar|tivar)(?!\w)", re.I)


def is_relevant(title: str | None, username: str | None = None) -> bool:
    text = f"{title or ''} {username or ''}".lower()
    return any(w in text for w in _RELEVANT) or bool(_SHORT.search(text))
