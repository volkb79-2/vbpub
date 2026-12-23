# netcup: 4 section(s) from the old estate-wide operator-decisions.md
# ADVISORY attribution (top keyword). Verify before acting. Original preserved in .controller-state/archive/.

## 2026-11-24 ~10:35Z (operator, verbatim summary of turn; main controller)
COST MODEL challenge: (1) did the model include the ~70-80k restart size; (2) cache expiry can be prevented by a dummy ping after ~55 min (TTL 1 h from the sent request); agctl could later watch session activity and send 3-4 keep-alives; (3) revisit getting the 70-80k restart size down (what is read in, e.g. AGENTS.md, that is no longer needed); (4) relearning: the successor handoff should give the read list so the restart takes a single/few tool calls.
DEBIAN INSTALL (answers to P-IC Q1-Q12): boundaries so far: `netcup` = automation for the netcup API/VM; `debian-install-v2` = configures an installed host towards our configuration. Root on btrfs/zfs needs a different installation medium: netcup allows custom ISO upload but (operator believes, to be checked) no custom cloud image / disk and no custom cloud-init script -> an ISO creates the root-on-btrfs/zfs install. Targets are not only netcup: vmware, hyperv, KVM, truenas, proxmox, bare metal. Rollback should ideally be an ADD-ON product with minimal requirements: once root is on btrfs/zfs, create new subvolumes/datasets to enroll/migrate the host into the rollback system. ext4 -> btrfs/zfs conversion is out of scope. This may change Q1-Q4.
Q5: needs a proven install solution in a VM first, then a host is freed at some point. Q6/Q7: as proposed (ISO; ZFS guests only). Q8: with btrfs (zfs later) a single partition for everything. Q9: already decided, ideally configurable during setup (new subvolumes/datasets populated from the current filesystem, switch-over on reboot); principle: OS-breaking changes are rollable, user/service state/data is immutable (outside). Q10: only relevant for bare metal, support later if possible. Q11: as the controller sees fit; a complete fresh reinstall via `netcup` is possible, but only once a working root-on-btrfs/zfs solution exists. Q12: no rule.
ACCOUNTS: Open Design volker hits its session limit within minutes; weekly limit restores in ~80 min (~11:55Z). Interrupted sessions resume on the github2 account (no first cache hit, still cheaper than starting from 0).

## 2026-11-24 ~11:25Z operator turn (answers to Q-A/Q-B and P-plat-22c Q1-Q3)
- Q-A (io benchmark partition): asks whether the need is one-time (coefficient generation) or constant (iogovmon); swap partitions still exist. (c) is fine BUT benchmark time must be bounded: what is the current plan, did we find out whether `veryquick`/`quick` give usable results? Fallback: later repurpose one of the 4 swap partitions for io benchmark work.
- Q-B (netcup): "no custom images" meant cloud images (a virtual disk) only. If netcup has user-image endpoints that our tooling does not implement, "then we should": supply a virtual disk itself. Otherwise custom = always boot from ISO.
- P-plat-22c Q1: absolute 200/250/300 for now; revisit once a DeepSeek controller exists.
- P-plat-22c Q2: find out DeepSeek's cache lifetime, especially for Open Design; otherwise plan to measure later. Can we see it in the harness?
- P-plat-22c Q3: KEEPALIVE_MAX = 3.

## 11:39Z 2026-11-24 operator (relay of Q-A/Q-B + Q2 results)
- Q-A: DO iobench WP-10 (raw-device write target) NOW; asks for the effort estimate. Benchmark mode (veryquick/quick/standard) must be a CONFIG SETTING, not hard-wired veryquick. Alternative to the swap-window tool: benchmark on the raw space of a to-be-swap partition and run mkswap AFTERWARDS (operator idea; evaluate). Operator favours WP-10 now.
- Q-B: search the netcup forum for user-image facts (formats, size, boot); otherwise, when r1002 or v1001 is free and may be wiped, TRY it live and learn what works. UEFI preferred; try things.
- Q2: no probe. Record for the Open Design + DeepSeek combination a cache TTL of about 110 min; keep-alive aims at 100 min after the last request.

## 11:47Z 2026-11-24 operator: netcup user-image live try
- WAIT: no wipe today. The live try waits until we have a USABLE root-on-btrfs/zfs image (rollback's IC-M1 line). The recovery after the try is then NOT a stock netcup reinstall: it is installing and testing our root-on-btrfs/zfs image, so the host gets the snapshot groundwork and no fragmented disk (no separate ext4 root vs CoW partitions).

