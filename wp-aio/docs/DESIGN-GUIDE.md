# Design guide

This document records why the scaffold has its current boundaries. User-facing behavior and adoption steps are in the [README](../README.md#what-this-project-is-for) and [consumer guide](CONSUMERS.md#validate-the-stack-offline).

## Why a separate root and edge-owned hostname

`wp-aio` is an independent CIU root so its generated identity, local secrets, and lifecycle state do not inherit another project's stack identity. The root does not auto-connect to the public network: the Compose template attaches only the WordPress web service to the external network, leaving MariaDB private.

The public edge is already a separate host service. Keeping TLS termination there avoids publishing a second listener or maintaining certificates inside the application stack. The router and service names use the stable `<stack>-<service>` form required by the edge; the hostname is derived from `PUBLIC_FQDN` and validated before the template is used.

## Why content and site identity remain separate

The runtime should accept an empty site and content from either official WXR or salvage tooling. Site-specific domains, page slugs, and import rules belong to data and later migration workflows, not the shared Compose template. The persistent database and WordPress volumes preserve content without prescribing how it arrived.

A later original-domain cutover is an explicit routing and DNS decision. Silently embedding an export's former domain in the stack would make the project non-generic and could misroute an unrelated site.
