import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile, mkdtemp

from .dav import (
    DAV, NC, OC, OCS, AccessError, DavClient, DownloadError, NotFoundError,
    ResponseError, property_element, property_label, property_text,
)

_RESOURCE = DAV + "resourcetype"
_MOUNT = NC + "mount-type"
_MOUNT_ROOT = NC + "is-mount-root"
_OWNER = OC + "owner-id"
_FILE_ID = OC + "fileid"
_PERMISSIONS = OCS + "share-permissions"
_ORIGINAL_NAME = NC + "original-displayname"
_FEDERATED = NC + "is-federated"
_HIDE_DOWNLOAD = NC + "hide-download"
_SHARE_PROPERTIES = (
    _RESOURCE, _MOUNT, _MOUNT_ROOT, _OWNER, _FILE_ID, _PERMISSIONS,
    _ORIGINAL_NAME, _FEDERATED, _HIDE_DOWNLOAD,
)
_IMAGES = {
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
    ".webp": "image/webp", ".heic": "image/heic", ".heif": "image/heif",
}


@dataclass(frozen=True, repr=False)
class MarketplaceShare:
    path: tuple[str, ...]
    owner_id: str
    file_id: str
    permissions: int


@dataclass(frozen=True, repr=False)
class ShareAuthorization:
    """The precise share approved by the caller's deterministic job workflow."""

    path: tuple[str, ...]
    owner_id: str
    file_id: str


def _require_private_directory(path: Path) -> None:
    try:
        directory = path.lstat()
        if (
            stat.S_ISDIR(directory.st_mode)
            and directory.st_uid == os.geteuid()
            and directory.st_mode & 0o077 == 0
        ):
            return
    except OSError:
        pass
    raise DownloadError("A private job workspace is required.")


@dataclass(frozen=True, repr=False, init=False)
class JobWorkspace:
    """A fresh local directory scoped to one authorized share."""

    path: Path
    authorization: ShareAuthorization

    def __init__(self, root: Path, authorization: ShareAuthorization):
        _require_private_directory(root)
        try:
            path = Path(mkdtemp(prefix="job-", dir=root.resolve(strict=True)))
        except OSError:
            raise DownloadError("Could not create a private job workspace.") from None
        object.__setattr__(self, "path", path)
        object.__setattr__(self, "authorization", authorization)


@dataclass(frozen=True, repr=False)
class ImageFile:
    path: tuple[str, ...]
    file_id: str
    size: int
    etag: str
    media_type: str


def _is_collection(properties):
    resource = property_element(properties, _RESOURCE)
    markers = resource.findall(DAV + "collection")
    if resource.attrib or (resource.text or "").strip() or len(markers) > 1:
        raise ResponseError("Malformed DAV property d:resourcetype.")
    if not markers:
        return False
    marker = markers[0]
    if marker.attrib or len(marker) or (marker.text or "").strip() or (marker.tail or "").strip():
        raise ResponseError("Malformed collection marker in DAV property d:resourcetype.")
    return True


def _identity(properties, name):
    value = property_text(properties, name)
    if value != value.strip() or any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise ResponseError(f"Malformed DAV property {property_label(name)}.")
    return value


def _is_federated(properties):
    element = property_element(properties, _FEDERATED)
    if len(element) or element.attrib:
        raise ResponseError("Malformed DAV property nc:is-federated.")
    # Sabre serializes PHP false as an empty successful property.
    if element.text in {None, "", "false", "0"}:
        return False
    if element.text in {"true", "1"}:
        return True
    raise ResponseError("Unsupported boolean for DAV property nc:is-federated.")


