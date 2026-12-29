"""agctl — agent control: controller state and the estate view (DESIGN section 2).

Read-only by contract. Every reader in this package opens its sources for reading only and
reaches no host or network; the estate reader's lock check is a non-blocking kernel `flock`
probe that is dropped at once (`sources.LockTable`), and `git` with ``--no-optional-locks`` is
the only subprocess. The installed distribution's version is the only version this package
ever reports — it never invents one (see :func:`agctl.cli.identity`).
"""

__all__: list[str] = []
