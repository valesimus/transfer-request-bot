"""Защита от одновременного запуска: бот и скрипты настройки используют одни и те же файлы входа.

Если поиск групп или вход в Telegram запустить, пока работает бот, два процесса будут писать в один
файл сессии Telegram (а для Facebook — в один профиль браузера). Telegram в таком случае может сбросить вход.
Бот держит замок data/bot.lock, пока работает; скрипты проверяют его и отказываются запускаться.
"""
from __future__ import annotations

import sys
from pathlib import Path

from .config import data_dir

LOCK_FILE = "bot.lock"
BUSY_MESSAGE = ("⛔ Бот сейчас запущен (открыто окно «Запустить бота»). Закройте его, запустите этот скрипт, "
                "а потом снова запустите бота — иначе можно сбросить вход в Telegram или Facebook.")


class InstanceLock:
    def __init__(self, path: Path | None = None):
        self.path = path or data_dir() / LOCK_FILE
        self.fh = None

    def acquire(self) -> bool:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fh = open(self.path, "a+")
        try:
            if sys.platform == "win32":
                import msvcrt
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            fh.close()
            return False
        self.fh = fh
        return True

    def release(self):
        if not self.fh:
            return
        try:
            if sys.platform == "win32":
                import msvcrt
                self.fh.seek(0)
                msvcrt.locking(self.fh.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.fh.fileno(), fcntl.LOCK_UN)
        finally:
            self.fh.close()
            self.fh = None


def bot_running() -> bool:
    lock = InstanceLock()
    if lock.acquire():
        lock.release()
        return False
    return True


def refuse_if_bot_running() -> bool:
    """Для скриптов: True — бот запущен, скрипт должен остановиться (сообщение уже напечатано)."""
    if bot_running():
        print(BUSY_MESSAGE)
        return True
    return False
