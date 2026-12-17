import asyncio
from pathlib import Path

import httpx

from app.config import Config
from app.models import Estado, EstadoNRC, Registro
from app.monitor import Monitor


class FakeNotifier:
    def __init__(self) -> None:
        self.messages: list[str] = []
        self.alerts: list[object] = []

    async def send_message(self, message: str, silent: bool = False) -> bool:
        self.messages.append(message)
        return True

    async def deliver_alert(self, *args: object, **kwargs: object) -> tuple[bool, bool]:
        self.alerts.append(args[0])
        return True, False


def _config(monkeypatch) -> Config:
    monkeypatch.setenv("SIIAU_CICLO", "202710")
    monkeypatch.setenv("SIIAU_CENTRO", "D")
    return Config.from_env(require_telegram=False)


def test_baseline_does_not_alert_existing_availability(tmp_path: Path, monkeypatch) -> None:
    async def run() -> None:
        config = _config(monkeypatch)
        state = Estado(claves=["V0727"])
        notifier = FakeNotifier()
        client = httpx.AsyncClient()
        monitor = Monitor(config, state, tmp_path / "state.json", notifier, client)
        registro = Registro("279088", "V0727", "CONTROL", "D01", 8, 20, 3)
        try:
            await monitor._process_clave("V0727", [registro])
            assert state.nrcs["279088"].last_dis == 3
            assert state.nrcs["279088"].last_alerted_dis == 3

            await monitor._process_clave("V0727", [registro])
            assert notifier.alerts == []
        finally:
            await client.aclose()

    asyncio.run(run())


def test_paused_availability_is_not_alerted_after_resume(
    tmp_path: Path, monkeypatch
) -> None:
    async def run() -> None:
        config = _config(monkeypatch)
        state = Estado(
            claves=["V0727"],
            baseline_claves=["V0727"],
            nrcs={
                "279088": EstadoNRC(
                    "279088", "V0727", last_dis=3, last_alerted_dis=3
                )
            },
            pausados_clave={"V0727": None},
        )
        notifier = FakeNotifier()
        client = httpx.AsyncClient()
        monitor = Monitor(config, state, tmp_path / "state.json", notifier, client)
        registro = Registro("279088", "V0727", "CONTROL", "D01", 8, 20, 5)
        try:
            await monitor._process_clave("V0727", [registro])
            assert state.nrcs["279088"].last_dis == 5
            assert state.nrcs["279088"].last_alerted_dis == 5
            assert notifier.alerts == []

            state.pausados_clave.clear()
            await monitor._process_clave("V0727", [registro])
            assert notifier.alerts == []
        finally:
            await client.aclose()

    asyncio.run(run())
