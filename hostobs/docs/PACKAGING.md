# Python client packaging

`python/pyproject.toml` defines the `hostobs-client` distribution. It installs the
`hostobs_client` package and the `hostobs-mark` command, whose target is
`hostobs_client.mark:main`. The client has no runtime dependencies; it uses only
the Python standard library and remains importable from a zip archive.

The `conformance` lane runs `python/tests/test_packaging.py` as part of its
standard-library unittest discovery. That test builds a zipapp with Python's
stdlib `zipapp` module in the lane, using the package roots and include patterns
from `python/pyproject.toml`. It compares the archive against an independent
recursive inventory of the package source, checks that non-Python files are
declared as package data, and verifies the isolated `hostobs-mark` command's
exit behavior. The test also pins the build backend, build requirements,
`where`, `include`, and Python floor from `python/pyproject.toml`. The lane
image `tester-unified-rust` has no pip or ensurepip (HOB-44), so the lane does
not build or install a wheel.

The conformance zipapp is lane evidence; it is not a release wheel. The A1
contract is present: `steps.build` builds the wheel with CMRU's `wheel-build`
handler from `hostobs/python`, and `tools/build-tarball.py --outdir python/dist`
writes the tarball and its `.sha256` beside it, so `python/dist` is the single
declared release directory; publishing selects `hostobs_client-*.whl` and the
`hostobs-v*.tar.gz` pair from it. `steps.run-tests` runs the `lint`, `selftest`,
`conformance` and `assay-r1` lanes. No tag has been cut yet, so no release wheel
has been built.

The tarball's version is read from the `Version:` field of the wheel METADATA
the preceding build step writes into that same directory, so the wheel and the
tarball always agree and both `cmru release` and a retained `cmru build` can
produce them; no tag, environment value or fallback version enters the tarball's
version.

`pyproject.toml` declares the version as dynamic and configures
`setuptools-scm` to recognize matching `hostobs-v*` Git tags. The release wheel
build uses the version from the matching tag; there is no literal or fallback
version. No `hostobs-v*` tag or release exists yet.
