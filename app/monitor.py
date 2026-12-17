from __future__ import annotations

import asyncio
import logging
import random
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable

import httpx

from .config import Config
from .models import Alerta, Estado, EstadoNRC, Registro
from .notify import NotificationService
from .rules import decidir_alertas
from .scraper import FetchError, ParserError, SIIAUScraper
from .state import save_state

LOGGER = logging.getLogger(__name__)


class Monitor:
    def __init__(
        self,
        config: Config,
        state: Estado,
        state_path: Path,
        notifier: NotificationService,
        client: httpx.AsyncClient,
    ) -> None:
        self.config = config
        self.state = state
        self.state_path = state_path
        self.notifier = notifier
        self.scraper = SIIAUScraper(
            client,
            config.siiau_ciclo,
            config.siiau_centro,
            config.jitter_min_seconds,
            config.jitter_max_seconds,
        )
        self.lock = asyncio.Lock()
        self.manual_cooldown_until = 0.0
        self._last_error_alert_ts: datetime | None = None
        self._was_deadman = False
        self._running = False

    def _now_iso(self) -> str:
        return datetime.now(self.config.tz).isoformat(timespec="seconds")

    def _pause_active(self, nrc: EstadoNRC) -> bool:
        now = datetime.now(self.config.tz)
        if nrc.pause_indefinite:
            return True
        if nrc.pause_until:
            try:
                until = datetime.fromisoformat(nrc.pause_until)
                if until.tzinfo is not None:
                    until = until.astimezone(self.config.tz)
                if until > now:
                    return True
            except ValueError:
                pass
        return nrc.nrc in self.state.pausados_nrc

    async def run_cycle(self, manual: bool = False) -> str:
        if self.lock.locked():
            raise RuntimeError("Ya hay un ciclo en curso")
        async with self.lock:
            self._running = True
            try:
                return await asyncio.wait_for(
                    self._run_cycle(),
                    timeout=self.config.cycle_max_seconds,
                )
            finally:
                self._running = False

    async def _run_cycle(self) -> str:
        self.state.cycle_count += 1
        cycle_success = False
        valid_records = 0
        for clave in list(self.state.claves):
            try:
                registros = await self.scraper.fetch_clave(clave)
                if registros:
                    valid_records += len(registros)
                    cycle_success = True
                else:
                    self._record_error(f"Respuesta vacia para {clave}")
                await self._process_clave(clave, registros)
            except ParserError as exc:
                self._record_error(f"ParserError {clave}: {exc}")
                await self.notifier.send_message(
                    f"Advertencia: el HTML de SIIAU cambio y el parser fallo para {clave}.",
                )
            except FetchError as exc:
                self._record_error(f"FetchError {clave}: {exc}")

            if clave != self.state.claves[-1]:
                await asyncio.sleep(
                    random.uniform(
                        self.config.jitter_min_seconds,
                        self.config.jitter_max_seconds,
                    )
                )

        if valid_records:
            self.state.successful_check_ts = self._now_iso()
            cycle_success = True
            self.state.consecutive_errors = 0
            await self.notifier.healthcheck()
            alive = self.state_path.parent / ".alive"
            alive.write_text(self._now_iso(), encoding="utf-8")
        else:
            cycle_success = False

        await self._heartbeat()
        await self._handle_deadman()
        save_state(self.state_path, self.state)
        return f"Ciclo {self.state.cycle_count}: {valid_records} registros validos"

    def _record_error(self, message: str) -> None:
        self.state.error_count += 1
        self.state.consecutive_errors += 1
        self.state.recent_errors.insert(0, f"{self._now_iso()} {message}")
        self.state.recent_errors = self.state.recent_errors[:10]
        LOGGER.warning("%s", message)

    async def _process_clave(self, clave: str, registros: list[Registro]) -> None:
        now = datetime.now(self.config.tz)
        if clave not in self.state.baseline_claves:
            lines = [f"Linea base {clave}"]
            for registro in registros:
                lines.append(f"{registro.sec}: DIS/CUP {registro.dis}/{registro.cup_total}")
                nrc_state = EstadoNRC(nrc=registro.nrc, clave=clave, last_dis=registro.dis,
                                      last_seen_ts=self._now_iso())
                nrc_state.last_alerted_dis = registro.dis
                self.state.nrcs[registro.nrc] = nrc_state
            self.state.baseline_claves.append(clave)
            if not self._clave_paused(clave):
                await self.notifier.send_message("\n".join(lines))
            save_state(self.state_path, self.state)
            return

        present = {registro.nrc for registro in registros}
        alerts = decidir_alertas(
            self.state,
            registros,
            clave,
            ahora=now,
            cooldown_seconds=self.config.alert_cooldown_seconds,
        )

        for registro in registros:
            old = self.state.nrcs.get(registro.nrc)
            if old is None:
                old = EstadoNRC(nrc=registro.nrc, clave=clave)
            paused = self._pause_active(old) or self._clave_paused(clave)
            old.clave = clave
            old.last_seen_ts = self._now_iso()
            if registro.dis == 0:
                old.last_dis = 0
                old.last_alerted_dis = 0
            else:
                old.last_dis = registro.dis
                if paused:
                    old.last_alerted_dis = registro.dis
            self.state.nrcs[registro.nrc] = old

        for alert in alerts:
            nrc = self.state.nrcs.get(alert.registro.nrc)
            if nrc and self._pause_active(nrc):
                continue
            if self._clave_paused(clave):
                continue
            sent = await self._deliver_pending(alert)
            if sent and nrc:
                nrc.last_alerted_dis = alert.registro.dis
                nrc.last_alert_ts = self._now_iso()

        for nrc in list(self.state.nrcs.values()):
            if nrc.clave == clave and nrc.nrc not in present:
                # Preserve last_dis and alert fields for missing sections.
                nrc.last_seen_ts = nrc.last_seen_ts

        save_state(self.state_path, self.state)

    def _clave_paused(self, clave: str) -> bool:
        pause = self.state.pausados_clave.get(clave)
        if clave not in self.state.pausados_clave:
            return False
        if pause is None:
            return True
        try:
            return datetime.fromisoformat(pause) > datetime.now(self.config.tz)
        except ValueError:
            return False

    async def _deliver_pending(self, alert: Alerta) -> bool:
        telegram_ok, ntfy_ok = await self.notifier.deliver_alert(
            alert,
            detected_at=self._now_iso(),
            include_ntfy=alert.nivel in ("urgent", "high"),
        )
        if telegram_ok or ntfy_ok:
            return True
        self.state.pending_alerts.append({
            "nrc": alert.registro.nrc,
            "clave": alert.registro.clave,
            "nivel": alert.nivel,
            "kind": alert.kind,
            "detected_at": self._now_iso(),
        })
        return False

    async def _handle_deadman(self) -> None:
        threshold = self.config.error_threshold
        if threshold > 0 and self.state.consecutive_errors >= threshold:
            now = datetime.now(self.config.tz)
            cooldown = timedelta(minutes=self.config.error_alert_cooldown_minutes)
            if self._last_error_alert_ts is None or now - self._last_error_alert_ts >= cooldown:
                await self.notifier.send_message(
                    "Advertencia: SIIAU no devolvio registros validos durante "
                    f"{self.state.consecutive_errors} ciclos seguidos."
                )
                self._last_error_alert_ts = now
                self._was_deadman = True
        elif self._was_deadman:
            await self.notifier.send_message("Recuperacion: SIIAU vuelve a devolver registros validos.")
            self._was_deadman = False

    async def _heartbeat(self) -> None:
        now = datetime.now(self.config.tz)
        due = False
        if not self.state.last_heartbeat_ts:
            due = True
        else:
            try:
                last = datetime.fromisoformat(self.state.last_heartbeat_ts)
                due = (now - last).total_seconds() >= self.config.heartbeat_minutes * 60
            except ValueError:
                due = True
        if not due:
            return
        recent = "; ".join(self.state.recent_errors[:5]) or "ninguno"
        objectives = ", ".join(self.state.objetivos) or "ninguno"
        message = (
            f"Heartbeat SIIAU\n"
            f"Claves: {', '.join(self.state.claves) or 'ninguna'}\n"
            f"NRCs vigilados: {len(self.state.nrcs)} | Objetivo: {objectives}\n"
            f"Errores recientes: {recent}\n"
            f"Ultimo chequeo exitoso: {self.state.successful_check_ts or 'ninguno'}"
        )
        await self.notifier.send_message(message, silent=True)
        self.state.last_heartbeat_ts = now.isoformat(timespec="seconds")
