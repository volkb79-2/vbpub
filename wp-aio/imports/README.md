# imports/

Placeholder for WXR exports (`bootstrap.sh init --export`). Its contents are
ignored; only this README and the `.gitignore` are tracked.

`init --export PATH` refuses a path outside this CIU root, because the host
Docker daemon resolves bind-mount sources from the HOST's filesystem and this
checkout is bind-mounted into the devcontainer at a different path. Copy the
export here (or a subdirectory of it), pass its path, and delete it when you no
longer need it — never commit it.
