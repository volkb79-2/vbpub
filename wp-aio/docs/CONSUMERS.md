# Consumer guide

`wp-aio` is the generic WordPress runtime described in the [README](../README.md#what-this-project-is-for). WPA-1 defines and validates the stack; container startup and content import belong to later work.

## Validate the stack offline

From the `wp-aio/` directory, provide the host's public DNS suffix through `PUBLIC_FQDN`. On a fresh root, generate its local CIU identity before checking it:

```bash
python3 -m ciu env generate
python3 -m ciu check
python3 -m ciu up --dir . --dry-run
```

The root check validates repository-level configuration; `--dir .` selects this stack for the render-only deployment pipeline. Neither command starts containers. CIU refuses an empty suffix or a `wp_aio.public_host` value containing a URL scheme, port, or path. The default hostname is derived from `PUBLIC_FQDN`; tracked site overrides belong in `ciu.toml.j2`, not the generated `ciu.toml`.

## Supported content paths

The stack is intentionally indifferent to how WordPress content is created. An operator can configure an empty site, import an official WXR, or consume output produced by `wordpress-salvage` when a separate import workflow is available. WPA-1 does not perform those imports or alter the content's URLs.

The current edge contract has one hostname for the WordPress service and no application-published HTTP ports. A site that needs its original domain later requires an explicit DNS and edge-routing plan; do not treat an imported URL as an implicit routing instruction. The reasons for this separation are in the [design guide](DESIGN-GUIDE.md#why-content-and-site-identity-remain-separate).
