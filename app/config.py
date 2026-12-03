from __future__ import annotations

import os
from pathlib import Path

import yaml
from dotenv import load_dotenv


class Config:
    """Настройки из config.yaml. Доступ по пути: cfg.get("outreach.delay_seconds")."""

    def __init__(self, data: dict):
        self.data = data

    def get(self, path: str, default=None):
        cur = self.data
        for part in path.split("."):
            if not isinstance(cur, dict) or part not in cur:
                return default
            cur = cur[part]
        return default if cur is None else cur


def env(name: str, default: str | None = None) -> str | None:
    value = os.getenv(name)
    return value if value not in (None, "") else default


def load_config() -> Config:
    load_dotenv()
    path = Path(env("CONFIG_PATH", "config.yaml"))
    with path.open(encoding="utf-8") as f:
        return Config(yaml.safe_load(f) or {})


def data_dir() -> Path:
    d = Path(env("DATA_DIR", "data"))
    d.mkdir(parents=True, exist_ok=True)
    return d
