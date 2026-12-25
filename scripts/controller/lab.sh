#!/usr/bin/env bash
# An ISOLATED lab container for harness work: its own tmux server, its own HOME,
# and the real provider credentials mounted in read-only.
#
# WHY: the cockpit is shared. `tmux`, `claude`, `pi` and `codex` sessions started
# here are visible to every other controller, a stray pane/session can be
# attached to by someone else, and a harness that writes to $HOME writes into
# the operator's real home. The lab gets a private HOME (a writable overlay), a
# private tmux socket ($TMUX_TMPDIR), and the auth files COPIED in - never the
# shared home itself.
#
# The repo and the sibling repos mount READ-ONLY. A worktree to test in is copied
# into the overlay (`lab.sh worktree <path>`), so a lab run cannot touch the real
# checkout, its index or its shared .git.
#
# Host paths are RESOLVED from this cockpit's own mount table, never guessed:
# a bind source in a `docker -v` is interpreted on the HOST, where this
# devcontainer's `/home/vscode` does not exist (a literal path silently mounts
# the wrong tree, or lets Docker create an empty root-owned directory).
#
# usage: lab.sh up [--name NAME] [--image IMAGE] [--memory 4g]
#        lab.sh sync-auth [--name NAME]     refresh the credential copies
#        lab.sh worktree <path> [--name N]  copy a worktree in, print its lab path
#        lab.sh run [--name NAME] [--worktree LABPATH] -- <command...>
#        lab.sh status | down | --help
#
# Exit codes: 0 ok · 2 usage or a precondition that could not be established
# (nothing started) · otherwise the command's own.
set -uo pipefail

NAME=agctl-lab1
IMAGE_DEFAULT='ghcr.io/volkb79-2/mdt-cockpit-devcontainer:trixie-py3.14-php8.5-latest'
MEMORY=4g
LAB_USER=1003          # the uid the repo's 0700 files belong to; created in the image
LAB_HOME=/work/home    # writable overlay, the lab's HOME
LAB_REPO=/repo         # the repo, read-only
LAB_WT=/work/wt        # copied worktrees

die() { printf 'lab: %s\n' "$*" >&2; exit 2; }
say() { printf 'lab: %s\n' "$*" >&2; }

