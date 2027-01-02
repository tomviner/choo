"""Tests for choo.config module."""

import json

import pytest

from choo.config import (
    RESERVED_ALIAS_NAMES,
    AuthIssue,
    config_get,
    config_list,
    config_set,
    config_unset,
    format_ignored_auth,
    get_aliases,
    get_auth,
    get_default_count,
    resolve_auth,
)


@pytest.fixture(autouse=True)
def _isolate_config(monkeypatch, tmp_path):
    """Use tmp_path as XDG config dir and clear relevant env vars."""
    monkeypatch.setattr("choo.config._config_dir", lambda: tmp_path / "choo")
    monkeypatch.delenv("CHOO_AUTH", raising=False)
    monkeypatch.delenv("RTT_AUTH", raising=False)
    for key in list(k for k in __import__("os").environ if k.startswith("CHOO_ALIAS_")):
        monkeypatch.delenv(key, raising=False)


class TestGetAuth:
    def test_choo_auth_env(self, monkeypatch):
        monkeypatch.setenv("CHOO_AUTH", "user")
        assert get_auth() == "user"

    def test_rtt_auth_fallback(self, monkeypatch):
        monkeypatch.setenv("RTT_AUTH", "rttuser")
        assert get_auth() == "rttuser"

    def test_choo_auth_takes_precedence(self, monkeypatch):
        monkeypatch.setenv("CHOO_AUTH", "choo")
        monkeypatch.setenv("RTT_AUTH", "rtt")
        assert get_auth() == "choo"

    def test_config_file_fallback(self, tmp_path):
        config_dir = tmp_path / "choo"
        config_dir.mkdir(parents=True)
        (config_dir / "auth").write_text("fileuser\n")
        assert get_auth() == "fileuser"

    def test_no_auth_returns_none(self):
        assert get_auth() is None

    @pytest.mark.parametrize("blank", ["", "   "])
    def test_empty_env_falls_back_silently_to_saved(self, monkeypatch, tmp_path, blank):
        config_dir = tmp_path / "choo"
        config_dir.mkdir(parents=True)
        (config_dir / "auth").write_text("saved-tok\n")
        monkeypatch.setenv("CHOO_AUTH", blank)
        monkeypatch.setenv("RTT_AUTH", blank)
        resolved = resolve_auth()
        assert resolved.token == "saved-tok"
        assert resolved.source == "saved"
        assert resolved.ignored == ()

    def test_legacy_rtt_auth_ignored_when_saved_exists(self, monkeypatch, tmp_path):
        config_dir = tmp_path / "choo"
        config_dir.mkdir(parents=True)
        (config_dir / "auth").write_text("saved-tok")
        monkeypatch.setenv("CHOO_AUTH", "")
        monkeypatch.setenv("RTT_AUTH", "dummyuser:dummypass")
        resolved = resolve_auth()
        assert resolved.token == "saved-tok"
        assert resolved.source == "saved"
        assert resolved.ignored == (AuthIssue("RTT_AUTH", "legacy"),)
        msg = format_ignored_auth(resolved.ignored, source=resolved.source)
        assert "RTT_AUTH" in msg
        assert "old username:password format" in msg
        assert "saved token" in msg
        assert "dummyuser" not in msg and "dummypass" not in msg

    @pytest.mark.parametrize("bad", ["bad token", "tok\nen", "päss"])
    def test_malformed_choo_auth_falls_back_to_rtt_auth(self, monkeypatch, bad):
        monkeypatch.setenv("CHOO_AUTH", bad)
        monkeypatch.setenv("RTT_AUTH", "good-rtt-token")
        resolved = resolve_auth()
        assert resolved.token == "good-rtt-token"
        assert resolved.source == "RTT_AUTH"
        assert resolved.ignored == (AuthIssue("CHOO_AUTH", "malformed"),)
        msg = format_ignored_auth(resolved.ignored, source=resolved.source)
        assert "CHOO_AUTH" in msg
        assert "invalid token format" in msg
        assert "RTT_AUTH" in msg
        assert bad not in msg

    def test_unusable_env_without_saved_token(self, monkeypatch):
        monkeypatch.setenv("CHOO_AUTH", "bad token")
        monkeypatch.setenv("RTT_AUTH", "dummyuser:dummypass")
        resolved = resolve_auth()
        assert resolved.token is None
        assert resolved.source is None
        assert resolved.ignored == (
            AuthIssue("CHOO_AUTH", "malformed"),
            AuthIssue("RTT_AUTH", "legacy"),
        )
        msg = format_ignored_auth(resolved.ignored)
        assert "CHOO_AUTH" in msg and "RTT_AUTH" in msg
        assert "old username:password format" in msg
        assert "env -u CHOO_AUTH -u RTT_AUTH choo ..." in msg
        assert "dummyuser" not in msg and "bad token" not in msg

    @pytest.mark.parametrize("content", ["", "   ", "user:pass", "bad token"])
    def test_unusable_saved_file_is_not_returned(self, tmp_path, content):
        config_dir = tmp_path / "choo"
        config_dir.mkdir(parents=True)
        (config_dir / "auth").write_text(content)
        resolved = resolve_auth()
        assert resolved.token is None and resolved.source is None


