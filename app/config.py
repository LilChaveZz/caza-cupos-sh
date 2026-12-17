from __future__ import annotations

import os
from dataclasses import dataclass
from zoneinfo import ZoneInfo

NRC_RE = __import__("re").compile(r"^\d{5,6}$")
CLAVE_RE = __import__("re").compile(r"^[A-Z]{1,2}\d{3,4}$")


class ConfigError(ValueError):
    pass


def _int(name: str, default: int) -> int:
    raw = os.getenv(name, str(default))
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} debe ser un entero") from exc
    if value < 0:
        raise ConfigError(f"{name} no puede ser negativo")
    return value


def _float(name: str, default: float) -> float:
    raw = os.getenv(name, str(default))
    try:
        value = float(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} debe ser un numero") from exc
    if value < 0:
        raise ConfigError(f"{name} no puede ser negativo")
    return value


@dataclass(frozen=True)
class Config:
    telegram_bot_token: str
    telegram_chat_id: int
    siiau_ciclo: str
    siiau_centro: str
    siiau_claves: tuple[str, ...]
    poll_interval_seconds: int
    jitter_min_seconds: float
    jitter_max_seconds: float
    cycle_max_seconds: int
    alert_cooldown_seconds: int
    heartbeat_minutes: int
    error_threshold: int
    error_alert_cooldown_minutes: int
    ntfy_url: str
    healthcheck_url: str
    tz_name: str
    tz: ZoneInfo
    log_level: str = "INFO"

    @classmethod
    def from_env(cls, require_telegram: bool = True) -> "Config":
        token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
        chat_raw = os.getenv("TELEGRAM_CHAT_ID", "").strip()
        if require_telegram:
            if not token:
                raise ConfigError("TELEGRAM_BOT_TOKEN es obligatorio")
            if not chat_raw:
                raise ConfigError("TELEGRAM_CHAT_ID es obligatorio")
        chat_id = 0
        if chat_raw:
            try:
                chat_id = int(chat_raw)
            except ValueError as exc:
                raise ConfigError("TELEGRAM_CHAT_ID debe ser entero") from exc

        ciclo = os.getenv("SIIAU_CICLO", "").strip()
        centro = os.getenv("SIIAU_CENTRO", "").strip().upper()
        if not ciclo:
            raise ConfigError("SIIAU_CICLO es obligatorio")
        if not centro:
            raise ConfigError("SIIAU_CENTRO es obligatorio")

        claves = tuple(
            v.strip().upper()
            for v in os.getenv("SIIAU_CLAVES", "").split(",")
            if v.strip()
        )
        if require_telegram:
            if not claves:
                raise ConfigError("SIIAU_CLAVES debe contener al menos una clave")
            for clave in claves:
                if not CLAVE_RE.fullmatch(clave):
                    raise ConfigError(f"SIIAU_CLAVES contiene clave invalida: {clave}")

        jitter_min = _float("JITTER_MIN_SECONDS", 1.5)
        jitter_max = _float("JITTER_MAX_SECONDS", 3.5)
        if jitter_min > jitter_max:
            raise ConfigError("JITTER_MIN_SECONDS no puede ser mayor que JITTER_MAX_SECONDS")

        tz_name = os.getenv("TZ", "America/Mexico_City")
        try:
            tz = ZoneInfo(tz_name)
        except Exception as exc:
            raise ConfigError(f"TZ invalida: {tz_name}") from exc

        return cls(
            telegram_bot_token=token,
            telegram_chat_id=chat_id,
            siiau_ciclo=ciclo,
            siiau_centro=centro,
            siiau_claves=claves,
            poll_interval_seconds=_int("POLL_INTERVAL_SECONDS", 30),
            jitter_min_seconds=jitter_min,
            jitter_max_seconds=jitter_max,
            cycle_max_seconds=_int("CYCLE_MAX_SECONDS", 90),
            alert_cooldown_seconds=_int("ALERT_COOLDOWN_SECONDS", 120),
            heartbeat_minutes=_int("HEARTBEAT_MINUTES", 90),
            error_threshold=_int("ERROR_THRESHOLD", 4),
            error_alert_cooldown_minutes=_int("ERROR_ALERT_COOLDOWN_MINUTES", 30),
            ntfy_url=os.getenv("NTFY_URL", "").strip(),
            healthcheck_url=os.getenv("HEALTHCHECK_URL", "").strip(),
            tz_name=tz_name,
            tz=tz,
            log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
        )
