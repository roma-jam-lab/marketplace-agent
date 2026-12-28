"""Read-only Nextcloud interfaces for deterministic application code."""

from .carddav import AccountProfile, AddressBook, CardDAV, parse_account_vcard
from .config import ConfigurationError, CredentialProvider, EnvironmentCredentialProvider, NextcloudConfig, NextcloudError, load_config
from .dav import AccessError, AuthenticationError, DavClient, DownloadError, NetworkError, NotFoundError, ResponseError
from .webdav import ImageFile, JobWorkspace, MarketplaceShare, ShareAuthorization, WebDAV

__all__ = [
    "AccessError", "AccountProfile", "AddressBook", "AuthenticationError", "CardDAV", "ConfigurationError",
    "CredentialProvider", "DavClient", "DownloadError", "ImageFile", "JobWorkspace", "MarketplaceShare",
    "NetworkError", "NextcloudConfig", "NextcloudError", "NotFoundError",
    "EnvironmentCredentialProvider", "ResponseError", "ShareAuthorization", "WebDAV",
    "load_config", "parse_account_vcard",
]
