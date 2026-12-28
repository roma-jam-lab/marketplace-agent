# Marketplace Agent

Marketplace Agent is a planned multi-user assistant for preparing Vinted and eBay listings. Users share a read-only Marketplace folder in Nextcloud and receive prepared photos and concise English and German listing drafts in Telegram. Users review and publish listings manually.

## Planned workflow

1. Guide each user through Telegram onboarding and verify the link between their Nextcloud account and Telegram chat.
2. Discover shared photos and prepare copies in an isolated workspace.
3. Draft bilingual listings from visible product details and facts supplied by the user.
4. Deliver the drafts and prepared photos to the verified Telegram chat for manual publication.

See [Architecture](docs/architecture.md) and [Roadmap](docs/roadmap.md).

## Python setup

Use Python 3.11 or newer on a POSIX host. Create a virtual environment and install the project with its test dependencies.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[test]'
python -m pytest
```

The standard library handles HTTPS, subprocesses, and local files. `defusedxml` rejects unsafe XML constructs in DAV responses, and `vobject` parses vCard properties, folding, and escapes. The optional `test` extra installs pytest. Tests use synthetic data and mocked HTTP responses.

## Nextcloud configuration

Copy [nextcloud.example.toml](nextcloud.example.toml) to `nextcloud.local.toml`, which Git ignores, or keep the local configuration outside the checkout. Supply the HTTPS installation base URL, including any deployment subpath, the service account username, and the identifier of an existing local `pass` entry. Place the Nextcloud app password on the first line of that entry. The runtime can also accept a custom local `CredentialProvider` that implements `get_password()`. Keep passwords out of configuration files. HTTPS uses the host's default certificate trust store and rejects redirects.

## Nextcloud interfaces

Import these interfaces from `marketplace_agent.nextcloud`.

| Interface | Use |
| --- | --- |
| `load_config(path)`, `DavClient(config, credentials)` | Load local settings and construct the shared read-only HTTPS transport. |
| `WebDAV.verify_connection()` | Verify access to the configured account's DAV files home. |
| `WebDAV.discover_marketplace_shares()` | Enumerate received local Marketplace folder mounts directly under the files home. Each result includes the mount path, authoritative owner account ID, file ID, and permission mask. |
| `ShareAuthorization(path, owner_id, file_id)`, `WebDAV.validate_read_only(authorization)` | Supply the exact share approved by the calling workflow and verify that it still grants read-only access. A discovery result alone carries no job authorization. |
| `WebDAV.list_images(authorization)` | List immediate JPEG, PNG, WebP, HEIC, and HEIF files with matching DAV media types inside the authorized share. |
| `JobWorkspace(root, authorization)`, `WebDAV.download_image(authorization, file_id, workspace)` | Create a fresh private job directory and download a bounded copy by file ID. Use a service-owned root with mode `0700` outside the checkout and trusted parent directories. The copy preserves the remote filename and an existing destination causes the download to fail. The caller manages workspace retention. |
| `CardDAV.discover_address_books()`, `CardDAV.locate_accounts_book()` | Enumerate available books and identify the system Accounts book using its reserved per-account collection and system principal. |
| `CardDAV.get_account_profile(account_id)`, `parse_account_vcard(data)` | Retrieve the exact account UID and parse local profile fields including notes. Keep the data out of model context and logs. Profile notes carry no identity or authorization authority. |

`NextcloudError` is the base exception for expected integration failures. Share owner IDs identify the folder owner. Uploader identity remains unknown. Approve live integration testing with the deployment owner before running it.

See the protocol references for [Nextcloud WebDAV metadata](https://docs.nextcloud.com/server/latest/developer_manual/client_apis/WebDAV/basic.html) and the [Nextcloud system address book](https://docs.nextcloud.com/server/stable/admin_manual/occ_database.html).
