# Manual Nextcloud verification

Run this procedure only after the deployment owner explicitly approves live verification and identifies the service account, discovery directory, and synthetic test data in scope. Mocked tests exercise the adapters' expected behavior. Verify protocol compatibility against each deployment configuration you intend to use.

## Prepare the approved test data

1. Ask the deployment owner to provide a synthetic account and a received read-only Marketplace share containing one small synthetic JPEG or PNG. Confirm its owner account ID, share mount path, file IDs, expected image size or checksum, and expected synthetic profile note through the approved private channel.
2. To exercise both discovery modes, arrange one root-level share and one share in a nested discovery directory if the deployment supports that layout. Keep non-test shares and profiles outside the approved verification scope.
3. Install the project as described in the [README](../README.md). Inject the required environment variables privately into an isolated verification session using the approved credential store. Use a private job root outside the checkout with mode `0700` and trusted parent directories. Keep actual credentials, account IDs, paths, photos, and server responses out of shared terminal output, logs, the repository, and PRs.

## Verify WebDAV

1. In a private Python session, initialize the clients without displaying the resulting objects.

   ```python
   from marketplace_agent.nextcloud import CardDAV, DavClient, WebDAV, load_config

   config, credentials = load_config()
   client = DavClient(config, credentials)
   webdav = WebDAV(client)
   carddav = CardDAV(client)
   webdav.verify_connection()
   shares = webdav.discover_marketplace_shares()
   ```

2. With `load_config()`, confirm that discovery finds the expected root-level mount within the approved scope. Repeat in a fresh session with `load_config(share_dir="<APPROVED_DISCOVERY_DIRECTORY>")`. Confirm that discovery returns the expected immediate mount and excludes root-level, sibling, and deeper mounts. Compare the returned share path, owner ID, and file ID locally against the approved test fixture. Avoid using the displayed folder name as the selector. A successful empty federation element is valid for a local share. If discovery fails, record the sanitized property diagnostic and whether the property was missing, unavailable, or malformed.
3. Construct `ShareAuthorization(path, owner_id, file_id)` with the approved tuple. Call `webdav.validate_read_only(authorization)` and confirm that the permission mask equals `1`. Repeat with an intentionally mismatched synthetic owner ID and confirm that access is refused. If the owner has separately approved a writable synthetic share, verify that the adapter refuses to authorize it. Leave remote permissions and files untouched.
4. Call `webdav.list_images(authorization)` and compare the expected image ID, media type, and size. Create `JobWorkspace(private_root, authorization)` using the approved job root, then call `webdav.download_image(authorization, image_id, workspace)`. Confirm locally that the copy is inside that job directory and matches the expected file size or checksum. If testing the byte limit, repeat with a fresh workspace and a limit smaller than the fixture. Expect a download error and an empty workspace.

## Verify CardDAV

1. Call `carddav.discover_address_books()` and `carddav.locate_accounts_book()`. Confirm that the reserved system Accounts collection is visible to the authorized service account.
2. Call `carddav.get_account_profile(account_id)` with the approved synthetic account ID. Compare the returned UID and parsed note privately against the expected values. Query an approved nonexistent synthetic ID and expect `NotFoundError`. Keep notes outside model context and authorization decisions. If REPORT fails, use the approved terminal workflow to compare the result with a read-only GET of a server-returned card URI in the verified Accounts book. Check the card's UID locally against the expected account ID. Record direct GET and UID REPORT outcomes separately.

Record only the pass or fail of each check and a sanitized failure category. Treat an absent Accounts book, missing DAV metadata, or inaccessible mount as a compatibility finding for that approved configuration. End the verification session and dispose of local copies under the approved retention policy.
