"""Проверка фильтра по ключевым словам на разных языках (без интернета и нейросети).
Запуск: python -m tests.test_languages
ЖДЁМ: заявка пассажира проходит (hit), реклама водителя отсеивается стоп-словами (stop), посторонний текст не проходит.
"""
from __future__ import annotations

import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.filters import keyword_hit   # noqa: E402

PASSENGER = {   # язык: фразы, где человек ищет машину
    "ru": ["Нужен трансфер из аэропорта Тиват в Будву, 3 человека", "Подскажите такси из Подгорицы в Котор завтра утром"],
    "uk": ["Потрібне таксі з аеропорту Тіват до Будви, нас четверо", "Шукаю водія, треба доїхати до Котору"],
    "sr-lat": ["Treba mi prevoz od aerodroma Tivat do Budve sutra", "Trazim taksi do Podgorice, dvije osobe"],
    "sr-cyr": ["Треба превоз од аеродрома Тиват до Будве", "Тражим такси до Котора вечерас"],
    "en": ["Need a taxi from Tivat airport to Budva tomorrow, 4 people", "Looking for a driver for airport pickup on Friday"],
    "de": ["Brauche Abholung vom Flughafen Podgorica nach Kotor", "Suche Fahrer von Tivat nach Budva"],
    "tr": ["Podgorica havalimanından Budva'ya transfer lazım", "Yarın sabah için şoför arıyorum"],
    "sq": ["Më duhet transport nga aeroporti i Podgoricës në Ulqin", "Kërkoj një shofer për nesër"],
    "pl": ["Szukam transferu z lotniska w Tivat do Budvy", "Potrzebny kierowca na przejazd do Kotoru"],
    "it": ["Cerco un autista dall'aeroporto di Tivat a Budva", "Serve transfer per l'aeroporto domani"],
    "fr": ["Cherche un chauffeur de l'aéroport de Podgorica à Kotor", "Besoin d'un taxi depuis l'aéroport de Tivat"],
    "cs": ["Hledám odvoz z letiště Tivat do Budvy", "Potřebuji řidič na zítra do Kotoru"],
    "he": ["מחפש הסעה משדה התעופה בטיוואט לבודווה", "צריך מונית מחר בבוקר"],
    "es": ["Necesito un conductor del aeropuerto de Tivat a Budva", "Busco taxi desde el aeropuerto mañana"],
}
DRIVER_AD = {   # реклама водителей — должна отсеиваться стоп-словами
    "ru": "Предлагаю трансфер из аэропорта Тиват, свободная машина, недорого",
    "uk": "Пропоную трансфер з аеропорту, вільна машина",
    "sr-lat": "Nudim prevoz od aerodroma Tivat, imam vozilo",
    "en": "We offer airport transfer Tivat Budva, available car, best price",
    "de": "Wir bieten Flughafentransfer ab Tivat an",
    "tr": "Havalimanı transferi sunuyoruz, araç müsait",
    "pl": "Oferuję transfer z lotniska Tivat",
    "sq": "Ofroj transport nga aeroporti",
}
OFFTOPIC = ["Продам велосипед, состояние хорошее", "Looking for a flat to rent in Budva, 2 rooms",
            "Ko ima viška karata za koncert?", "Suche Wohnung in Kotor ab Dezember"]


def main() -> int:
    cfg = yaml.safe_load((Path(__file__).resolve().parent.parent / "config.example.yaml").read_text(encoding="utf-8"))
    kw, stop = cfg["filters"]["keywords"], cfg["filters"]["stop_words"]
    bad = 0
    for lang, texts in PASSENGER.items():
        for t in texts:
            if not keyword_hit(t, kw, stop):
                bad += 1
                print(f"✖ заявка не прошла [{lang}]: {t}")
    for lang, t in DRIVER_AD.items():
        if keyword_hit(t, kw, stop):
            bad += 1
            print(f"✖ реклама прошла [{lang}]: {t}")
    for t in OFFTOPIC:
        if keyword_hit(t, kw, stop):
            bad += 1
            print(f"✖ посторонний текст прошёл: {t}")
    total = sum(len(v) for v in PASSENGER.values()) + len(DRIVER_AD) + len(OFFTOPIC)
    print(f"{'✅' if not bad else '❌'} проверено {total}, ошибок {bad}")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
