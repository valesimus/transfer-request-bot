"""WhatsApp-группы через WAHA (бесплатный сервер WhatsApp HTTP API в Docker). Только читает.

WAHA держит WhatsApp-сессию (вход по QR-коду) и присылает каждое сообщение нам на webhook.
"""
from __future__ import annotations

import logging

log = logging.getLogger("whatsapp")


class WhatsApp:
    def __init__(self, core):
        self.core = core
        self.only = set(core.cfg.get("whatsapp.groups", []))

    async def handle_webhook(self, data: dict):
        if data.get("event") != "message":
            return
        p = data.get("payload") or {}
        frm = p.get("from") or ""
        text = (p.get("body") or "").strip()
        if p.get("fromMe") or not text or not frm.endswith("@g.us"):
            return  # нас интересуют только группы
        if self.only and frm not in self.only:
            return
        author = p.get("participant") or p.get("author")
        if not author:
            return
        extra = p.get("_data") or {}
        name = extra.get("notifyName") or extra.get("pushName") or (extra.get("Info") or {}).get("PushName")
        await self.core.on_source_message(
            source="wa_group", chat_id=frm, chat_title="", msg_id=str(p.get("id")), text=text, link=None,
            client=dict(channel="wa", ext_id=author, name=name, phone=self._phone(author)),
        )

    @staticmethod
    def _phone(jid: str) -> str | None:
        if jid.endswith("@c.us") or jid.endswith("@s.whatsapp.net"):
            return "+" + jid.split("@")[0]
        return None
