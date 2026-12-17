from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta
from pathlib import Path

from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes, filters

from .config import CLAVE_RE, NRC_RE, Config
from .models import Estado
from .monitor import Monitor
from .notify import NotificationService
from .state import save_state

LOGGER = logging.getLogger(__name__)


async def _stop_monitor_task(task: asyncio.Task[None] | None) -> None:
    if task is None:
        return
    if not task.done():
        task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass
    except Exception:
        LOGGER.exception("La tarea del monitor termino con un error durante el reinicio")


def _parse_hours(text: str) -> float | None:
    try:
        hours = float(text)
        return hours if hours >= 0 else None
    except ValueError:
        return None


def build_bot(
    config: Config,
    state: Estado,
    monitor: Monitor,
    state_path: Path,
    notifier: NotificationService,
) -> Application:
    application = (
        Application.builder()
        .token(config.telegram_bot_token)
        .post_init(post_init(config, state, monitor, state_path, notifier))
        .post_shutdown(post_shutdown(state, monitor, state_path))
        .build()
    )
    chat_filter = filters.Chat(chat_id=config.telegram_chat_id)
    restart_lock = asyncio.Lock()

    async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        await update.effective_message.reply_text(
            "SIIAU Sniper activo.\n/help | /status | /check | /restart | /watch | /unwatch | "
            "/list | /pausa | /reanudar | /test"
        )

    async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        await start(update, context)

    async def status(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        lines = [
            f"Ciclo: {state.cycle_count}",
            f"Claves: {', '.join(state.claves) or 'ninguna'}",
            f"Errores acumulados: {state.error_count}",
        ]
        for nrc, nrc_state in state.nrcs.items():
            marker = " [OBJ]" if nrc in state.objetivos else ""
            paused = " [PAUSA]" if nrc_state.pause_indefinite or nrc_state.pause_until or nrc in state.pausados_nrc else ""
            lines.append(f"{nrc} {nrc_state.clave}{marker}{paused}: ultimo DIS {nrc_state.last_dis}")
        if state.successful_check_ts:
            lines.append(f"Ultimo chequeo exitoso: {state.successful_check_ts}")
        await update.effective_message.reply_text("\n".join(lines))

    async def check(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        import time

        if time.monotonic() < monitor.manual_cooldown_until:
            await update.effective_message.reply_text("Espera unos segundos antes de otro /check.")
            return
        if monitor.lock.locked():
            await update.effective_message.reply_text("Ya hay un ciclo en curso.")
            return
        monitor.manual_cooldown_until = time.monotonic() + 10
        try:
            result = await monitor.run_cycle(manual=True)
            await update.effective_message.reply_text(result)
        except RuntimeError as exc:
            await update.effective_message.reply_text(str(exc))

    async def restart_monitor(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        async with restart_lock:
            task = context.application.bot_data.get("monitor_task")
            if task is not None and not isinstance(task, asyncio.Task):
                raise TypeError("El handle de la tarea del monitor no es valido")
            await _stop_monitor_task(task)
            save_state(state_path, state)
            context.application.bot_data["monitor_task"] = _start_monitor_task(
                config, state, monitor, state_path
            )
        await update.effective_message.reply_text(
            "Monitor reiniciado. El estado se conserva y comenzara un ciclo nuevo."
        )

    async def watch(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not context.args:
            await update.effective_message.reply_text("Uso: /watch <CLAVE|NRC>")
            return
        value = context.args[0].upper()
        if CLAVE_RE.fullmatch(value):
            if value not in state.claves:
                state.claves.append(value)
                save_state(state_path, state)
            await update.effective_message.reply_text(f"Clave {value} agregada.")
        elif NRC_RE.fullmatch(value):
            nrc_state = state.nrcs.get(value)
            if nrc_state is None:
                await update.effective_message.reply_text(
                    f"El NRC {value} no fue visto aun en una clave vigilada."
                )
                return
            nrc_state.objetivo = True
            if value not in state.objetivos:
                state.objetivos.append(value)
            save_state(state_path, state)
            await update.effective_message.reply_text(f"NRC objetivo: {value}")
        else:
            await update.effective_message.reply_text("Argumento invalido: usa una CLAVE o NRC.")

    async def unwatch(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not context.args:
            await update.effective_message.reply_text("Uso: /unwatch <CLAVE|NRC>")
            return
        value = context.args[0].upper()
        if CLAVE_RE.fullmatch(value):
            if value in state.claves:
                state.claves.remove(value)
            for nrc in [n for n, s in state.nrcs.items() if s.clave == value]:
                state.nrcs.pop(nrc, None)
                if nrc in state.objetivos:
                    state.objetivos.remove(nrc)
            save_state(state_path, state)
            await update.effective_message.reply_text(f"Clave {value} quitada.")
        elif NRC_RE.fullmatch(value):
            if value in state.objetivos:
                state.objetivos.remove(value)
            if value in state.nrcs:
                state.nrcs[value].objetivo = False
            save_state(state_path, state)
            await update.effective_message.reply_text(f"NRC {value} ya no es objetivo.")
        else:
            await update.effective_message.reply_text("Argumento invalido.")

    async def list_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        await update.effective_message.reply_text(
            f"Claves: {', '.join(state.claves) or 'ninguna'}\n"
            f"NRC objetivos: {', '.join(state.objetivos) or 'ninguno'}"
        )

    async def pausa(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not context.args:
            await update.effective_message.reply_text("Uso: /pausa <NRC|CLAVE> [horas]")
            return
        value = context.args[0].upper()
        until: str | None = None
        if len(context.args) > 1:
            hours = _parse_hours(context.args[1])
            if hours is None:
                await update.effective_message.reply_text("Horas invalidas.")
                return
            until = (datetime.now(config.tz) + timedelta(hours=hours)).isoformat(timespec="seconds")
        if NRC_RE.fullmatch(value) and value in state.nrcs:
            state.nrcs[value].pause_indefinite = until is None
            state.nrcs[value].pause_until = until
        elif CLAVE_RE.fullmatch(value) and value in state.claves:
            state.pausados_clave[value] = until
        else:
            await update.effective_message.reply_text("NRC o clave no encontrado.")
            return
        save_state(state_path, state)
        await update.effective_message.reply_text(f"Pausa aplicada a {value}.")

    async def reanudar(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not context.args:
            await update.effective_message.reply_text("Uso: /reanudar <NRC|CLAVE>")
            return
        value = context.args[0].upper()
        if value in state.nrcs:
            state.nrcs[value].pause_indefinite = False
            state.nrcs[value].pause_until = None
        state.pausados_clave.pop(value, None)
        state.pausados_nrc.pop(value, None)
        save_state(state_path, state)
        await update.effective_message.reply_text(f"Reanudado: {value}")

    async def test_alert(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        from .models import Alerta, Registro

        registro = Registro("000000", "TEST1", "PRUEBA", "X01", 8, 40, 1,
                            ("0900-1055 | L M I J V | DEDT | A001 | 01/01/27-30/06/27",), "PRUEBA")
        alerta = Alerta(registro, "urgent", "test")
        telegram_ok, ntfy_ok = await notifier.deliver_alert(
            alerta, datetime.now(config.tz).isoformat(timespec="seconds")
        )
        await update.effective_message.reply_text(
            f"Prueba enviada: Telegram={'ok' if telegram_ok else 'fallo'}, "
            f"ntfy={'ok' if ntfy_ok else 'omitido/fallo'}"
        )

    handlers = [
        ("start", start), ("help", help_command), ("status", status),
        ("check", check), ("restart", restart_monitor), ("watch", watch), ("unwatch", unwatch),
        ("list", list_command), ("pausa", pausa), ("ok", pausa),
        ("reanudar", reanudar), ("test", test_alert),
    ]
    for name, callback in handlers:
        application.add_handler(CommandHandler(name, callback, filters=chat_filter))
    return application


def post_init(
    config: Config,
    state: Estado,
    monitor: Monitor,
    state_path: Path,
    notifier: NotificationService,
):
    async def initialize(app: Application) -> None:
        corrupt = app.bot_data.get("corrupt_state")
        if corrupt:
            await notifier.send_message(
                f"Estado corrupto detectado y renombrado: {corrupt}. Se inicio con estado limpio.",
            )
        app.bot_data["monitor_task"] = _start_monitor_task(
            config, state, monitor, state_path
        )

    return initialize


def post_shutdown(state: Estado, monitor: Monitor, state_path: Path):
    async def shutdown(app: Application) -> None:
        task = app.bot_data.pop("monitor_task", None)
        if task:
            task.cancel()
            import contextlib
            with contextlib.suppress(asyncio.CancelledError):
                await asyncio.wait_for(task, timeout=3)
        save_state(state_path, state)
        client = app.bot_data.pop("httpx_client", None)
        if client:
            await client.aclose()

    return shutdown


def _start_monitor_task(
    config: Config,
    state: Estado,
    monitor: Monitor,
    state_path: Path,
) -> asyncio.Task[None]:
    async def loop() -> None:
        while True:
            try:
                await monitor.run_cycle()
            except Exception as exc:
                monitor._record_error(f"Ciclo fallido: {exc}")
                save_state(state_path, state)
            await asyncio.sleep(config.poll_interval_seconds)

    return asyncio.create_task(loop())