usage() { sed -n '2,/^# Exit codes/p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; }

# ── host-path resolution ──────────────────────────────────────────────────────
# One fact, read from the cockpit that is running this shell: the host path that
# is bound to /home/vscode and the one bound to /workspaces/vbpub. A mount the
# cockpit does not have is a loud refusal, not a fallback to a literal.
host_mount_source() { # $1 = container path, $2 = what it is for. Prints the HOST
  # path, or refuses. The existence test runs ON THE HOST (`host-escape`): this
  # cockpit cannot see host paths, and Docker happily CREATES a missing bind
  # source as an empty root-owned directory - the silent-wrong-tree failure this
  # check exists to prevent.
  local target=$1 what=$2 source
  source=$(docker inspect "$(hostname)" --format "{{range .Mounts}}{{if eq .Destination \"$target\"}}{{.Source}}{{end}}{{end}}") \
    || die "cannot read this cockpit's mount table (docker inspect failed)"
  [[ -n $source ]] || die "this cockpit has no mount at $target ($what); the lab needs it to resolve host paths"
  host_escape -- test -d "$source" || die "the host source for $target does not exist on the host: $source"
  printf '%s\n' "$source"
}

host_escape() { # the mdt host shell; returns the COMMAND's status, never grep's.
  # `| grep -v` would replace the status with grep's (1 on no match), turning a
  # successful check into a refusal - the swallowed-failure shape we forbid.
  local output rc
  output=$(mdt host-exec "$@" 2>&1); rc=$?
  printf '%s\n' "$output" | grep -v '^\[mdt\]' >&2
  return "$rc"
}

overlay_host_dir() { # $1 = name. A directory inside the home mount, so its HOST
  # path is the same relative path under the home's host source. Ephemeral.
  local home_host
  home_host=$(host_mount_source /home/vscode "the operator home") || exit 2
  [[ -n $home_host ]] || exit 2
  printf '%s/.local/agctl-lab/%s\n' "$home_host" "$1"
}

overlay_local_dir() { # the SAME directory as overlay_host_dir, seen from inside
  # this cockpit: the home mount is this shell's $HOME, so one path serves both
  # sides and a mkdir here is a mkdir there. Cheaper and checkable, unlike
  # reaching the host for every write.
  printf '%s/.local/agctl-lab/%s\n' "$HOME" "$1"
}

# ── auth copies ──────────────────────────────────────────────────────────────
# Every file is COPIED, never symlinked back into the shared home, so a lab
# harness that rewrites a token cannot corrupt an operator login. Nothing here is
# ever printed: a credential file must not reach a transcript.
# One list: every entry is a file OR a directory and is copied as what it is. A
# previous split (files vs dirs) listed `.pi/agent` among the files, so the most
# important credential dir of all was skipped by the wrong branch.
AUTH_PATHS=(
  .claude/.credentials.json .claude/settings.json .claude.json .agents
  .env.ai .config/claude-od/settings.json
  .pi .pi/agent
)
AUTH_DIRS=(.pi-codex-volker .pi-codex-github2 .codex .codex-github2
  .codex-opendesign-github2 .codex-opendesign-volker)

sync_auth() { # $1 = overlay host dir
  local overlay=$1 src rel copied=0
  mkdir -p -- "$overlay/home"
  chown "$LAB_USER:$LAB_USER" "$overlay/home" 2>/dev/null || true
  for rel in "${AUTH_PATHS[@]}"; do
    src=$HOME/$rel
    if [[ ! -e $src ]]; then say "auth: absent, not copied: ~/$rel"; continue; fi
    mkdir -p -- "$overlay/home/$(dirname -- "$rel")"
    cp -a -- "$src" "$overlay/home/$rel" || die "cannot copy ~/$rel into the lab overlay"
    copied=$((copied + 1))
  done
  for rel in "${AUTH_DIRS[@]}"; do
    src=$HOME/$rel
    [[ -d $src ]] || continue
    # The credentials only: a full agent dir carries session history and sqlite
    # state that is both large and not the lab's business.
    if [[ -f $src/auth.json ]]; then
      mkdir -p -- "$overlay/home/$rel"
      cp -a -- "$src/auth.json" "$overlay/home/$rel/auth.json" || die "cannot copy ~/$rel/auth.json"
      copied=$((copied + 1))
    fi
    [[ -f $src/settings.json ]] && cp -a -- "$src/settings.json" "$overlay/home/$rel/settings.json" 2>/dev/null
    # pi's subscription dirs also carry the model defaults the wrapper reads.
  done
  chown -R "$LAB_USER:$LAB_USER" "$overlay/home" 2>/dev/null || true
  say "auth: copied $copied credential file(s)/dir(s) into the lab HOME (contents never printed)"
}

# ── container lifecycle ──────────────────────────────────────────────────────
ensure_user() { # the repo's files are 0700 owned by the cockpit uid; the image
  # ships only uid 1000, so the lab adds the real uid inside rather than loosening
  # a single mode on the real checkout.
  docker exec -u root "$NAME" bash -c "
    id -u $LAB_USER >/dev/null 2>&1 && exit 0
    groupadd -g $LAB_USER lab 2>/dev/null || true
    useradd -u $LAB_USER -g $LAB_USER -s /bin/bash -d $LAB_HOME -M lab 2>/dev/null || true
  " || die 'cannot create the lab user'
}

container_running() {
  [[ $(docker inspect "$NAME" --format '{{.State.Running}}' 2>/dev/null) == true ]]
}

cmd_up() {
  local overlay overlay_host
  overlay=$(overlay_local_dir "$NAME")
  overlay_host=$(overlay_host_dir "$NAME") || return 2
  mkdir -p -- "$overlay/home" "$overlay/wt" "$overlay/tmux"
  chmod 700 -- "$overlay/tmux"
  local repo_host vpro_host dstdns_host
  repo_host=$(host_mount_source /workspaces/vbpub 'the repo') || return 2
  vpro_host=$(host_mount_source /workspaces/vbpro 'a sibling repo') || return 2
  dstdns_host=$(host_mount_source /workspaces/dstdns 'a sibling repo') || return 2
  if container_running; then
    say "container $NAME already running"
  else
    docker rm -f "$NAME" >/dev/null 2>&1
    docker run -d --name "$NAME" --hostname "$NAME" \
      --user 1000:1000 \
      -e HOME=$LAB_HOME -e TMUX_TMPDIR=/work/tmux -e TERM=xterm-256color \
      -e DOCKER_HOST=unix:///run/docker-api/docker.sock \
      -w "$LAB_REPO" \
      -v "$repo_host:$LAB_REPO:ro" \
      -v "$vpro_host:/workspaces/vbpro:ro" \
      -v "$dstdns_host:/workspaces/dstdns:ro" \
      -v "$overlay_host:/work" \
      -v /run/docker-api:/run/docker-api \
      --memory "$MEMORY" \
      --security-opt seccomp=unconfined --security-opt apparmor=unconfined \
      --cap-add SYS_PTRACE --cap-add SYS_ADMIN \
      "$IMAGE_DEFAULT" sleep infinity >/dev/null || die "cannot start $NAME"
  fi
  ensure_user
  sync_auth "$overlay"
  cmd_status
}

cmd_status() {
  if container_running; then
    say "container $NAME: running ($IMAGE_DEFAULT)"
    docker exec -u "$LAB_USER" -e HOME=$LAB_HOME "$NAME" bash -c '
      printf "  home=%s tmux=%s\n" "$HOME" "$(command -v tmux || echo MISSING)"
      printf "  harnesses: claude=%s pi=%s codex=%s\n" \
        "$(command -v claude || echo MISSING)" "$(command -v pi || echo MISSING)" "$(command -v codex || echo MISSING)"
      printf "  auth present:"
      for f in .claude/.credentials.json .claude.json .env.ai .pi/auth.json \
               .pi-codex-volker/auth.json .codex-github2/auth.json .codex-volker/auth.json; do
        [[ -e $HOME/$f ]] && printf " %s" "$f"
      done
      printf "\n"' 2>&1 | grep -v '^lab:'
  else
    say "container $NAME: not running"
  fi
}

cmd_down() {
  container_running || { say "container $NAME: not running"; return 0; }
  docker rm -f "$NAME" >/dev/null || die "cannot remove $NAME"
  say "container $NAME removed (the overlay on the host is kept; remove it by hand when done)"
}

cmd_worktree() { # $1 = a worktree path inside this cockpit
  local src rel overlay dest
  src=$(realpath -e -- "$1") || die "no such worktree: $1"
  overlay=$(overlay_local_dir "$NAME")
  [[ -d $overlay ]] || die "the lab has no overlay yet; run: lab.sh up"
  rel=$(basename -- "$src")
  dest=$overlay/wt/$rel
  [[ -e $dest ]] && die "a lab worktree already exists at $dest; remove it by hand to re-copy"
  # -a keeps modes and the real .git; --no-hardlinks makes it a standalone copy
  # rather than sharing objects with the live checkout.
  cp -a --no-hardlinks -- "$src" "$dest" || die "cannot copy $src into the lab overlay"
  chown -R "$LAB_USER:$LAB_USER" "$dest" 2>/dev/null || true
  printf '%s/%s\n' "$LAB_WT" "$rel"
}

cmd_run() { # remaining argv is the command
  container_running || die "container $NAME is not running; run: lab.sh up"
  local -a cwd=(--workdir "$LAB_REPO")
  while (( $# )); do
    case $1 in
      --worktree) cwd=(--workdir "$LAB_WT/$2"); shift 2 ;;
      --) shift; break ;;
      *) die "lab.sh run: unexpected argument before -- : $1" ;;
    esac
  done
  (( $# )) || die 'lab.sh run: no command given (put it after --)'
  # env is NOT passed as container overrides: HOME/TMUX_TMPDIR are set on the
  # container itself at `up`, and a positional `docker exec` env override is
  # parsed as an image name (the "No such container: HOME=..." failure).
  docker exec --user "$LAB_USER" "${cwd[@]}" -i "$NAME" "$@"
}

# ── dispatch ─────────────────────────────────────────────────────────────────
verb=${1:-}; [[ -n $verb ]] && shift
# a global --name may appear anywhere before the verb's own arguments
args=()
while (( $# )); do
  case $1 in
    --name) NAME=$2; shift 2 ;;
    --name=*) NAME=${1#--name=}; shift ;;
    *) args+=("$1"); shift ;;
  esac
done
set -- "${args[@]}"

case $verb in
  up) cmd_up ;;
  sync-auth) overlay=$(overlay_local_dir "$NAME"); [[ -d $overlay ]] || die 'run: lab.sh up first'; sync_auth "$overlay" ;;
  worktree) cmd_worktree "${1:-}" ;;
  run|exec) cmd_run "$@" ;;
  status) cmd_status ;;
  down) cmd_down ;;
''|-h|--help|help) usage ;;
  *) die "unknown verb: $verb" ;;
esac
