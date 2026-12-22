# DR-159 measurement: NoCloud host-key lines on the serial log

Measured 2026-12-22 in worktree `dr159-hostkey-prefix` at base
`098ba94070c270ccd447850c74cb2bacc54939e9`.

## Conclusion

SOURCE INSPECTION INDICATES that the pre-fix builder line did create a
`cloud-init[<pid>]: DR-AUTOINSTALL-HOSTKEY ...` copy on the console. The filed
guess named the wrong stage service but described the right effect. No real
serial log exists in this tree, so that copy remains **UNOBSERVED at runtime**;
this is not a finding of zero occurrences.

The pre-fix builder's `tee` wrote one *bare* copy directly to `/dev/ttyS0` and
also echoed its input to the stdout it inherited from cloud-init. Cloud-init's
own output `tee` then wrote its configured output file and inherited
`cloud-init-main.service`'s console and journal destinations. Systemd therefore
journaled the forwarded copy with the `cloud-init[<pid>]:` identifier.

The fix keeps the direct serial copy and the log file, discards the builder
`tee`'s inherited stdout, waits for that trace writer to drain, and makes a
trace-destination failure part of the build result. It removes the actual
second stream rather than depending on the parser accepting cloud-init's
identifier.

## What was traced

- `poc/seed/user-data:54-55` places `/usr/local/sbin/dr-build.sh` in `runcmd`,
  so it is a final-stage user-data script.
- Before this fix, that script ran
  `exec > >(tee /dev/ttyS0 /var/log/dr-build.log) 2>&1`. The builder `tee`
  wrote one copy to each named destination and echoed the same bytes to the
  stdout it inherited from cloud-init. That was the path by which cloud-init
  received a second copy.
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
  That destination names the output file; the console copy comes from the
  stdout inherited by the process running that pipe.
- [`cloudinit/util.py:787-792`](https://sources.debian.org/data/main/c/cloud-init/25.1.4-1%2Bdeb13u1/cloudinit/util.py)
  starts the configured output `tee -a` with `stdin=PIPE` and no stdout
  redirection. Its stdout therefore inherits its parent cloud-init process's
  original stdout, including `cloud-init-main.service`'s console and journal
  destination.
- [`config/cloud.cfg.tmpl:190-222`](https://sources.debian.org/data/main/c/cloud-init/25.1.4-1%2Bdeb13u1/config/cloud.cfg.tmpl)
  keeps `scripts_user` in `cloud_final_modules` at line 216.
- [`cloudinit/config/cc_runcmd.py:37-48`](https://sources.debian.org/data/main/c/cloud-init/25.1.4-1%2Bdeb13u1/cloudinit/config/cc_runcmd.py)
  renders `runcmd` into the per-instance `scripts` directory, and
  [`cloudinit/config/cc_scripts_user.py:32-38`](https://sources.debian.org/data/main/c/cloud-init/25.1.4-1%2Bdeb13u1/cloudinit/config/cc_scripts_user.py)
  runs those scripts from `scripts_user`.
- [`cloudinit/subp.py:350-373`](https://sources.debian.org/data/main/c/cloud-init/25.1.4-1%2Bdeb13u1/cloudinit/subp.py)
  starts each `runparts` child with `capture=False`, so the child inherits
  cloud-init's already-redirected stdout, which feeds cloud-init's output
  `tee`.
- [`systemd/cloud-init-main.service.tmpl:30`](https://sources.debian.org/data/main/c/cloud-init/25.1.4-1%2Bdeb13u1/systemd/cloud-init-main.service.tmpl)
  starts the process as `/usr/bin/cloud-init --all-stages`, so that process owns
  the stdout inherited across the stages. Its
  [`StandardOutput=journal+console` at `:39`](https://sources.debian.org/data/main/c/cloud-init/25.1.4-1%2Bdeb13u1/systemd/cloud-init-main.service.tmpl)
  sends that process's output to both destinations.
- [`systemd/cloud-final.service:15-22`](https://sources.debian.org/data/main/c/cloud-init/25.1.4-1%2Bdeb13u1/systemd/cloud-final.service)
  is only a socket-driven completion shim. The earlier measurement inspected
  this service instead of `cloud-init-main.service.tmpl`; this service does not
  own the child script's inherited stdio.

The pre-fix chain was:

```text
install-btrfs.sh stdout
  -> builder tee wrote a bare copy to /dev/ttyS0 and echoed to cloud-init's redirected stdout
  -> cloud-init's output tee wrote /var/log/cloud-init-output.log
  -> cloud-init's output tee inherited cloud-init-main.service stdout
  -> systemd journaled a journal+console copy as cloud-init[<pid>]
```

The fixed builder instead has:

```text
install-btrfs.sh stdout
  -> builder tee writes a bare copy to /dev/ttyS0 and one to /var/log/dr-build.log
  -> builder tee's stdout is /dev/null
  -> cloud-init's output tee receives no forwarded host-key line
```

## Log search and count

I searched the worktree, excluding `.git`, `downloads/`, and `vm-lab/`, for
log-like files (`*.log`, `*.txt`, `*.out`, and `*.jsonl`) containing
`DR-AUTOINSTALL-HOSTKEY`. No such file exists. There is therefore **no real
serial log found**, and no runtime count is available. I did not turn that
absence into a count of zero.

The tree-wide matches for `cloud-init\[.*DR-AUTOINSTALL-HOSTKEY` are prose in
the DR-159 backlog entry and this measurement itself. They state the hypothesis
under test; neither is observed output. Every file containing
`DR-AUTOINSTALL-HOSTKEY` was source code or documentation.

## Scope and residual risk

The direction of the pre-fix and fixed paths is based on source inspection,
not a new guest observation. A runtime before/after count remains unavailable
until a builder boot retains its serial log. The fixed builder writes only
`/dev/ttyS0` and `/var/log/dr-build.log`, sends its inherited stdout to
`/dev/null`, closes its copy of the trace pipe, and waits for `tee`; an
unwritable trace destination consequently makes the build return non-zero
instead of reporting success after a partial console trace.
