import subprocess
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol
from urllib.parse import urlsplit


class NextcloudError(Exception):
    """An integration failure with a message safe to log."""


class ConfigurationError(NextcloudError):
    pass


class CredentialProvider(Protocol):
    def get_password(self) -> str: ...


@dataclass(frozen=True, repr=False)
class PassCredentialProvider:
    entry: str

    def get_password(self) -> str:
        if not self.entry or self.entry.startswith("-") or "\x00" in self.entry:
            raise ConfigurationError("Invalid password-store entry.")
        try:
            result = subprocess.run(
                ["pass", "show", self.entry],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                stdin=subprocess.DEVNULL,
                text=True,
                timeout=15,
                check=True,
            )
        except (OSError, ValueError, subprocess.SubprocessError):
            raise ConfigurationError("Could not read the local credential.") from None
        lines = result.stdout.splitlines()
        if not lines or not lines[0].strip():
            raise ConfigurationError("The password-store entry is empty.")
        return lines[0]


@dataclass(frozen=True, repr=False)
class NextcloudConfig:
    server_url: str
    username: str

    def __post_init__(self):
        try:
            url = urlsplit(self.server_url)
            valid = (
                url.scheme == "https"
                and bool(url.hostname)
                and url.username is None
                and url.password is None
                and url.port != 0
                and not any(char in self.server_url for char in "?#\\")
                and not any(char.isspace() or ord(char) < 32 for char in self.server_url)
            )
        except (TypeError, ValueError):
            valid = False
        if not valid:
            raise ConfigurationError("Use an HTTPS Nextcloud base URL without credentials or URL parameters.")
        if not self.username or ":" in self.username:
            raise ConfigurationError("Invalid Nextcloud username.")
        if any(ord(char) < 32 or ord(char) == 127 for char in self.username):
            raise ConfigurationError("Invalid Nextcloud username.")


def load_config(path: Path) -> tuple[NextcloudConfig, PassCredentialProvider]:
    try:
        with path.open("rb") as source:
            data = tomllib.load(source)
        if set(data) != {"server_url", "username", "pass_entry"}:
            raise ValueError
        if not all(isinstance(value, str) for value in data.values()):
            raise ValueError
        return NextcloudConfig(data["server_url"], data["username"]), PassCredentialProvider(data["pass_entry"])
    except (OSError, ValueError):
        raise ConfigurationError("Could not read the Nextcloud configuration.") from None
