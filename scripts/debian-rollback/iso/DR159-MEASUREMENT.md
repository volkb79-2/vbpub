# DR-159 measurement: NoCloud host-key lines on the serial log

Measured 2026-12-22 in worktree `dr159-hostkey-prefix` at base
`098ba94070c270ccd447850c74cb2bacc54939e9`.

## Conclusion

The filed guess is wrong on the code path: cloud-final does not forward the
builder's module stdout to the console, so it does not create a
`cloud-init[<pid>]: DR-AUTOINSTALL-HOSTKEY ...` copy. The builder's
`tee` already writes one *bare* copy directly to `/dev/ttyS0`; its other echo
goes to cloud-init's redirected output file, not the serial console.

This supports option (a): keep the direct serial copy and the log file, but
discard `tee`'s inherited stdout. That makes the one-copy property structural
instead of relying on cloud-init's packaging configuration.

## What was traced

- `poc/seed/user-data:39-40` places `/usr/local/sbin/dr-build.sh` in
  `runcmd`, so it is a final-stage user-data script.
- `poc/seed/user-data:15` redirects that script's stdout and stderr into a
  process substitution running
  `tee /dev/ttyS0 /var/log/dr-build.log`. `tee` writes one copy to each named
  destination and echoes the same bytes to the stdout it inherited. This is
  the only path by which cloud-init could receive a second copy.
- `poc/build-seed.sh:53-55` and `:119-120` stage the seed and installer
  payload. The renderer copies `seed/user-data` unchanged; it does not rewrite
  the stdout contract.
- `poc/install-btrfs.sh:856` and `:906-943` show that `99-dr.cfg` is an
  *installed-target* file. It sets identity and datasource values, and contains
  neither an `output:` override nor a `cloud_final_modules:` override. It is
  therefore not the config that controls the separate Debian genericcloud
  builder guest; the packaged cloud-init defaults do.

The Debian Trixie cloud-init source inspected was the package currently
available here, `25.1.4-1+deb13u1`:

- [`config/cloud.cfg.d/05_logging.cfg:68-71`](https://sources.debian.org/data/main/c/cloud-init/25.1.4-1%2Bdeb13u1/config/cloud.cfg.d/05_logging.cfg)
  defines the default `output: {all: '| tee -a /var/log/cloud-init-output.log'}`.
  That destination is a file; it does not name `/dev/ttyS0` or the console.
- [`cloudinit/util.py:729-732` and `:778-805`](https://sources.debian.org/data/main/c/cloud-init/25.1.4-1%2Bdeb13u1/cloudinit/util.py)
  apply that `output` rule by redirecting cloud-init's stdout and stderr to the
  configured pipe.
- [`config/cloud.cfg.tmpl:190-222`](https://sources.debian.org/data/main/c/cloud-init/25.1.4-1%2Bdeb13u1/config/cloud.cfg.tmpl)
  keeps `scripts_user` in `cloud_final_modules` at line 216.
- [`cloudinit/config/cc_runcmd.py:37-48`](https://sources.debian.org/data/main/c/cloud-init/25.1.4-1%2Bdeb13u1/cloudinit/config/cc_runcmd.py)
  renders `runcmd` into the per-instance `scripts` directory, and
  [`cloudinit/config/cc_scripts_user.py:32-38`](https://sources.debian.org/data/main/c/cloud-init/25.1.4-1%2Bdeb13u1/cloudinit/config/cc_scripts_user.py)
  runs those scripts from `scripts_user`.
- [`cloudinit/subp.py:350-373`](https://sources.debian.org/data/main/c/cloud-init/25.1.4-1%2Bdeb13u1/cloudinit/subp.py)
  starts each `runparts` child with `capture=False`, so the child inherits
  cloud-init's already-redirected stdout. Its `tee` echo therefore joins
  `/var/log/cloud-init-output.log`.
- [`systemd/cloud-final.service:15-22`](https://sources.debian.org/data/main/c/cloud-init/25.1.4-1%2Bdeb13u1/systemd/cloud-final.service)
  explains that the unit is only a socket-driven completion shim for the single
  cloud-init Python process. Its
  [`StandardOutput=journal+console` at `:27-28`](https://sources.debian.org/data/main/c/cloud-init/25.1.4-1%2Bdeb13u1/systemd/cloud-final.service)
  applies to that shim's short completion message, not to stdout inherited by
  the child script from the Python process.

## Log search and count

I searched the worktree, excluding `.git`, `downloads/`, and `vm-lab/`, for
log-like files (`*.log`, `*.txt`, `*.out`, and `*.jsonl`) containing
`DR-AUTOINSTALL-HOSTKEY`. No such file exists. There is therefore **no real
serial log found**, and no runtime count is available. I did not turn that
absence into a count of zero.

The only match anywhere in the scanned tree for
`cloud-init\[.*DR-AUTOINSTALL-HOSTKEY` is the prose of the DR-159 backlog entry
itself, at `KNOWN_ISSUES_TODO_BACKLOG.md:439`. That is the hypothesis under
test, not observed output. Every file containing `DR-AUTOINSTALL-HOSTKEY` was
source code or documentation.

## Scope and residual risk

This question is decided from the stdio and cloud-init code paths, as the
subtask permits when no log exists. It is not a new guest observation. The
builder change will nonetheless remove dependence on the packaged `output`
setting: `tee` will write only `/dev/ttyS0` and `/var/log/dr-build.log`, and
its inherited stdout will be `/dev/null`.
