import json
from pathlib import Path

from app.models import Estado
from app.state import load_state, save_state


def test_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "state.json"
    state = Estado(claves=["V0727"], cycle_count=3)
    save_state(path, state)
    loaded, corrupt = load_state(path)
    assert not corrupt
    assert loaded.claves == ["V0727"]
    assert loaded.cycle_count == 3


def test_corrupt_renamed(tmp_path: Path) -> None:
    path = tmp_path / "state.json"
    path.write_text("{bad", encoding="utf-8")
    state, corrupt = load_state(path)
    assert corrupt
    assert state.version == 1
    assert not path.exists()
    assert list(tmp_path.glob("state.json.corrupt-*"))
