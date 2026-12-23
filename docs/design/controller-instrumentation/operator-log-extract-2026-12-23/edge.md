# edge: 4 section(s) from the old estate-wide operator-decisions.md
# ADVISORY attribution (top keyword). Verify before acting. Original preserved in .controller-state/archive/.

## 2026-11-24 ~07:00Z (operator, verbatim)
> tls-edge: a older version is live on this host at `/root/tls-edge-LIVE` but it shoud not be touched at this point. it provides external reachability  if our containers should need it for real e2e tests. a deployment/test of the modern/repo version of tls-edge can be done on r1002/v1001 at any time to test tls-edge installation / working proxy/cert services/h2/h3 for demo services on that host. whatever is currently running on r1002/v1001 can be removed/reused. we have no prod mattermost instance running rigth now, nothing needs migrating. for  `voice-screen-share/fluxer-server`, `voice-screen-share/jitsi-server`, `voice-screen-share/mattermore` it would be nice if we could start them  as demo services and a admin and 2 other regular users would be created up front. operator should be able to read the secrets/credentials probably from the ciu secrets storage. so ciu hooks should set up a project instacen accordingly with random credentials. mattermost can be ignored for now.
> remember overcommit on RAM on r1002/v1001 is intended, dont just dont run things because RAM is short. they are for your own use only, be sure the slices are configured to allow this. use swap! only PSI is the signal to freeze things (see also fleetd remote agent - run it when ready so we get this safety net on our hosts up and running)
> `remote capped container is cheap enough for implementers to compile and test before every commit` it should probably based on definition in our repo, not just temp scratch.
> the github2 key to  be used is `OPENDESIGN_API_KEY_GITHUB2` and it  is in `.env.ai`. you may also use sessions on this account, try to drain volker first though.

## 2026-11-24 ~06:25Z (operator, verbatim)
> v1001 root has in `authorized_keys` : `ssh-ed25519 AAAA...LKLt vbpub-controller-ephemeral-vbpub-scp_installer-v1001.vxxu.de-20260909-ed25519@...`  so you should be able to get root. make changes yourself. take control.
> do we also have a track to build/advance agctl? this way you could get estate state on each tool call result injected for free.
> `a fresh repo tls-edge instance replaces the current tls-edge` for a live test tls-edge content should commit to main and push, then try installation via `get.py` route
> The design note carries one question for you: should retention (deleting old snapshot states) run automatically? ... - then not yet.
> `It only takes effect after a devcontainer rebuild` *our* devcontainer we are in now will stay untouched for the next 2 days at least. *but* you can release a new `mdt-cockpit` any time (as any other tool) and run it on r1002/v1001. consider updating tools on our hosts always early so we have same versions everywhere. new versions get deployed in *this* by you because we cannot rebuild, thus wheel update by hand.
-> v1001 root used by the controller (no slice change needed after verification); agctl track = T1 (state injection added to its first slice); tls-edge live test = install via get.py from pushed main; retention automatic = NOT YET; this devcontainer is not rebuilt for >=2 days: tool releases deploy to r1002/v1001 early and into this devcontainer by hand (wheel update) by the main controller; mdt-cockpit releases + host runs allowed any time.

## 2026-11-26 ~22:40Z (operator, answers to main's 4 questions)
- Game server: running normally (6.3G RAM), settled. Has memory.min configured and is fine: main does not lower dev.slice MemoryHigh; no concern for production memory.
- Edge session: pause it if its work is done (it is: tls-edge 4.0.1 released + accepted, maintenance only).
- volker wallet: no top-up now. Open Design github2 usable again in ~26 h (~2026-11-28 00:59Z); until then preferably Codex luna + Sonnet.
- Operator asked why r1002 is idle -> main hands r1002 back to assay backfill/R2 until the 19m retry is ready (drain before the root run).

## 2026-12-18T~15:00Z — rustdesk: accepted, and DEPLOY HERE (operator, verbatim)

"all your suggestions / changes accepted with explanation: / `rd.vxxu.de` stays my own live legacy
manual deployment. you make the changes to our project and get it live on our host *here* via
already running `tls-edge` on this host via starting the ciu stack. use `rd` as subdomain so you
can runtime e2e tests with https through `rd.gstammtisch.dchive.de`"

DERIVED: the legacy deployment is untouched; the stack goes live HERE behind the estate edge; the
public URL is the e2e surface. **This is the origin of DEC-004** (page host vs configured `host`
are different machines) — it existed only in a HANDOFF block until 2026-12-18T18:40Z.

# ---- INTELLIGENT ATTRIBUTION PASS, 2026-12-23 (CTL-163) ----
# These sections were previously TIE/keyword-free and are attributed here BY READING EACH
# SECTION'S DECISIONS, not its keyword count. One section routinely carries more than one
# project's decision, so the same verbatim text may appear in more than one project file.
# Index (tracked, not git-ignored): docs/design/agctl/investigations/OPERATOR-DECISIONS-ATTRIBUTION-2026-12-23.md

# 1 section(s) from the intelligent pass.

## 2026-11-24 18:5xZ (operator)
- Implementers ALWAYS run as pi + DeepSeek eco (deepseek-v4.1-flash-eco) on the Open Design accounts volker/github2 (pi-impl.sh / opendesign-accounts.py start-pi). The codex-impl route is no longer used for implementation (running threads finish).
- Sub-controller models: assay stays Opus; rollback runs Sonnet (switched 18:56Z).
- tls-edge 4.0: no legacy compat; 3.x instances do not update to 4.0 via the installer (fresh install). KI-208 stays open for the clean cmru contract.
