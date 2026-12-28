"""Read-only Nextcloud interfaces for deterministic application code."""

from .carddav import AccountProfile, AddressBook, CardDAV, parse_account_vcard
from .config import CredentialProvider, NextcloudConfig, NextcloudError, PassCredentialProvider, load_config
from .dav import AccessError, AuthenticationError, DavClient, DownloadError, NetworkError, NotFoundError, ResponseError
from .webdav import ImageFile, JobWorkspace, MarketplaceShare, ShareAuthorization, WebDAV

__all__ = [
    "AccessError", "AccountProfile", "AddressBook", "AuthenticationError", "CardDAV",
    "CredentialProvider", "DavClient", "DownloadError", "ImageFile", "JobWorkspace", "MarketplaceShare",
    "NetworkError", "NextcloudConfig", "NextcloudError", "NotFoundError",
    "PassCredentialProvider", "ResponseError", "ShareAuthorization", "WebDAV",
    "load_config", "parse_account_vcard",
]
