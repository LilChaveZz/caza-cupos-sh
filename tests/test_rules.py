from datetime import datetime
from zoneinfo import ZoneInfo

from app.models import Alerta, Estado, EstadoNRC, Registro
from app.rules import decidir_alertas


def registro(nrc: str = "279088", dis: int = 1) -> Registro:
    return Registro(nrc, "V0727", "CONTROL", "D01", 8, 20, dis)


def test_zero_to_one() -> None:
    state = Estado(nrcs={"279088": EstadoNRC("279088", "V0727", last_dis=0, last_alerted_dis=0)},
                   claves=["V0727"], baseline_claves=["V0727"])
    alerts = decidir_alertas(state, [registro(dis=1)], "V0727", datetime.now(ZoneInfo("UTC")))
    assert alerts and alerts[0].nivel == "high"


def test_new_section() -> None:
    state = Estado(claves=["V0727"], baseline_claves=["V0727"])
    alerts = decidir_alertas(state, [registro(dis=1)], "V0727", datetime.now(ZoneInfo("UTC")))
    assert alerts[0].kind == "new_section"


def test_baseline_no_alert() -> None:
    state = Estado(claves=["V0727"])
    alerts = decidir_alertas(state, [registro(dis=1)], "V0727", datetime.now(ZoneInfo("UTC")))
    assert alerts == []


def test_cooldown_suppresses() -> None:
    now = datetime.now(ZoneInfo("UTC"))
    old = EstadoNRC("279088", "V0727", last_dis=0, last_alerted_dis=0,
                    last_alert_ts=now.isoformat())
    state = Estado(nrcs={"279088": old}, claves=["V0727"], baseline_claves=["V0727"])
    alerts = decidir_alertas(state, [registro(dis=1)], "V0727", now, cooldown_seconds=120)
    assert alerts == []


def test_pause_suppresses_new_nrc_and_expired_pause_does_not() -> None:
    now = datetime.now(ZoneInfo("UTC"))
    paused = Estado(
        claves=["V0727"],
        baseline_claves=["V0727"],
        pausados_clave={"V0727": None},
    )
    assert decidir_alertas(paused, [registro()], "V0727", now) == []

    resumed = Estado(
        claves=["V0727"],
        baseline_claves=["V0727"],
        pausados_clave={"V0727": (now.replace(year=now.year - 1)).isoformat()},
    )
    alerts = decidir_alertas(resumed, [registro()], "V0727", now)
    assert len(alerts) == 1
