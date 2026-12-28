import base64
import http.client
import re
import ssl
from contextlib import contextmanager
from urllib.error import HTTPError, URLError
from urllib.parse import quote, unquote, urlsplit
from urllib.request import HTTPSHandler, HTTPRedirectHandler, ProxyHandler, Request, build_opener
from xml.etree import ElementTree as ET

from defusedxml.ElementTree import fromstring
from defusedxml.common import DefusedXmlException

from .config import ConfigurationError, CredentialProvider, NextcloudConfig, NextcloudError

DAV = "{DAV:}"
OC = "{http://owncloud.org/ns}"
NC = "{http://nextcloud.org/ns}"
OCS = "{http://open-collaboration-services.org/ns}"
CARD = "{urn:ietf:params:xml:ns:carddav}"
XML_LIMIT = 4 * 1024 * 1024


class AuthenticationError(NextcloudError):
    pass


class AccessError(NextcloudError):
    pass


class NetworkError(NextcloudError):
    pass


class ResponseError(NextcloudError):
    pass


class NotFoundError(NextcloudError):
    pass


class DownloadError(NextcloudError):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def safe_segment(value):
    if (
        not value or value in {".", ".."}
        or any(char in value for char in "/\\%")
        or any(ord(char) < 32 or ord(char) == 127 for char in value)
    ):
        raise ResponseError("Unsafe DAV path.")
    return value


def path_segments(path):
    if not path.startswith("/") or path.startswith("//"):
        raise ResponseError("Expected an absolute DAV path.")
    if re.search(r"%(?![0-9a-fA-F]{2})", path):
        raise ResponseError("Invalid DAV path encoding.")
    pieces = path[1:].removesuffix("/")
    try:
        return tuple(safe_segment(unquote(part, errors="strict")) for part in pieces.split("/")) if pieces else ()
    except UnicodeError:
        raise ResponseError("Invalid DAV path encoding.") from None


class DavProperties(dict):
    def __init__(self):
        super().__init__()
        self.unavailable = set()


def property_label(name):
    for namespace, prefix in ((DAV, "d"), (OC, "oc"), (NC, "nc"), (OCS, "ocs"), (CARD, "card")):
        if name.startswith(namespace):
            return f"{prefix}:{name.removeprefix(namespace)}"
    return "unknown"


def property_element(properties, name, *, required=True):
    element = properties.get(name)
    if element is None and required:
        label = property_label(name)
        if name in properties.unavailable:
            raise ResponseError(f"Unavailable DAV property {label} (HTTP 404).")
        raise ResponseError(f"Missing DAV property {label}.")
    return element


def property_text(properties, name, *, required=True):
    element = property_element(properties, name, required=required)
    if element is None:
        return None
    label = property_label(name)
    if len(element) or element.attrib:
        raise ResponseError(f"Malformed DAV property {label}.")
    if not element.text or not element.text.strip():
        raise ResponseError(f"Empty DAV property {label}.")
    return element.text


def status_code(element):
    status = element.text if element is not None else ""
    match = re.fullmatch(r"HTTP/\d(?:\.\d)? ([1-5]\d\d)(?: [^\r\n]*)?", status or "")
    if not match:
        raise ResponseError("Invalid DAV status.")
    return int(match[1])


