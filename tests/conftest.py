from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def ledger(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Where the example tools write their real actions."""
    path = tmp_path / "ledger.jsonl"
    monkeypatch.setenv("SHOP_LEDGER", str(path))
    return path
