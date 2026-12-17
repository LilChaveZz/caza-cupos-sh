from __future__ import annotations

import asyncio
import logging
from typing import Optional

import httpx
from telegram import Bot

from .models import Alerta, Registro

LOGGER = logging.getLogger(__name__)


def format_alert(alerta: Alerta, detected_at: str) -> str:
    registro = alerta.registro
    horarios = "\n".join(registro.horarios) if registro.horarios else "Sin horario"
    profesor = registro.profesor or "Sin profesor"
    prefix = "[PRUEBA] " if alerta.kind == "test" else ""
    return (
        f"{prefix}{'ALERTA URGENTE' if alerta.nivel == 'urgent' else 'Cupo disponible'}\n"
        f"{registro.materia} ({registro.clave})\n"
        f"NRC {registro.nrc} | Sec {registro.sec}\n"
        f"DIS / CUP: {registro.dis} / {registro.cup_total}\n"
        f"Horario:\n{horarios}\n"
        f"Profesor: {profesor}\n"
        f"Detectado: {detected_at}"
    )


class NotificationService:
    def __init__(
        self,
        bot: Bot | None,
        chat_id: int,
        ntfy_url: str = "",
        healthcheck_url: str = "",
    ) -> None:
        self.bot = bot
        self.chat_id = chat_id
        self.ntfy_url = ntfy_url
        self.healthcheck_url = healthcheck_url

    async def _telegram(self, message: str, silent: bool = False) -> bool:
        if self.bot is None:
            return False
        for attempt in range(3):
            try:
                await self.bot.send_message(
                    chat_id=self.chat_id,
                    text=message,
                    disable_notification=silent,
                )
                return True
            except Exception as exc:
                LOGGER.warning("Error Telegram intento %d: %s", attempt + 1, exc)
                if attempt < 2:
                    await asyncio.sleep(1 << attempt)
        return False

    async def _ntfy(self, message: str, priority: Optional[str], title: str = "SIIAU Sniper") -> bool:
        if not self.ntfy_url:
            return False
        headers = {"Title": title}
        if priority:
            headers["Priority"] = priority
            headers["Tags"] = "rotating_light" if priority == "urgent" else "warning"
        async with httpx.AsyncClient(timeout=15) as client:
            for attempt in range(3):
                try:
                    response = await client.post(self.ntfy_url, data=message.encode("utf-8"), headers=headers)
                    if response.status_code < 400:
                        return True
                except httpx.HTTPError as exc:
                    LOGGER.warning("Error ntfy intento %d: %s", attempt + 1, exc)
                if attempt < 2:
                    await asyncio.sleep(1 << attempt)
        return False

    async def deliver_alert(
        self,
        alerta: Alerta,
        detected_at: str,
        include_ntfy: bool = True,
    ) -> tuple[bool, bool]:
        message = format_alert(alerta, detected_at)
        telegram_task = self._telegram(message)
        ntfy_task = self._ntfy(message, alerta.nivel) if include_ntfy and self.ntfy_url else asyncio.sleep(0)
        telegram_ok, ntfy_result = await asyncio.gather(telegram_task, ntfy_task)
        ntfy_ok = bool(ntfy_result) if include_ntfy and self.ntfy_url else False
        return bool(telegram_ok), ntfy_ok

    async def send_message(self, message: str, silent: bool = False) -> bool:
        return await self._telegram(message, silent=silent)

    async def healthcheck(self) -> None:
        if not self.healthcheck_url:
            return
        for attempt in range(3):
            try:
                async with httpx.AsyncClient(timeout=10) as client:
                    response = await client.get(self.healthcheck_url)
                    if response.status_code < 400:
                        return
            except httpx.HTTPError:
                pass
            if attempt < 2:
                await asyncio.sleep(1 << attempt)
