import http.client
from email.message import Message
from io import BytesIO
from unittest.mock import Mock, patch
from urllib.error import HTTPError, URLError
from xml.etree import ElementTree as ET

import pytest

from marketplace_agent.nextcloud import (
    AccessError, AuthenticationError, CardDAV, DavClient, DownloadError, JobWorkspace,
    NetworkError, NextcloudConfig, NotFoundError, ResponseError,
    ShareAuthorization, WebDAV, parse_account_vcard,
)
from marketplace_agent.nextcloud.config import ConfigurationError, PassCredentialProvider, load_config
from marketplace_agent.nextcloud.dav import CARD, DAV, NC, OC, OCS

ROOT = "/installation/remote.php/dav"
HOME = ROOT + "/files/synthetic-service"
FOLDER = HOME + "/Marketplace%20%282%29"
PHOTO = FOLDER + "/test%20photo.jpg"
BOOKS = ROOT + "/addressbooks/users/synthetic-service"
SYSTEM = BOOKS + "/z-server-generated--system"
OWNER = "synthetic-owner"
AUTH = ShareAuthorization(tuple((HOME + "/Marketplace (2)").split("/")[1:]), OWNER, "101")
COLLECTION = ET.Element(DAV + "collection")


class Reply(BytesIO):
    def __init__(self, body, status=207, **headers):
        super().__init__(body)
        self.status = status
        self.headers = Message()
        for key, value in headers.items():
            self.headers[key] = value


def dav_reply(*entries):
    root = ET.Element(DAV + "multistatus")
    for href, properties in entries:
        resource = ET.SubElement(root, DAV + "response")
        ET.SubElement(resource, DAV + "href").text = href
        propstat = ET.SubElement(resource, DAV + "propstat")
        ET.SubElement(propstat, DAV + "status").text = "HTTP/1.1 200 OK"
        prop = ET.SubElement(propstat, DAV + "prop")
        for tag, value in properties.items():
            node = ET.SubElement(prop, tag)
            if isinstance(value, ET.Element):
                node.append(value)
            else:
                node.text = value
    return Reply(ET.tostring(root))


@pytest.fixture
def connection():
    client = DavClient(
        NextcloudConfig("https://nextcloud.invalid/installation", "synthetic-service"),
        Mock(get_password=Mock(return_value="synthetic-secret")),
    )
    client._opener = Mock()
    return client, client._opener.open


def folder_properties():
    return {
        DAV + "resourcetype": COLLECTION, NC + "mount-type": "shared",
        NC + "is-mount-root": "true", NC + "is-federated": "false",
        NC + "original-displayname": "Marketplace",
        OC + "owner-id": OWNER, OC + "fileid": "101",
        OCS + "share-permissions": "1",
    }


def file_properties():
    return {
        DAV + "resourcetype": None, DAV + "getcontenttype": "image/jpeg",
        DAV + "getcontentlength": "4", DAV + "getetag": '"synthetic-tag"',
        OC + "owner-id": OWNER, OC + "fileid": "102",
        NC + "mount-type": "shared", NC + "is-mount-root": "false",
        OCS + "share-permissions": "1",
    }


def share_reply():
    return dav_reply((FOLDER, folder_properties()))


def listing_reply():
    return dav_reply((FOLDER, folder_properties()), (PHOTO, file_properties()))


def test_discovery_uses_original_name_and_authoritative_identity(connection):
    client, respond = connection
    respond.side_effect = [
        dav_reply((HOME + "/", {DAV + "resourcetype": COLLECTION})),
        dav_reply(
            (HOME + "/", {DAV + "resourcetype": COLLECTION}),
            (HOME + "/Marketplace/", {DAV + "resourcetype": COLLECTION, NC + "mount-type": None}),
            (FOLDER + "/", folder_properties()),
        ),
        share_reply(), listing_reply(),
    ]
    webdav = WebDAV(client)
    webdav.verify_connection()
    share, = webdav.discover_marketplace_shares()
    assert (share.path, share.owner_id, share.file_id, share.permissions) == (AUTH.path, OWNER, "101", 1)
    image, = webdav.list_images(AUTH)
    assert (image.path[-1], image.file_id, image.size) == ("test photo.jpg", "102", 4)
    request = respond.call_args_list[0].args[0]
    assert request.get_method() == "PROPFIND"
    assert request.get_header("Authorization").startswith("Basic ")


