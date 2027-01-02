"""Configuration management using XDG base directories.

Config is stored as a flat JSON object with dotted keys:
    alias.home = HIB
    alias.work = MOG
    next.count = 5
"""

import json
import os
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile

from platformdirs import user_config_dir


RESERVED_ALIAS_NAMES = {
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
DEFAULT_COUNT = 5

_APP_NAME = "choo"


def _config_dir() -> Path:
    return Path(user_config_dir(_APP_NAME))


def _config_file() -> Path:
    return _config_dir() / "config.json"


def _load_config() -> dict[str, str]:
    """Load the config file."""
    path = _config_file()
    if path.exists():
        return json.loads(path.read_text())
    # Migrate from old aliases.json if it exists
    old = _config_dir() / "aliases.json"
    if old.exists():
        aliases = json.loads(old.read_text())
        return {f"alias.{k}": v for k, v in aliases.items()}
    return {}


def _save_config(config: dict[str, str]) -> None:
    """Save the config file."""
    config_dir = _config_dir()
    config_dir.mkdir(parents=True, exist_ok=True)
    _config_file().write_text(json.dumps(config, indent=2) + "\n")


def _key(key: str) -> str:
    return key.lower() if key.startswith("alias.") else key


def config_get(key: str) -> str | None:
    """Read the same effective value used by station resolution."""
    return config_list().get(_key(key))


def _remove_variants(config: dict[str, str], key: str) -> None:
    for saved in list(config):
        if _key(saved) == _key(key):
            del config[saved]


def config_set(key: str, value: str) -> None:
    """Set a config value."""
    if key.startswith("alias."):
        alias_name = key[6:]
        if alias_name.lower() in RESERVED_ALIAS_NAMES:
            raise ValueError(
                f"'{alias_name}' is a reserved command name. "
                f"Choose a different alias name."
            )
        value = value.upper()
    config = _load_config()
    _remove_variants(config, key)
    config[_key(key)] = value
    _save_config(config)


def config_unset(key: str) -> None:
    """Remove a config value."""
    config = _load_config()
    _remove_variants(config, key)
    _save_config(config)


def config_list() -> dict[str, str]:
    """Get all config values, with env var overrides applied."""
    saved = _load_config()
    # Preserve the previously working lowercase spelling on a collision.
    config = {_key(k): saved.get(_key(k), v) for k, v in saved.items()}
    # Overlay env aliases
    prefix = "CHOO_ALIAS_"
    for env_key, env_val in os.environ.items():
        if env_key.startswith(prefix) and env_val.strip():
            name = env_key[len(prefix) :].lower()
            config[f"alias.{name}"] = env_val
    return config


# Convenience functions used by the rest of the app


@dataclass(frozen=True)
class AuthIssue:
    """An unusable environment credential ignored by Choo."""

    var: str
    kind: str


@dataclass(frozen=True)
class AuthResolution:
    """Effective RTT token, its source, and any ignored environment overrides."""

    token: str | None
    source: str | None
    ignored: tuple[AuthIssue, ...] = ()


def _token_issue(value: str) -> str | None:
    if ":" in value:
        return "legacy"
    if (
        not value.isascii()
        or not value.isprintable()
        or any(c.isspace() for c in value)
    ):
        return "malformed"
    return None


def resolve_auth() -> AuthResolution:
    """Resolve the effective RTT token, ignoring empty or unusable env overrides."""
    ignored: list[AuthIssue] = []
    for var in ("CHOO_AUTH", "RTT_AUTH"):
        raw = os.environ.get(var)
        if not raw or not raw.strip():
            continue
        if issue := _token_issue(raw):
            ignored.append(AuthIssue(var, issue))
            continue
        return AuthResolution(raw, var, tuple(ignored))
    path = _config_dir() / "auth"
    if path.exists():
        saved = path.read_text().strip()
        if saved and _token_issue(saved) is None:
            return AuthResolution(saved, "saved", tuple(ignored))
    return AuthResolution(None, None, tuple(ignored))


def _issue_label(issue: AuthIssue) -> str:
    return (
        "old username:password format"
        if issue.kind == "legacy"
        else "invalid token format"
    )


def format_ignored_auth(
    issues: tuple[AuthIssue, ...], *, source: str | None = None
) -> str:
    """Explain ignored environment credentials without revealing their values."""
    details = " and ".join(f"{i.var} ({_issue_label(i)})" for i in issues)
    if source is not None:
        target = "saved token" if source == "saved" else source
        return f"Warning: ignoring {details}; using {target}."
    unset = " ".join(f"-u {i.var}" for i in issues)
    return (
        f"Ignoring {details}; Choo needs an RTT portal token.\n"
        f"Run choo auth to save a token, or bypass it once:\n"
        f"  env {unset} choo ..."
    )


def get_auth() -> str | None:
    """Read a private refresh token from the environment or configuration."""
    return resolve_auth().token


def save_token(token: str) -> None:
    """Replace only after verification; never create a world-readable file."""
    folder = _config_dir()
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", dir=folder, delete=False) as f:
        f.write(token)
    Path(f.name).replace(folder / "auth")


def get_aliases() -> dict[str, str]:
    """Get all aliases as a plain dict."""
    all_config = config_list()
    return {k[6:]: v for k, v in all_config.items() if k.startswith("alias.")}


def get_default_count() -> int:
    """Get the default count for the next command."""
    val = config_get("next.count")
    if val is not None:
        try:
            count = int(val)
            if count > 0:
                return count
        except ValueError:
            pass
    return DEFAULT_COUNT
