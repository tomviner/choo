"""Configuration management using XDG base directories.

Config is stored as a flat JSON object with dotted keys:
    alias.home = HIB
    alias.work = MOG
    next.count = 5
"""

import json
import os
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


def get_auth() -> str | None:
    """Read a private refresh token from the environment or configuration."""
    value = os.environ.get("CHOO_AUTH") or os.environ.get("RTT_AUTH")
    path = _config_dir() / "auth"
    if not value and path.exists():
        value = path.read_text().strip()
    if value and (":" in value or any(c.isspace() for c in value)):
        return None
    return value or None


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