@pytest.mark.parametrize(("key", "value", "error"), [
    (OCS + "share-permissions", "3", AccessError),
    (OCS + "share-permissions", "0", AccessError),
    (OCS + "share-permissions", None, ResponseError),
    (OCS + "share-permissions", "1 3", ResponseError),
    (NC + "is-federated", "true", AccessError),
    (NC + "hide-download", "true", AccessError),
    (OC + "owner-id", None, ResponseError),
    (OC + "owner-id", "other-synthetic-owner", AccessError),
    (OC + "fileid", "999", AccessError),
])
def test_share_validation_fails_closed(connection, key, value, error):
    client, respond = connection
    properties = folder_properties()
    properties[key] = value
    respond.return_value = dav_reply((FOLDER, properties))
    with pytest.raises(error):
        WebDAV(client).validate_read_only(AUTH)


@pytest.mark.parametrize("href", [
    HOME + "/%2e%2e", HOME + "/%252e%252e", FOLDER + "%2felsewhere",
    HOME + "/bad%5cname", "https://other.invalid" + FOLDER, FOLDER + "?parameter",
    ROOT + "/files/other/Marketplace", FOLDER + "/nested/deeper",
])
def test_discovery_rejects_unsafe_out_of_scope_paths(connection, href):
    client, respond = connection
    respond.return_value = dav_reply(
        (HOME, {DAV + "resourcetype": COLLECTION}), (href, folder_properties()),
    )
    with pytest.raises(ResponseError):
        WebDAV(client).discover_marketplace_shares()


@pytest.mark.parametrize("second", [FOLDER + "/", HOME + "/Marketplace%20%283%29"])
def test_discovery_rejects_duplicate_resource_or_id(connection, second):
    client, respond = connection
    respond.return_value = dav_reply(
        (HOME, {DAV + "resourcetype": COLLECTION}), (FOLDER, folder_properties()),
        (second, folder_properties()),
    )
    with pytest.raises(ResponseError):
        WebDAV(client).discover_marketplace_shares()


@pytest.mark.parametrize(("failure", "error"), [
    (401, AuthenticationError), (403, AccessError), (302, ResponseError),
    (TimeoutError("synthetic private data"), NetworkError),
    (URLError("synthetic private data"), NetworkError),
])
def test_transport_errors_are_sanitized(connection, failure, error):
    client, respond = connection
    if isinstance(failure, int):
        failure = HTTPError("https://nextcloud.invalid", failure, "synthetic private data", {}, BytesIO())
    respond.side_effect = failure
    with pytest.raises(error) as caught:
        WebDAV(client).verify_connection()
    assert "synthetic private data" not in str(caught.value)


@pytest.mark.parametrize("body", [b"<invalid", b'<!DOCTYPE x [<!ENTITY z "secret">]><x/>'])
def test_invalid_xml_is_rejected(connection, body):
    client, respond = connection
    respond.return_value = Reply(body)
    with pytest.raises(ResponseError, match="Malformed DAV XML"):
        WebDAV(client).verify_connection()


def test_download_is_conditional_and_exclusive(connection, tmp_path):
    client, respond = connection
    webdav = WebDAV(client)
    workspace = JobWorkspace(tmp_path, AUTH)
    for _ in range(2):
        respond.side_effect = [
            share_reply(), listing_reply(),
            Reply(b"test", 200, ETag='"synthetic-tag"', **{
                "Content-Type": "image/jpeg", "Content-Length": "4",
            }),
            share_reply(),
        ]
        if not list(workspace.path.iterdir()):
            saved = webdav.download_image(AUTH, "102", workspace)
            assert saved.read_bytes() == b"test"
            assert saved.stat().st_mode & 0o777 == 0o600
        else:
            with pytest.raises(DownloadError, match="exclusive"):
                webdav.download_image(AUTH, "102", workspace)
    requests = [call.args[0] for call in respond.call_args_list]
    gets = [request for request in requests if request.get_method() == "GET"]
    assert len(gets) == 2
    assert gets[0].full_url.endswith(PHOTO)
    assert gets[0].get_header("If-match") == '"synthetic-tag"'
    assert list(workspace.path.iterdir()) == [saved]


