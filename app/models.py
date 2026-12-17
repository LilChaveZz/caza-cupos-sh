from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


@dataclass(frozen=True)
class Registro:
    nrc: str
    clave: str
    materia: str
    sec: str
    cr: int
    cup_total: int
    dis: int
    horarios: tuple[str, ...] = ()
    profesor: Optional[str] = None


@dataclass(frozen=True)
class Alerta:
    registro: Registro
    nivel: str
    kind: str = "availability"
    message: str = ""


@dataclass
class EstadoNRC:
    nrc: str
    clave: str
    last_dis: int = 0
    last_alerted_dis: int = 0
    last_alert_ts: Optional[str] = None
    last_seen_ts: Optional[str] = None
    objetivo: bool = False
    pause_until: Optional[str] = None
    pause_indefinite: bool = False


@dataclass
class Estado:
    version: int = 1
    claves: list[str] = field(default_factory=list)
    nrcs: dict[str, EstadoNRC] = field(default_factory=dict)
    objetivos: list[str] = field(default_factory=list)
    pausados_clave: dict[str, Optional[str]] = field(default_factory=dict)
    pausados_nrc: dict[str, Optional[str]] = field(default_factory=dict)
    cycle_count: int = 0
    error_count: int = 0
    successful_check_ts: Optional[str] = None
    last_heartbeat_ts: Optional[str] = None
    consecutive_errors: int = 0
    recent_errors: list[str] = field(default_factory=list)
    pending_alerts: list[dict] = field(default_factory=list)
    baseline_claves: list[str] = field(default_factory=list)
