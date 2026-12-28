# Project rules

- The repository must remain deployment-independent. Never include personal information, actual infrastructure details, account identifiers, hostnames, IP addresses, credential-store paths or private operational status in source code, documentation, tests, commits or pull requests. Use generic configuration interfaces, placeholders and synthetic fixtures.
- Submit all changes through pull requests. Never push directly to `main` or merge a PR automatically.
- Prefer small, independently testable changes. Use synthetic fixtures for photos, contacts, account IDs, and chat IDs.
- Never commit credentials or personal user data, including photos, contact records, listing drafts derived from personal data, and runtime logs containing identifiers. Use an approved secret store and keep secrets out of logs and PRs.
- Obtain explicit approval before running live integration tests or changing infrastructure. Use mocks or synthetic fixtures for routine verification.
- Enforce per-user isolation in deterministic software. Keep identity verification and recipient resolution outside the AI model. Resolve delivery through a verified Nextcloud account ID and Telegram chat ID.
- Access shared Marketplace folders read-only and preserve originals. Write derived images only to the owner's isolated workspace.
- Generate concise English and German listing drafts grounded in photos and user-provided product facts. Ask for missing facts when needed. Publication on Vinted and eBay is manual.
