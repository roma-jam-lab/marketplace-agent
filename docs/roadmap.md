# Roadmap

1. **Infrastructure.** Define storage, messaging, and credential requirements.
2. **Project foundation.** Establish the project scope, architecture, development rules, Python package, and pytest suite.
3. **Nextcloud integration.** Read-only WebDAV and CardDAV adapters cover Marketplace share discovery, folder ownership, isolated downloads, and exact account profile lookup. Live verification requires owner approval.
4. **Telegram integration and onboarding.** The Bot API adapter verifies authentication, reads private text updates, and sends plain text to caller-authorized private chats. In the onboarding milestone, register users, verify Nextcloud account and Telegram chat associations, and resolve recipients through deterministic software.
5. **Photo preparation.** Crop, align, rotate, resize, and remove sensitive metadata from derived copies. Preserve originals.
6. **AI listing generation.** Recognize products and draft concise English and German titles and descriptions from visible and user-confirmed facts.
7. **Listing delivery.** Package prepared photos and drafts into messages for verified Telegram recipients. Publication remains manual.
8. **Agent skills and orchestration.** Connect the skills and deterministic components into a complete, manually triggered workflow.
9. **End-to-end testing and deployment.** Validate multi-user isolation and security, and evaluate an optional persistent Telegram service. Obtain approval before live integration tests or infrastructure changes.
