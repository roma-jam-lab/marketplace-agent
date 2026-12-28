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

The standard library handles HTTPS, environment configuration, and local files. `defusedxml` rejects unsafe XML constructs in DAV responses, and `vobject` parses vCard properties, folding, and escapes. The optional `test` extra installs pytest. Tests use synthetic data and mocked HTTP responses.

## Nextcloud configuration

Inject settings into the service process environment privately. Supply the app password from an approved secret store and keep credential values out of the checkout, shell history, and logs.

| Variable | Value |
| --- | --- |
| `NEXTCLOUD_URL` | Required. `<HTTPS_NEXTCLOUD_BASE_URL>`, including any installation subpath. |
| `NEXTCLOUD_USERNAME` | Required. `<SERVICE_ACCOUNT_USERNAME>`. |
| `NEXTCLOUD_PASSWORD` | Required. `<NEXTCLOUD_APP_PASSWORD>`. |

`load_config()` validates the required environment variables and returns an environment-backed credential provider. To discover shares under a different directory, call `load_config(share_dir="Shared")`. Use a path relative to the files home, with literal directory names separated by `/`. The default is the files home. Discovery checks only immediate children of the selected directory. Callers that construct `NextcloudConfig` directly can supply a custom local `CredentialProvider` implementing `get_password()`. HTTPS uses the host's default certificate trust store and rejects redirects.

## Nextcloud interfaces

Import these interfaces from `marketplace_agent.nextcloud`.

| Interface | Use |
| --- | --- |
| `load_config()`, `DavClient(config, credentials)` | Load private runtime settings and construct the shared read-only HTTPS transport. |
| `WebDAV.verify_connection()` | Verify access to the configured account's DAV files home. |
| `WebDAV.discover_marketplace_shares()` | Enumerate received local Marketplace folder mounts directly under the configured discovery directory. Each result includes the mount path, authoritative owner account ID, file ID, and permission mask. |
| `ShareAuthorization(path, owner_id, file_id)`, `WebDAV.validate_read_only(authorization)` | Supply the exact share approved by the calling workflow and verify that it still grants read-only access. A discovery result alone carries no job authorization. |
| `WebDAV.list_images(authorization)` | List immediate JPEG, PNG, WebP, HEIC, and HEIF files with matching DAV media types inside the authorized share. |
| `JobWorkspace(root, authorization)`, `WebDAV.download_image(authorization, file_id, workspace)` | Create a fresh private job directory and download a bounded copy by file ID. Use a service-owned root with mode `0700` outside the checkout and trusted parent directories. The copy preserves the remote filename and an existing destination causes the download to fail. The caller manages workspace retention. |
| `CardDAV.discover_address_books()`, `CardDAV.locate_accounts_book()` | Enumerate available books and identify the system Accounts book using its reserved per-account collection and system principal. |
| `CardDAV.get_account_profile(account_id)`, `parse_account_vcard(data)` | Retrieve the exact account UID and parse local profile fields including notes. Keep the data out of model context and logs. Profile notes carry no identity or authorization authority. |

`NextcloudError` is the base exception for expected integration failures. Share owner IDs identify the folder owner. Uploader identity remains unknown. For deployment compatibility checks, follow the [manual Nextcloud verification procedure](docs/nextcloud-verification.md) after obtaining explicit owner approval.

See the protocol references for [Nextcloud WebDAV metadata](https://docs.nextcloud.com/server/latest/developer_manual/client_apis/WebDAV/basic.html) and the [Nextcloud system address book](https://docs.nextcloud.com/server/stable/admin_manual/occ_database.html).

## Telegram interface

Inject `TELEGRAM_BOT_TOKEN` from an approved secret store into the process environment before constructing `TelegramClient`. Import the client and its exceptions from `marketplace_agent.telegram`.

| Interface | Use |
| --- | --- |
| `TelegramClient().get_me()` | Verify bot authentication. Returns `None` on success. |
| `client.get_updates(offset=None)` | Fetch one batch of new private text messages. Each message contains an integer update ID, an integer chat ID, and the text. |
| `client.send_message(authorized_chat_id=chat_id, text=text)` | Send plain text once to the private chat ID authorized by the caller. Returns `None` on success. |

An `UpdateBatch` includes the next offset for the entire batch, including filtered updates. Pass that offset after processing the batch to confirm earlier updates. An empty API batch returns `next_offset=None`. The caller manages offsets, account association, and recipient authorization. Receiving a private message establishes only that the chat sent it.

Requests use HTTPS with certificate and hostname verification and a 10-second socket timeout. Catch `TelegramError` for sanitized failures. `TelegramRateLimitError.retry_after` contains Telegram's wait time in seconds when available. If a send fails with a network error or an invalid response, check delivery before attempting another send.

See the [Telegram Bot API](https://core.telegram.org/bots/api) and the [owner-approved manual verification procedure](docs/telegram-verification.md).
