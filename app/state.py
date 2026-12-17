from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path
from typing import Any

from .models import Estado, EstadoNRC


def _state_dict(state: Estado) -> dict[str, Any]:
    return {
        "version": state.version,
        "claves": state.claves,
        "nrcs": {n: vars(s) for n, s in state.nrcs.items()},
        "objetivos": state.objetivos,
        "pausados_clave": state.pausados_clave,
        "pausados_nrc": state.pausados_nrc,
        "cycle_count": state.cycle_count,
        "error_count": state.error_count,
        "successful_check_ts": state.successful_check_ts,
        "last_heartbeat_ts": state.last_heartbeat_ts,
        "consecutive_errors": state.consecutive_errors,
        "recent_errors": state.recent_errors,
        "pending_alerts": state.pending_alerts,
        "baseline_claves": state.baseline_claves,
    }


def save_state(path: str | Path, state: Estado) -> None:
    import json

    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(target.name + ".tmp")
    with temp.open("w", encoding="utf-8") as handle:
        json.dump(_state_dict(state), handle, ensure_ascii=False, indent=2)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temp, target)


def load_state(path: str | Path) -> tuple[Estado, str | None]:
    import json

    target = Path(path)
    if not target.exists():
        return Estado(), None
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or data.get("version") != 1:
            raise ValueError("version de estado invalida")
        nrcs = {
            n: EstadoNRC(
                nrc=n,
                clave=d.get("clave", ""),
                last_dis=int(d.get("last_dis", 0)),
                last_alerted_dis=int(d.get("last_alerted_dis", 0)),
                last_alert_ts=d.get("last_alert_ts"),
                last_seen_ts=d.get("last_seen_ts"),
                objetivo=bool(d.get("objetivo", n in data.get("objetivos", []))),
                pause_until=d.get("pause_until"),
                pause_indefinite=bool(d.get("pause_indefinite", False)),
            )
            for n, d in data.get("nrcs", {}).items()
        }
        state = Estado(
            version=1,
            claves=list(data.get("claves", [])),
            nrcs=nrcs,
            objetivos=list(data.get("objetivos", [])),
            pausados_clave=dict(data.get("pausados_clave", {})),
            pausados_nrc=dict(data.get("pausados_nrc", {})),
            cycle_count=int(data.get("cycle_count", 0)),
            error_count=int(data.get("error_count", 0)),
            successful_check_ts=data.get("successful_check_ts"),
            last_heartbeat_ts=data.get("last_heartbeat_ts"),
            consecutive_errors=int(data.get("consecutive_errors", 0)),
            recent_errors=list(data.get("recent_errors", [])),
            pending_alerts=list(data.get("pending_alerts", [])),
            baseline_claves=list(data.get("baseline_claves", [])),
        )
        return state, None
    except Exception as exc:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        corrupt = target.with_name(f"{target.name}.corrupt-{stamp}")
        os.replace(target, corrupt)
        return Estado(), str(corrupt)
