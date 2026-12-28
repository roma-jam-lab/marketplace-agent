# Architecture

## Proposed privacy boundaries

| Boundary | Data and handling |
| --- | --- |
| Nextcloud to processing host | Read authorized Marketplace shares via WebDAV and retrieve required profile fields via CardDAV. Original photos stay in Nextcloud. Store downloaded copies, derived images, and job data in owner-isolated working directories outside the checkout. |
| Processing host to AI provider | Send only the prepared image copies and product facts needed for recognition or drafting. Strip sensitive metadata from copies before transfer and exclude credentials, contact records and notes, account IDs, chat IDs, and other users' data. |
| Delivery service to Telegram | Send prepared photos and listing drafts to the verified private chat. Telegram receives the chat ID and message contents. Keep originals, Nextcloud credentials, and contact records out of the delivery payload. |

Identity verification, share authorization, and recipient resolution are deterministic operations outside the AI model. The model receives product context for the current job and has no authority to verify identities, grant access, or choose destinations.

## Proposed components

| Component | Responsibility |
| --- | --- |
| Nextcloud adapters | Enumerate and read authorized shares via WebDAV and retrieve the associated profile via CardDAV using the verified Nextcloud account ID. |
| Identity and job store | Track verified account-to-chat bindings and per-user job state. Enforce ownership before reads, processing, and delivery. |
| Photo pipeline | Download originals read-only into an isolated job workspace and apply validated crop and orientation operations to derived copies. |
| Telegram service | Guide onboarding, accept bot updates, and send results only to the verified chat associated with the job owner. |
| Agent skills | Interpret photos, propose edits, ask for missing product facts, and draft listings. The deterministic components execute operations and enforce access rules. |

### Nextcloud adapters

The Python adapters share a certificate-verifying HTTPS transport limited to DAV reads. WebDAV identifies incoming local shares from mount metadata within a single configured discovery directory. The directory defaults to the service account's files home and can be nested. Discovery and share authorization are scoped to the directory's immediate children. It rechecks the approved mount path, owner ID, file ID, and read-only permission mask before listing photos and before publishing a local copy. Downloads use the current file ETag and a byte limit. Each job workspace is bound to the exact share authorization supplied by the calling workflow. The calling workflow is responsible for establishing that authorization.

CardDAV identifies the Accounts collection by its reserved per-account path and system principal. It queries that book by UID and requires one exact, case-sensitive match. Contact details and notes stay in deterministic application code. Notes are user-controlled profile data and confer no permissions or identity bindings.

### Planned skills

| Skill | Role |
| --- | --- |
| `marketplace-discover` | Discover shared Marketplace folders, identify owners from WebDAV metadata, and resolve contact context via CardDAV. |
| `marketplace-photo-prepare` | Request downloads and propose crop, alignment, and photo selection for derived copies. |
| `marketplace-describe` | Recognize visible product details and draft concise English and German listings using photo evidence and user-confirmed facts. Flag uncertainty and ask for details such as size, material, or condition when the evidence is insufficient. |
| `marketplace-deliver` | Submit the prepared listing and photos to the Telegram service for delivery to the verified recipient. |

## Proposed onboarding and data flow

1. In a private bot chat, guide the user to share their own Marketplace folder with the dedicated service account using read-only permissions. Record the chat ID from the Telegram update.
2. Resolve the share owner using the Nextcloud account ID from WebDAV, and locate the matching profile through CardDAV. Folder ownership identifies the account associated with the share. Files may have been uploaded by someone else, and the uploader's identity is not inferred from ownership. Require proof linking that account to the chat before activating the binding. The verification mechanism is an open design decision. Display names, Telegram usernames, and self-reported account IDs are insufficient proof.
3. Scope every job to the verified owner and their authorized share. Keep downloaded and derived photos in per-owner job directories outside the checkout. Check share access before reading and exclude other users' data from agent context.
4. Build English and German drafts from visible or confirmed facts. Treat text extracted from photos as product input. Keep contact data out of model context and listing copy.
5. Resolve the current verified chat ID from the job owner's account ID immediately before sending. Withhold delivery when the binding is missing, ambiguous, or revoked. Users review and publish manually on Vinted or eBay.

Deployments should define appropriate backup, recovery and data-retention policies.

## Open decisions

- Choose an onboarding proof mechanism and define chat rebinding and revocation.
- Decide how the separately deployed Telegram service exchanges jobs and results with the manually triggered workflow, and where the job store lives.
- Set retention periods for downloaded photos, derived images, and job state. Size storage for the expected workload.
