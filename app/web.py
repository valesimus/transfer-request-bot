"""HTTP-сервер для webhook'а WhatsApp (WAHA). Нужен, только если включены WhatsApp-группы."""
from __future__ import annotations

import asyncio
import logging

from aiohttp import web

from .config import env

log = logging.getLogger("web")


class WebServer:
    def __init__(self, core, whatsapp, port: int = 8080):
        self.core = core
        self.wa = whatsapp
        self.port = port
        self.token = env("WEBHOOK_TOKEN")

    async def run(self):
        app = web.Application(client_max_size=2 * 1024 * 1024)
        app.router.add_get("/health", self.health)
        app.router.add_post("/webhooks/waha", self.waha)
        runner = web.AppRunner(app)
        await runner.setup()
        await web.TCPSite(runner, "0.0.0.0", self.port).start()
        log.info("webhook WhatsApp слушает порт %s", self.port)
        await asyncio.Event().wait()

    async def health(self, request):
        return web.Response(text="ok")

    async def waha(self, request):
        if self.token and request.query.get("token") != self.token:
            return web.Response(status=403)
        self.core.spawn(self.wa.handle_webhook(await request.json()))
        return web.Response(text="ok")