class TestConfigGetSet:
    def test_set_and_get(self, tmp_path):
        config_set("next.count", "5")
        assert config_get("next.count") == "5"

    def test_get_missing_returns_none(self):
        assert config_get("nonexistent.key") is None

    def test_alias_set_uppercases(self, tmp_path):
        config_set("alias.home", "hib")
        assert config_get("alias.home") == "HIB"

    def test_alias_env_overrides(self, monkeypatch):
        config_set("alias.home", "HIB")
        monkeypatch.setenv("CHOO_ALIAS_HOME", "BTN")
        assert config_get("alias.home") == "BTN"

    def test_reserved_alias_raises(self):
        with pytest.raises(ValueError, match="reserved"):
            config_set("alias.config", "HIB")

    def test_all_reserved_names(self):
        assert RESERVED_ALIAS_NAMES == {
            "next",
            "board",
            "service",
            "config",
            "auth",
            "stations",
            "demo",
            "watch",
            "help",
        }


class TestConfigUnset:
    def test_unset_existing(self):
        config_set("alias.home", "HIB")
        config_unset("alias.home")
        assert config_get("alias.home") is None

    def test_unset_nonexistent(self):
        config_unset("nonexistent.key")  # should not raise


class TestConfigList:
    def test_lists_all(self):
        config_set("alias.home", "HIB")
        config_set("alias.work", "MOG")
        config_set("next.count", "5")
        items = config_list()
        assert items["alias.home"] == "HIB"
        assert items["alias.work"] == "MOG"
        assert items["next.count"] == "5"

    def test_env_aliases_overlay(self, monkeypatch):
        config_set("alias.home", "HIB")
        monkeypatch.setenv("CHOO_ALIAS_HOME", "BTN")
        items = config_list()
        assert items["alias.home"] == "BTN"

    def test_empty_config(self):
        assert config_list() == {}


class TestGetAliases:
    def test_from_config(self):
        config_set("alias.home", "HIB")
        config_set("alias.work", "MOG")
        aliases = get_aliases()
        assert aliases == {"home": "HIB", "work": "MOG"}

    def test_env_override(self, monkeypatch):
        config_set("alias.home", "HIB")
        monkeypatch.setenv("CHOO_ALIAS_HOME", "BTN")
        assert get_aliases()["home"] == "BTN"

    def test_migrates_old_aliases_json(self, tmp_path):
        """Old aliases.json is migrated to config.json format."""
        config_dir = tmp_path / "choo"
        config_dir.mkdir(parents=True)
        (config_dir / "aliases.json").write_text(json.dumps({"home": "HIB"}))
        aliases = get_aliases()
        assert aliases["home"] == "HIB"


class TestGetDefaultCount:
    def test_default(self):
        assert get_default_count() == 5

    def test_configured(self):
        config_set("next.count", "10")
        assert get_default_count() == 10

    def test_invalid_value_returns_default(self):
        config_set("next.count", "-2")
        assert get_default_count() == 5
        config_set("next.count", "abc")
        assert get_default_count() == 5


def test_alias_case_and_blank_override(monkeypatch):
    from choo.resolve import resolve_station

    config_set("alias.Home", "pad")
    monkeypatch.setenv("CHOO_ALIAS_HOME", "")
    assert config_get("alias.HOME") == get_aliases()["home"] == "PAD"
    assert resolve_station("Home") == resolve_station("home") == "PAD"
    monkeypatch.setenv("CHOO_ALIAS_HOME", "KGX")
    assert config_get("alias.Home") == resolve_station("HOME") == "KGX"
    monkeypatch.delenv("CHOO_ALIAS_HOME")
    config_unset("alias.HOME")
    assert not get_aliases()


@pytest.mark.parametrize("legacy", [True, False])
def test_saved_mixed_case_aliases(tmp_path, legacy):
    folder = tmp_path / "choo"
    folder.mkdir()
    path = folder / ("aliases.json" if legacy else "config.json")
    original = {"home": "PAD", "Home": "BTN", "Work": "KGX"}
    values = original if legacy else {f"alias.{k}": v for k, v in original.items()}
    path.write_text(json.dumps(values))
    assert get_aliases() == {"home": "PAD", "work": "KGX"}
    assert json.loads(path.read_text()) == values
    config_set("next.count", "3")
    config_set("alias.WORK", "WAT")
    assert config_get("alias.work") == "WAT"
    config_unset("alias.Home")
    assert get_aliases() == {"work": "WAT"}
