from __future__ import annotations

from datetime import datetime
from typing import Iterable, Mapping

from .models import Alerta, Estado, EstadoNRC, Registro


def _until_active(until_value: str | None, now: datetime) -> bool:
    if until_value is None:
        return True
    try:
        until = datetime.fromisoformat(until_value)
        if until.tzinfo is None and now.tzinfo is not None:
            until = until.replace(tzinfo=now.tzinfo)
        elif until.tzinfo is not None and now.tzinfo is not None:
            until = until.astimezone(now.tzinfo)
        return until > now
    except (TypeError, ValueError):
        return False


def _pause_active(nrc_state: EstadoNRC | None, clave: str, state: Estado | None, now: datetime) -> bool:
    if nrc_state and nrc_state.pause_indefinite:
        return True
    if nrc_state and nrc_state.pause_until and _until_active(nrc_state.pause_until, now):
        return True
    if state:
        if clave in state.pausados_clave and _until_active(state.pausados_clave[clave], now):
            return True
        if (
            nrc_state
            and nrc_state.nrc in state.pausados_nrc
            and _until_active(state.pausados_nrc[nrc_state.nrc], now)
        ):
            return True
    return False


def _cooldown_active(nrc_state: EstadoNRC | None, now: datetime, cooldown_seconds: int) -> bool:
    if cooldown_seconds <= 0 or nrc_state is None or not nrc_state.last_alert_ts:
        return False
    try:
        last = datetime.fromisoformat(nrc_state.last_alert_ts)
        if now.tzinfo is not None:
            last = last.astimezone(now.tzinfo)
        return (now - last).total_seconds() < cooldown_seconds
    except (TypeError, ValueError):
        return False


def decidir_alertas(
    estado_previo: Estado | Mapping[str, EstadoNRC] | None,
    lectura: Iterable[Registro],
    clave: str = "",
    ahora: datetime | None = None,
    cooldown_seconds: int = 0,
) -> list[Alerta]:
    """Decide alerts without mutating state or consulting external services."""
    now = ahora or datetime.now().astimezone()
    state = estado_previo if isinstance(estado_previo, Estado) else None
    previous: Mapping[str, EstadoNRC]
    if isinstance(estado_previo, Estado):
        previous = estado_previo.nrcs
    elif isinstance(estado_previo, Mapping):
        previous = estado_previo
    else:
        previous = {}

    baseline = state is not None and clave in state.baseline_claves
    alertas: list[Alerta] = []
    for registro in lectura:
        old = previous.get(registro.nrc)
        if _pause_active(old, clave or registro.clave, state, now):
            continue

        if baseline is False:
            continue

        if old is None:
            if registro.dis > 0:
                nivel = "urgent" if state is not None and registro.nrc in state.objetivos else "high"
                alertas.append(Alerta(registro, nivel, "new_section"))
            else:
                alertas.append(Alerta(registro, "normal", "new_section"))
            continue

        if registro.dis == 0:
            continue
        if old.last_dis == 0:
            if _cooldown_active(old, now, cooldown_seconds):
                continue
            nivel = "urgent" if state is not None and registro.nrc in state.objetivos else "high"
            alertas.append(Alerta(registro, nivel, "availability"))
        elif registro.dis > old.last_alerted_dis and registro.dis > 0:
            nivel = "urgent" if state is not None and registro.nrc in state.objetivos else "high"
            alertas.append(Alerta(registro, nivel, "availability"))
    return alertas
