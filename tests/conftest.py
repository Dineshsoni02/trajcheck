import socket
from pathlib import Path
from typing import Any, NoReturn

import pytest

pytest_plugins = ["pytester"]


@pytest.fixture(autouse=True)
def ledger(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Where the example tools write their real actions."""
    path = tmp_path / "ledger.jsonl"
    monkeypatch.setenv("SHOP_LEDGER", str(path))
    return path


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """T-NET-01: every test in the suite runs without a network."""

    def refuse(*args: Any, **kwargs: Any) -> NoReturn:
        raise AssertionError("trajcheck must never use the network")

    for name in ("connect", "connect_ex", "sendto"):
        monkeypatch.setattr(socket.socket, name, refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