@pytest.mark.parametrize(("body", "headers", "limit", "error"), [
    (b"abc", {}, 4, DownloadError),
    (b"abcde", {}, 4, DownloadError),
    (b"abcd", {"Content-Length": "5"}, 4, DownloadError),
    (b"abcd", {"ETag": '"different"'}, 4, DownloadError),
    (b"abcd", {"Content-Type": "text/html"}, 4, DownloadError),
    (b"abcd", {}, 3, DownloadError),
    (b"abcd", {}, 4, NetworkError),
])
def test_download_failures_leave_no_copy(connection, tmp_path, body, headers, limit, error):
    client, respond = connection
    workspace = JobWorkspace(tmp_path, AUTH)
    response = Reply(body, 200, **({"ETag": '"synthetic-tag"', "Content-Type": "image/jpeg"} | headers))
    if error is NetworkError:
        response.read = Mock(side_effect=http.client.IncompleteRead(b"ab"))
    respond.side_effect = [share_reply(), listing_reply(), response]
    with pytest.raises(error):
        WebDAV(client).download_image(AUTH, "102", workspace, max_bytes=limit)
    assert not list(workspace.path.iterdir())
    if limit == 3:
        assert respond.call_count == 2


def test_workspace_isolates_authorizations(connection, tmp_path):
    client, respond = connection
    workspace = JobWorkspace(tmp_path, AUTH)
    assert JobWorkspace(tmp_path, AUTH).path != workspace.path
    another = ShareAuthorization(AUTH.path, "other-synthetic-owner", AUTH.file_id)
    with pytest.raises(AccessError):
        WebDAV(client).download_image(another, "102", workspace)
    link = tmp_path / "linked"
    link.symlink_to(workspace.path, target_is_directory=True)
    with pytest.raises(DownloadError):
        JobWorkspace(link, AUTH)
    respond.assert_not_called()


def address_books_reply(*, owner=ROOT + "/principals/system/system", include_system=True):
    principal = ET.Element(DAV + "href")
    principal.text = owner
    resource = ET.Element(CARD + "addressbook")
    records = [
        (BOOKS, {DAV + "resourcetype": COLLECTION}),
        (BOOKS + "/local", {DAV + "resourcetype": resource, DAV + "displayname": "Accounts"}),
    ]
    if include_system:
        records.append((SYSTEM, {
            DAV + "resourcetype": resource, DAV + "displayname": "Synthetic localized label",
            DAV + "owner": principal,
        }))
    return dav_reply(*records)


def card(uid=OWNER):
    return (
        "BEGIN:VCARD\r\nVERSION:3.0\r\nFN:Synthetic Contact\r\n"
        f"UID:{uid}\r\nNOTE:First\\, line\\nSecond\r\n continued\r\nEND:VCARD\r\n"
    )


def test_account_book_and_exact_profile(connection):
    client, respond = connection
    respond.side_effect = [
        address_books_reply(), address_books_reply(), dav_reply(
            (SYSTEM + "/synthetic-backend%3A1.vcf", {CARD + "address-data": card(OWNER.upper())}),
            (SYSTEM + "/synthetic-backend%3A2.vcf", {CARD + "address-data": card()}),
        ),
    ]
    carddav = CardDAV(client)
    assert len(carddav.discover_address_books()) == 2
    profile = carddav.get_account_profile(OWNER)
    assert profile.account_id == OWNER
    assert profile.notes == ("First, line\nSecondcontinued",)
    assert "Synthetic Contact" not in repr(profile)
    request = respond.call_args.args[0]
    assert request.get_method() == "REPORT"
    assert ET.fromstring(request.data).find(".//" + CARD + "text-match").text == OWNER


