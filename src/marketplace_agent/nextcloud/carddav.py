from dataclasses import dataclass
from xml.etree import ElementTree as ET

import vobject

from .dav import CARD, DAV, DavClient, NotFoundError, ResponseError, property_element, property_text


@dataclass(frozen=True, repr=False)
class AddressBook:
    path: tuple[str, ...]
    display_name: str | None


@dataclass(frozen=True, repr=False)
class AccountProfile:
    account_id: str
    display_name: str | None
    notes: tuple[str, ...]


def parse_account_vcard(data: str) -> AccountProfile:
    """Parse the account fields needed locally, keeping field values out of errors."""
    try:
        lines = data.splitlines()
        if not lines or lines[0].upper() != "BEGIN:VCARD" or lines[-1].upper() != "END:VCARD":
            raise ValueError
        if any(line.upper().startswith(("BEGIN:", "END:")) for line in lines[1:-1]):
            raise ValueError
        cards = list(vobject.readComponents(data, transform=False))
        if len(cards) != 1 or cards[0].name != "VCARD":
            raise ValueError
        properties = cards[0].contents
        versions = properties.get("version", [])
        uids = properties.get("uid", [])
        names = properties.get("fn", [])
        if (
            len(versions) != 1 or versions[0].value not in {"3.0", "4.0"}
            or len(uids) != 1 or len(names) > 1
        ):
            raise ValueError
        uid = uids[0].value
        if not uid or uid != uid.strip() or any(ord(char) < 32 or ord(char) == 127 for char in uid):
            raise ValueError
        return AccountProfile(uid, names[0].value if names else None, tuple(
            note.value for note in properties.get("note", [])
        ))
    except (vobject.base.VObjectError, ValueError, TypeError, AttributeError, LookupError):
        raise ResponseError("Malformed or ambiguous account vCard.") from None


class CardDAV:
    def __init__(self, client: DavClient):
        self._client = client
        self._home = (*client.root, "addressbooks", "users", client.username)
        self._system_alias = (*self._home, "z-server-generated--system")
        self._system_principal = (*client.root, "principals", "system", "system")

    def _discover(self):
        return self._client.propfind(
            self._home, 1, DAV + "resourcetype", DAV + "displayname", DAV + "owner",
        )

    def discover_address_books(self) -> tuple[AddressBook, ...]:
        return tuple(
            AddressBook(path, property_text(properties, DAV + "displayname", required=False))
            for path, properties in self._discover().items()
            if path != self._home and self._is_address_book(properties)
        )

    @staticmethod
    def _is_address_book(properties):
        resource = property_element(properties, DAV + "resourcetype")
        if resource.attrib or (resource.text or "").strip() or len(resource.findall(CARD + "addressbook")) > 1:
            raise ResponseError("Malformed DAV property d:resourcetype.")
        return resource.find(CARD + "addressbook") is not None

    def locate_accounts_book(self) -> AddressBook:
        properties = self._discover().get(self._system_alias)
        if properties is None:
            raise NotFoundError("The Accounts address book is unavailable.")
        if not self._is_address_book(properties):
            raise ResponseError("Expected an Accounts address book (d:resourcetype).")
        owner = property_element(properties, DAV + "owner")
        if (
            owner.attrib or (owner.text or "").strip() or len(owner) != 1
            or owner[0].tag != DAV + "href" or len(owner[0]) or owner[0].attrib
            or (owner[0].tail or "").strip()
        ):
            raise ResponseError("Malformed DAV property d:owner.")
        try:
            principal = self._client.href_path(owner[0].text)
        except ResponseError:
            raise ResponseError("Malformed DAV property d:owner.") from None
        if principal != self._system_principal:
            raise ResponseError("Expected the system principal in DAV property d:owner.")
        return AddressBook(
            self._system_alias, property_text(properties, DAV + "displayname", required=False),
        )

    def get_account_profile(self, account_id: str) -> AccountProfile:
        if not account_id or account_id != account_id.strip() or any(
            ord(char) < 32 or ord(char) == 127 or 0xD800 <= ord(char) <= 0xDFFF for char in account_id
        ):
            raise ResponseError("Invalid account ID.")
        book = self.locate_accounts_book()
        # Nextcloud puts the account ID in UID. Resource names depend on the account backend.
        query = ET.Element(CARD + "addressbook-query")
        ET.SubElement(ET.SubElement(query, DAV + "prop"), CARD + "address-data")
        filter_element = ET.SubElement(query, CARD + "filter")
        uid_filter = ET.SubElement(filter_element, CARD + "prop-filter", {"name": "UID"})
        match = ET.SubElement(uid_filter, CARD + "text-match", {"match-type": "equals", "collation": "i;unicode-casemap"})
        match.text = account_id
        matches = []
        for path, properties in self._client.multistatus("REPORT", book.path, 1, query).items():
            if path[:-1] != book.path or not path[-1].endswith(".vcf"):
                raise ResponseError("CardDAV response points outside the Accounts book.")
            data = property_text(properties, CARD + "address-data")
            profile = parse_account_vcard(data)
            if profile.account_id == account_id:
                matches.append(profile)
        if not matches:
            raise NotFoundError("No exact Accounts profile was found.")
        if len(matches) != 1:
            raise ResponseError("Multiple Accounts profiles matched the exact account ID.")
        return matches[0]