class WebDAV:
    def __init__(self, client: DavClient):
        self._client = client
        self._home = (*client.root, "files", client.username)
        self._discovery_root = (*self._home, *client.share_directory_segments)

    def verify_connection(self) -> None:
        result = self._client.propfind(self._home, 0, _RESOURCE)
        if not _is_collection(result[self._home]):
            raise ResponseError("Nextcloud files home is not a collection.")

    def _inspect(self, path, properties):
        if not _is_collection(properties) or property_text(properties, _MOUNT) != "shared":
            raise AccessError("Expected a received folder share (d:resourcetype, nc:mount-type).")
        if property_text(properties, _MOUNT_ROOT) != "true":
            raise AccessError("Expected a share mount root (nc:is-mount-root).")
        if _is_federated(properties):
            raise AccessError("Federated shares are unsupported (nc:is-federated).")
        original = property_text(properties, _ORIGINAL_NAME, required=False)
        if (original or path[-1]) != "Marketplace":
            raise AccessError("Expected a Marketplace folder (nc:original-displayname or DAV href).")
        owner = _identity(properties, _OWNER)
        if owner == self._client.username:
            raise AccessError("The received share has no distinct owner (oc:owner-id).")
        mask = property_text(properties, _PERMISSIONS)
        if not re.fullmatch(r"[0-9]{1,3}", mask):
            raise ResponseError("Malformed permission mask in DAV property ocs:share-permissions.")
        return MarketplaceShare(path, owner, _identity(properties, _FILE_ID), int(mask))

    def discover_marketplace_shares(self) -> tuple[MarketplaceShare, ...]:
        """Discover local received mounts directly under the configured discovery directory."""
        results = self._client.propfind(self._discovery_root, 1, *_SHARE_PROPERTIES)
        if not _is_collection(results.pop(self._discovery_root)):
            raise ResponseError("The share discovery directory is not a collection.")
        shares = []
        identities = set()
        for path, properties in results.items():
            if not _is_collection(properties):
                continue
            mount = property_element(properties, _MOUNT)
            if len(mount) or mount.attrib:
                raise ResponseError("Malformed DAV property nc:mount-type.")
            if mount.text != "shared":
                continue
            original = property_text(properties, _ORIGINAL_NAME, required=False)
            if (original or path[-1]) != "Marketplace":
                continue
            share = self._inspect(path, properties)
            if share.file_id in identities:
                raise ResponseError("Ambiguous Marketplace share identity (oc:fileid).")
            identities.add(share.file_id)
            shares.append(share)
        return tuple(shares)

    def _validate(self, authorization, properties):
        share = self._inspect(authorization.path, properties)
        if (share.owner_id, share.file_id) != (authorization.owner_id, authorization.file_id):
            raise AccessError("Share identity changed (oc:owner-id or oc:fileid).")
        if share.permissions != 1:
            raise AccessError("The share must grant read-only permissions (ocs:share-permissions).")
        hide_download = property_text(properties, _HIDE_DOWNLOAD, required=False)
        if hide_download == "true":
            raise AccessError("The share does not permit downloads (nc:hide-download).")
        if hide_download not in {None, "false"}:
            raise AccessError("Unsupported boolean for DAV property nc:hide-download.")
        return share

    def _check_scope(self, authorization):
        if authorization.path[:-1] != self._discovery_root:
            raise AccessError("The authorized share must be directly under the discovery directory.")

    def validate_read_only(self, authorization: ShareAuthorization) -> MarketplaceShare:
        self._check_scope(authorization)
        results = self._client.propfind(authorization.path, 0, *_SHARE_PROPERTIES)
        return self._validate(authorization, results[authorization.path])

    def list_images(self, authorization: ShareAuthorization) -> tuple[ImageFile, ...]:
        self.validate_read_only(authorization)
        folder = authorization.path
        results = self._client.propfind(
            folder, 1, *_SHARE_PROPERTIES, DAV + "getcontentlength",
            DAV + "getetag", DAV + "getcontenttype",
        )
        self._validate(authorization, results.pop(folder))
        images = []
        file_ids = {authorization.file_id}
        for path, properties in results.items():
            media_type = _IMAGES.get(Path(path[-1]).suffix.lower())
            if _is_collection(properties) or media_type is None:
                continue
            for name, expected in (
                (_OWNER, authorization.owner_id), (_MOUNT, "shared"),
                (_MOUNT_ROOT, "false"), (_PERMISSIONS, "1"),
            ):
                if property_text(properties, name) != expected:
                    raise AccessError(f"Image failed share validation ({property_label(name)}).")
            if property_text(properties, DAV + "getcontenttype") != media_type:
                raise ResponseError("Unsupported image media type in DAV property d:getcontenttype.")
            size = property_text(properties, DAV + "getcontentlength")
            etag = property_text(properties, DAV + "getetag")
            if not re.fullmatch(r"[0-9]{1,18}", size):
                raise ResponseError("Malformed DAV property d:getcontentlength.")
            if not re.fullmatch(r'"[\x21\x23-\x7e]+"', etag):
                raise ResponseError("Malformed DAV property d:getetag.")
            file_id = _identity(properties, _FILE_ID)
            if file_id in file_ids:
                raise ResponseError("Ambiguous image file identity (oc:fileid).")
            file_ids.add(file_id)
            images.append(ImageFile(path, file_id, int(size), etag, media_type))
        return tuple(images)

    def download_image(
        self, authorization: ShareAuthorization, file_id: str, workspace: JobWorkspace,
        *, max_bytes: int = 32 * 1024 * 1024,
    ) -> Path:
        """Save a fresh copy in the caller's private, owner-specific job directory."""
        if max_bytes <= 0:
            raise DownloadError("Invalid download size limit.")
        if workspace.authorization != authorization:
            raise AccessError("The job workspace belongs to a different share.")
        _require_private_directory(workspace.path)
        image = next((item for item in self.list_images(authorization) if item.file_id == file_id), None)
        if image is None:
            raise NotFoundError("The image is absent from the authorized folder.")
        if not 0 < image.size <= max_bytes:
            raise DownloadError("Image size is outside the download limit.")
        temporary = None
        try:
            with self._client.request(
                "GET", image.path, expected=200, headers={"If-Match": image.etag},
            ) as response:
                if response.headers.get("ETag") != image.etag:
                    raise DownloadError("Download entity tag did not match the listed image.")
                if response.headers.get("Content-Type", "").partition(";")[0].strip().lower() != image.media_type:
                    raise DownloadError("Unexpected download media type.")
                lengths = response.headers.get_all("Content-Length", [])
                if lengths and lengths != [str(image.size)]:
                    raise DownloadError("Unexpected download content length.")
                with NamedTemporaryFile(dir=workspace.path, prefix=".download-", delete=False) as output:
                    temporary = Path(output.name)
                    remaining = image.size
                    while remaining:
                        block = self._client.read(response, min(65536, remaining))
                        if not block:
                            raise DownloadError("Download ended before the expected size.")
                        output.write(block)
                        remaining -= len(block)
                    if self._client.read(response, 1):
                        raise DownloadError("Download exceeded the expected size.")
            self.validate_read_only(authorization)
            target = workspace.path / image.path[-1]
            os.link(temporary, target)
            return target
        except OSError:
            raise DownloadError("Could not save an exclusive local image copy.") from None
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