@pytest.mark.parametrize(("owner", "include", "error"), [
    (ROOT + "/principals/users/synthetic-service", True, ResponseError),
    (None, False, NotFoundError),
])
def test_accounts_cannot_be_selected_by_display_name(connection, owner, include, error):
    client, respond = connection
    respond.return_value = address_books_reply(owner=owner, include_system=include)
    with pytest.raises(error):
        CardDAV(client).locate_accounts_book()


@pytest.mark.parametrize(("uids", "error"), [
    ([], NotFoundError), ([OWNER.upper()], NotFoundError), ([OWNER, OWNER], ResponseError),
])
def test_missing_or_ambiguous_account_profile(connection, uids, error):
    client, respond = connection
    respond.side_effect = [
        address_books_reply(),
        dav_reply(*(
            (SYSTEM + f"/card-{index}.vcf", {CARD + "address-data": card(uid)})
            for index, uid in enumerate(uids)
        )),
    ]
    with pytest.raises(error):
        CardDAV(client).get_account_profile(OWNER)


@pytest.mark.parametrize("data", [
    "private malformed content", card().replace(f"UID:{OWNER}", "UID:other\r\nUID:duplicate"),
    card().replace("VERSION:3.0", "VERSION:unknown"), card() + card(),
    card().replace("NOTE:", "MALFORMED\r\nNOTE:"),
])
def test_malformed_vcard_errors_are_sanitized(data):
    with pytest.raises(ResponseError, match="Malformed or ambiguous account vCard"):
        parse_account_vcard(data)


def test_config_and_pass_use_local_entry(tmp_path):
    config_file = tmp_path / "nextcloud.local.toml"
    config_file.write_text(
        'server_url = "https://nextcloud.invalid"\nusername = "synthetic-service"\n'
        'pass_entry = "synthetic-entry"\n',
    )
    config, provider = load_config(config_file)
    assert config.username == "synthetic-service"
    with patch("marketplace_agent.nextcloud.config.subprocess.run") as run:
        run.return_value.stdout = "synthetic-secret\nmetadata"
        assert provider.get_password() == "synthetic-secret"
        assert run.call_args.args[0] == ["pass", "show", "synthetic-entry"]
    with pytest.raises(ConfigurationError):
        PassCredentialProvider("--invalid").get_password()


@pytest.mark.parametrize("url", [
    "http://nextcloud.invalid", "https://user:secret@nextcloud.invalid", "https://nextcloud.invalid?a=b",
])
def test_config_requires_plain_https_url(url):
    with pytest.raises(ConfigurationError):
        NextcloudConfig(url, "synthetic-service")


def test_permission_change_during_download_discards_copy(connection, tmp_path):
    client, respond = connection
    workspace = JobWorkspace(tmp_path, AUTH)
    changed = folder_properties() | {OCS + "share-permissions": "3"}
    respond.side_effect = [
        share_reply(), listing_reply(),
        Reply(b"test", 200, ETag='"synthetic-tag"', **{"Content-Type": "image/jpeg"}),
        dav_reply((FOLDER, changed)),
    ]
    with pytest.raises(AccessError):
        WebDAV(client).download_image(AUTH, "102", workspace)
    assert not list(workspace.path.iterdir())


def test_image_owner_must_match_authorized_share(connection):
    client, respond = connection
    other_file = file_properties() | {OC + "owner-id": "different-synthetic-owner"}
    respond.side_effect = [
        share_reply(), dav_reply((FOLDER, folder_properties()), (PHOTO, other_file)),
    ]
    with pytest.raises(AccessError):
        WebDAV(client).list_images(AUTH)


def test_opener_verifies_tls_and_refuses_redirects():
    import ssl
    from urllib.request import HTTPSHandler

    from marketplace_agent.nextcloud.dav import NoRedirect

    client = DavClient(
        NextcloudConfig("https://nextcloud.invalid", "synthetic-service"), Mock(),
    )
    tls = next(handler._context for handler in client._opener.handlers if isinstance(handler, HTTPSHandler))
    redirects = next(handler for handler in client._opener.handlers if isinstance(handler, NoRedirect))
    assert tls.check_hostname and tls.verify_mode == ssl.CERT_REQUIRED
    assert redirects.redirect_request(None, None, 302, "", {}, "https://other.invalid") is None
