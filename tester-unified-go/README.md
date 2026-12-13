# tester-unified-go

`tester-unified-go` is the shared Go gate image. It keeps Go and its build
caches out of the general Python gate while providing the real Go 1.25
toolchain, a non-root run identity, and the Python 3.14 interpreter inherited
from `tester-base` that Assay's stdlib-only zipapp uses.

The image has two build regimes:

- Developer builds use `tester-base:local` by default and produce
  `tester-unified-go:local`; use `--builder default` so a remote builder is not
  asked to resolve a local-only tag.
- Releases use the committed `tester-base` and Go toolchain tag+digest records
  in [`cmru.toml`](cmru.toml), build one private candidate, and gate that exact
  image before publishing it as `ghcr.io/volkb79-2/tester-unified-go`.

The final image starts from the released first-party `tester-base`; the
upstream Go image is a separate toolchain stage. See the
[design guide](docs/DESIGN-GUIDE.md) for why those identities are kept
separate and the [consumer guide](docs/CONSUMERS.md) for build, lane, and
release commands.
