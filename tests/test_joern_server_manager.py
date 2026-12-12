"""Reactivation reports why a reload failed."""

from unittest.mock import MagicMock

import pytest

from src.config import load_config
from src.models import CPGLoadResult
from src.services import joern_server_manager


def test_reactivate_failure_names_the_load_outcome(monkeypatch):
    monkeypatch.setattr(joern_server_manager.docker, "from_env", MagicMock())
    manager = joern_server_manager.JoernServerManager(config=load_config())
    monkeypatch.setattr(manager, "reload_with_retry", lambda h, p: CPGLoadResult("timeout"))

    with pytest.raises(RuntimeError, match="timeout"):
        manager.reactivate("abc123", "/playground/cpgs/abc123/cpg.bin")
