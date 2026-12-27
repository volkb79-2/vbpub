# imports/

Placeholder for WXR exports (`bootstrap.sh init --export`). Its contents are
ignored; only this README and the `.gitignore` are tracked.

`init --export PATH` refuses a path outside this CIU root, because the host
Docker daemon resolves bind-mount sources from the HOST's filesystem and this
checkout is bind-mounted into the devcontainer at a different path. Copy the
export here (or a subdirectory of it), pass its path, and delete it when you no
longer need it — never commit it.

An export's post bodies may carry absolute URLs from the original domain;
`wp-aio`'s configure step rewrites the stored WordPress rows with
`wp search-replace`. For a non-WordPress or static `httpdocs` tree, use the
generic `scripts/httpdocs-relink/` helper in the vbpub repository root instead:
it scans and converts absolute own-host links to root-relative paths and
reports the references that need manual review (see `wp-aio/README.md`).
