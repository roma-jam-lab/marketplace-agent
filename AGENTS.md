# Project rules

- The repository must remain deployment-independent. Never include personal information, actual infrastructure details, account identifiers, hostnames, IP addresses, credential-store paths or private operational status in source code, documentation, tests, commits or pull requests. Use generic configuration interfaces, placeholders and synthetic fixtures.
- Submit all changes through pull requests. Never push directly to `main` or merge a PR automatically.
- Prefer small, independently testable changes. Use synthetic fixtures for photos, contacts, account IDs, and chat IDs.
- Never commit credentials or personal user data, including photos, contact records, listing drafts derived from personal data, and runtime logs containing identifiers. Use an approved secret store and keep secrets out of logs and PRs.
- Obtain explicit approval before running live integration tests or changing infrastructure. Use mocks or synthetic fixtures for routine verification.
- Enforce per-user isolation in deterministic software. Keep identity verification and recipient resolution outside the AI model. Resolve delivery through a verified Nextcloud account ID and Telegram chat ID.
- Access shared Marketplace folders read-only and preserve originals. Write derived images only to the owner's isolated workspace.
- Generate concise English and German listing drafts grounded in photos and user-provided product facts. Ask for missing facts when needed. Publication on Vinted and eBay is manual.

## Engineering principles

- Follow KISS (Keep It Simple) and YAGNI (You Aren't Gonna Need It).
- Implement only functionality required by the current task and approved project requirements.
- Prefer verified, working approaches over speculative implementations.
- Reuse existing validated interfaces and protocol behavior whenever possible.
- Introduce dependencies, abstractions, configuration options and metadata requirements only when justified.
- Do not implement future features unless explicitly requested.
- Ask for clarification when requirements are ambiguous.
- Simplify existing implementations when appropriate, without weakening security or correctness.

## Integration verification

- Base external API integrations on documented and empirically verified protocol behavior.
- Do not treat successful mocked tests as proof of compatibility with real external services.
- Use synthetic fixtures reflecting observed behavior, without exposing private deployment information.
