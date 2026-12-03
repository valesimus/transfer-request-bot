from __future__ import annotations

import re

from .filters import norm

# окончания, которые отбрасываем при поиске: «Будву», «Будвы», «Budve» должны находить алиас «Будва»
TAILS = "аяыиуеюоьйaeyiou"


class Pricing:
    """Ищет маршрут из прайса config.yaml по тому, что нейросеть достала из заявки."""

    def __init__(self, cfg):
        self.routes = cfg.get("routes", [])
        self.currency = cfg.get("currency", "EUR")

    @staticmethod
    def _stem(word: str) -> str:
        """Основа слова: «будва» → «будв», «budva» → «budv», «кемер» → «кемер».

        Короткие слова не трогаем, чтобы «bar» не превратился в «ba».
        """
        word = word.strip()
        return word[:-1] if len(word) >= 5 and word[-1] in TAILS else word

    @classmethod
    def _hit(cls, aliases: list[str], text: str | None) -> bool:
        t = norm(text)
        if not t:
            return False
        for a in aliases:
            alias = norm(a).strip()
            if not alias:
                continue
            if len(alias) <= 4:
                # короткие названия («бар», «bie») — только отдельным словом, иначе «барахло» = Бар
                if re.search(rf"(?<!\w){re.escape(alias)}\w{{0,2}}(?!\w)", t):
                    return True
                continue
            if alias in t:
                return True
            stem = cls._stem(alias)
            if len(stem) >= 4 and stem != alias and stem in t:
                return True
        return False

    def _result(self, r: dict) -> dict:
        return {
            "price": r.get("price"),
            "min_price": r.get("min_price", r.get("price")),
            "currency": r.get("currency", self.currency),
            "city": r.get("city"),
        }

    def match(self, frm: str | None, to: str | None, raw_text: str) -> dict | None:
        for r in self.routes:
            a, b = r.get("from", []), r.get("to", [])
            if self._hit(a, frm) and self._hit(b, to):
                return self._result(r)
            if r.get("both_ways", True) and self._hit(b, frm) and self._hit(a, to):
                return self._result(r)
        # нейросеть не разобрала маршрут — ищем обе точки прямо в тексте
        for r in self.routes:
            if self._hit(r.get("from", []), raw_text) and self._hit(r.get("to", []), raw_text):
                return self._result(r)
        return None
