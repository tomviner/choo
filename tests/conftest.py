"""Never use the local user's configuration for mocked tests."""

import pytest


@pytest.fixture(autouse=True)
def isolated_config(request, monkeypatch, tmp_path):
    if request.module.__name__.endswith("test_sdk_integration"):
        return
    monkeypatch.setattr("choo.config._config_dir", lambda: tmp_path / "choo")
    monkeypatch.delenv("CHOO_AUTH", raising=False)
    monkeypatch.delenv("RTT_AUTH", raising=False)
