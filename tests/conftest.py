"""Never use the local user's configuration for mocked tests."""

import pytest


@pytest.fixture(autouse=True)
def isolated_config(request, monkeypatch, tmp_path):
    if request.module.__name__.endswith("test_sdk_integration"):
        return
    monkeypatch.setattr("choo.config.user_config_dir", lambda app: str(tmp_path / app))
    monkeypatch.delenv("CHOO_AUTH", raising=False)
    monkeypatch.delenv("RTT_AUTH", raising=False)
