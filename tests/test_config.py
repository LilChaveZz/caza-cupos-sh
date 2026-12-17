import pytest

from app.config import Config, ConfigError


def test_invalid_jitter(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JITTER_MIN_SECONDS", "4")
    monkeypatch.setenv("JITTER_MAX_SECONDS", "3")
    monkeypatch.setenv("SIIAU_CICLO", "202710")
    monkeypatch.setenv("SIIAU_CENTRO", "D")
    with pytest.raises(ConfigError):
        Config.from_env(require_telegram=False)
