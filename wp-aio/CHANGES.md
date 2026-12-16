# Changes

## [Unreleased]

- Add a standalone CIU root for a generic WordPress and MariaDB stack routed through an external TLS edge.
- Pin the WordPress, MariaDB, and WordPress CLI images; generate database credentials through CIU.
- Add offline render-contract and public-host validation tests.
- Disable the WordPress file editor without disabling theme or plugin management, and require database connectivity in the WordPress healthcheck.
- Tighten the offline Compose contract oracle; document image-generated per-site salts and forwarded-scheme handling, with host-side HTTPS verification still pending in WPA-9.
