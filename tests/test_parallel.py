"""Параллельные вкладки Facebook: три вкладки работают одновременно и не берут одну и ту же группу.
Запуск: python -m tests.test_parallel (без браузера и интернета)
"""
import asyncio
import os
import tempfile
import time

from app.config import Config
from app.db import DB
from app.sources import facebook as fbmod
from tests.test_facebook import FakeCore


async def main():
    tmp = tempfile.mkdtemp()
    groups_file = os.path.join(tmp, "g.txt")
    with open(groups_file, "w", encoding="utf-8") as f:
        f.write("\n".join(f"https://www.facebook.com/groups/grp{i}/" for i in range(6)))
    cfg = Config({"timezone": "Europe/Podgorica", "facebook": {
        "groups_file": groups_file, "use_feed": False, "parallel_tabs": 3, "max_pages_per_hour": 100,
        "active_hours": [0, 24], "page_pause_seconds": [0, 0], "group_interval_minutes": [45, 360]},
        "discovery": {"enabled": False}})
    db = DB(os.path.join(tmp, "t.db"))
    await db.open()
    try:
        fb = fbmod.FacebookGroups(FakeCore(cfg, db), os.path.join(tmp, "s.json"))
        assert fb.tabs() == 3
        await fb.sync_groups()
        await db.execute("UPDATE fb_groups SET next_check_at=0")
        seen, active, peak = [], 0, 0

        async def fake_scan(page, g):
            nonlocal active, peak
            active += 1
            peak = max(peak, active)
            seen.append(g["key"])
            await asyncio.sleep(0.2)                      # «загрузка страницы»
            await db.execute("UPDATE fb_groups SET next_check_at=? WHERE key=?", (int(time.time()) + 9999, g["key"]))
            active -= 1
        fb._scan_group = fake_scan
        pages = [object(), object(), object()]
        t0 = time.time()
        await asyncio.gather(*[fb._step(None, pg) for pg in pages])     # три вкладки взяли дело одновременно
        assert len(set(seen)) == 3, seen                  # каждая взяла свою группу
        assert peak == 3, peak                            # и работали действительно параллельно
        assert time.time() - t0 < 0.5
        assert not fb._busy
        print(f"✓ три вкладки одновременно, группы разные: {sorted(seen)}")
        await asyncio.gather(*[fb._step(None, pg) for pg in pages])
        assert len(set(seen)) == 6, seen
        print("✓ следующие три вкладки взяли оставшиеся группы, повторов нет")
    finally:
        await db.close()
    print("\nВСЕ ПРОВЕРКИ ПАРАЛЛЕЛЬНОСТИ ПРОЙДЕНЫ")


if __name__ == "__main__":
    asyncio.run(main())