class DavClient:
    def __init__(self, config: NextcloudConfig, credentials: CredentialProvider):
        url = urlsplit(config.server_url)
        self._origin = (url.hostname, url.port or 443)
        self._base_url = f"https://{url.netloc}"
        try:
            self.root = (*path_segments(url.path or "/"), "remote.php", "dav")
            self.username = safe_segment(config.username)
        except ResponseError:
            raise ConfigurationError("Invalid Nextcloud configuration path.") from None
        self.share_directory_segments = config.share_directory_segments
        self._credentials = credentials
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        tls.load_default_certs()
        self._opener = build_opener(ProxyHandler({}), HTTPSHandler(context=tls), NoRedirect())

    def href_path(self, href):
        if not href or any(char.isspace() or ord(char) < 32 for char in href):
            raise ResponseError("Invalid DAV href.")
        try:
            url = urlsplit(href)
            if url.scheme or url.netloc:
                if (
                    url.scheme != "https"
                    or (url.hostname, url.port or 443) != self._origin
                    or url.username is not None or url.password is not None
                ):
                    raise ResponseError("DAV href points outside the server.")
        except ValueError:
            raise ResponseError("Invalid DAV href.") from None
        if "?" in href or "#" in href or href.startswith("//"):
            raise ResponseError("Invalid DAV href.")
        path = path_segments(url.path)
        if path[:len(self.root)] != self.root:
            raise ResponseError("DAV href points outside the configured DAV root.")
        return path

    @contextmanager
    def request(self, method, path, *, expected, body=None, headers=None, collection=False):
        if method not in {"GET", "PROPFIND", "REPORT"} or path[:len(self.root)] != self.root:
            raise AccessError("Request is outside the read-only DAV interface.")
        url = self._base_url + "/" + "/".join(quote(safe_segment(part), safe="") for part in path)
        if collection:
            url += "/"
        password = self._credentials.get_password()
        if not isinstance(password, str) or not password.strip():
            raise ConfigurationError("The local credential is empty.")
        token = base64.b64encode(f"{self.username}:{password}".encode()).decode("ascii")
        request_headers = {"Authorization": f"Basic {token}", "Accept-Encoding": "identity"}
        if body is not None:
            request_headers["Content-Type"] = "application/xml; charset=utf-8"
        request_headers.update(headers or {})
        request = Request(url, data=body, headers=request_headers, method=method)
        try:
            response = self._opener.open(request, timeout=30)
        except HTTPError as error:
            error.close()
            raise self._http_error(error.code) from None
        except (OSError, URLError, http.client.HTTPException):
            raise NetworkError("Nextcloud connection failed or timed out.") from None
        with response:
            if response.status != expected:
                raise self._http_error(response.status)
            encoding = response.headers.get("Content-Encoding", "identity")
            if encoding.lower() != "identity":
                raise ResponseError("Unexpected DAV content encoding.")
            yield response

    @staticmethod
    def read(response, size):
        try:
            return response.read(size)
        except (OSError, http.client.HTTPException):
            raise NetworkError("Nextcloud response failed or timed out.") from None

    @staticmethod
    def _http_error(status):
        if status == 401:
            return AuthenticationError("Nextcloud authentication failed.")
        if status == 403:
            return AccessError("Nextcloud denied access.")
        if status == 404:
            return NotFoundError("Nextcloud resource was not found.")
        if 300 <= status < 400:
            return ResponseError("Unexpected Nextcloud redirect.")
        return ResponseError(f"Unexpected Nextcloud HTTP status ({status}).")

    def propfind(self, path, depth, *names):
        body = ET.Element(DAV + "propfind")
        prop = ET.SubElement(body, DAV + "prop")
        for name in names:
            ET.SubElement(prop, name)
        results = self.multistatus("PROPFIND", path, depth, body)
        for item in results:
            if item != path and (depth != 1 or item[:-1] != path):
                raise ResponseError("DAV response exceeds requested depth.")
        if path not in results:
            raise ResponseError("DAV response omitted the requested resource.")
        return results

    def multistatus(self, method, path, depth, body):
        with self.request(
            method, path, expected=207, body=ET.tostring(body, encoding="utf-8"),
            headers={"Depth": str(depth)}, collection=True,
        ) as response:
            data = self.read(response, XML_LIMIT + 1)
        if len(data) > XML_LIMIT:
            raise ResponseError("DAV response exceeded the metadata size limit.")
        try:
            document = fromstring(data, forbid_dtd=True)
        except (ET.ParseError, DefusedXmlException):
            raise ResponseError("Malformed DAV XML.") from None
        if document.tag != DAV + "multistatus":
            raise ResponseError("Expected a DAV multistatus response.")
        requested = body.find(DAV + "prop")
        requested_names = {prop.tag for prop in requested} if requested is not None else set()
        results = {}
        for element in document:
            if element.tag == DAV + "responsedescription":
                continue
            if element.tag != DAV + "response":
                raise ResponseError("Unexpected DAV multistatus element.")
            hrefs = element.findall(DAV + "href")
            if len(hrefs) != 1 or len(hrefs[0]):
                raise ResponseError("Missing or ambiguous DAV href.")
            item = self.href_path(hrefs[0].text)
            if item in results:
                raise ResponseError("Duplicate DAV resource.")
            statuses = element.findall(DAV + "status")
            if statuses:
                if len(statuses) != 1 or element.find(DAV + "propstat") is not None:
                    raise ResponseError("Ambiguous DAV resource status.")
                raise self._http_error(status_code(statuses[0]))
            propstats = element.findall(DAV + "propstat")
            if not propstats:
                raise ResponseError("Missing DAV property status.")
            properties = DavProperties()
            seen = set()
            for propstat in propstats:
                statuses = propstat.findall(DAV + "status")
                props = propstat.findall(DAV + "prop")
                if len(statuses) != 1 or len(props) != 1:
                    raise ResponseError("Missing or ambiguous DAV property status.")
                code = status_code(statuses[0])
                if code not in {200, 404}:
                    error = self._http_error(code)
                    labels = sorted({property_label(child.tag) for child in props[0] if child.tag in requested_names})
                    if labels:
                        raise type(error)(f"{error} DAV properties: {', '.join(labels)}.")
                    raise error
                for child in props[0]:
                    if child.tag in seen:
                        if child.tag in requested_names:
                            raise ResponseError(f"Ambiguous DAV property {property_label(child.tag)}.")
                        raise ResponseError("Ambiguous DAV property.")
                    seen.add(child.tag)
                    if code == 200:
                        properties[child.tag] = child
                    else:
                        properties.unavailable.add(child.tag)
            results[item] = properties
        return results
