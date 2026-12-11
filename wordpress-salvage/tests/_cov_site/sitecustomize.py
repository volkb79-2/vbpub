"""Start coverage in the CLI child the contract tests spawn.

``cli_extended.testing.invoke_script`` runs ``tests/_invoke.py`` in a fresh
interpreter. Without this hook the child's execution of ``cli.py`` is invisible
to the parent's coverage run, which is why cli.py used to read 0%. The lane puts
this directory on PYTHONPATH and sets COVERAGE_PROCESS_START; coverage's
documented auto-start protocol is ``coverage.process_startup()``.
"""

from __future__ import annotations

import coverage

coverage.process_startup()
