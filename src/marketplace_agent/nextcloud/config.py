import os
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import urlsplit


class NextcloudError(Exception):
    """An integration failure with a message safe to log."""


class ConfigurationError(NextcloudError):
    pass


class CredentialProvider(Protocol):
    def get_password(self) -> str: ...


def _required_environment(name: str) -> str:
    value = os.environ.get(name)
    if value is None or not value.strip():
        raise ConfigurationError(f"Set the required environment variable {name}.")
    if any(ord(char) < 32 or ord(char) == 127 or 0xD800 <= ord(char) <= 0xDFFF for char in value):
        raise ConfigurationError(f"Invalid value for environment variable {name}.")
    return value


class EnvironmentCredentialProvider:
    def get_password(self) -> str:
        return _required_environment("NEXTCLOUD_PASSWORD")


@dataclass(frozen=True, repr=False)
class NextcloudConfig:
    server_url: str
    username: str
    share_dir: str = ""

    @property
    def share_directory_segments(self) -> tuple[str, ...]:
        return tuple(self.share_dir.split("/")) if self.share_dir else ()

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

        for segment in self.share_directory_segments:
            if (
                not segment or segment in {".", ".."} or segment != segment.strip()
                or any(char in segment for char in "\\%:")
                or any(ord(char) < 32 or ord(char) == 127 or 0xD800 <= ord(char) <= 0xDFFF for char in segment)
            ):
                raise ConfigurationError("share_dir must be a relative directory path.")


def load_config(*, share_dir: str = "") -> tuple[NextcloudConfig, EnvironmentCredentialProvider]:
    config = NextcloudConfig(
        _required_environment("NEXTCLOUD_URL"),
        _required_environment("NEXTCLOUD_USERNAME"),
        share_dir=share_dir,
    )
    _required_environment("NEXTCLOUD_PASSWORD")
    return config, EnvironmentCredentialProvider()
