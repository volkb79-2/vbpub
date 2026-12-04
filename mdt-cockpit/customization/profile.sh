#!/bin/sh
# mdt-cockpit shell environment. SOURCED (never executed) by every shell family:
#   login shells        /etc/profile.d/50-mdt-cockpit.sh  (merges the managed PATH entries first)
#   interactive bash    /etc/bash.bashrc  -> bashrc
#   interactive zsh     /etc/zsh/zshrc    -> zshrc
# It never edits PATH: the one definition lives in the Dockerfile (ENV PATH) and
# the login-shell hook merely puts that value back after Debian's /etc/profile
# replaced it. See docs/DESIGN-GUIDE.md "One PATH order".

# Sourced more than once per shell (login + interactive): do the work once.
if [ -n "${_mdt_profile_done:-}" ]; then
    return 0 2>/dev/null || true
fi
_mdt_profile_done=1

MDT_CUSTOMIZATION_ROOT=/usr/local/share/mdt-cockpit
export MDT_CUSTOMIZATION_ROOT
# The user's overrides. Nothing here exists until the user creates it; the image
# never writes into this directory.
MDT_USER_CONFIG="$HOME/.config/mdt-cockpit"

# Oh My Zsh (VS Code image family) is image-owned. ZSH is the only variable the
# framework needs to find itself; its cache goes to the home (see zshrc).
if [ -d /opt/mdt/oh-my-zsh ]; then
    ZSH=/opt/mdt/oh-my-zsh
    export ZSH
fi

# Image defaults first, then the user's overrides, so a user file can override
# or unset any default.
for bootstrap_file in \
    "$MDT_CUSTOMIZATION_ROOT/shell.env" \
    "$MDT_USER_CONFIG/shell.env"
do
    if [ -r "$bootstrap_file" ]; then
        set -a
        # shellcheck source=/dev/null
        . "$bootstrap_file"
        set +a
    fi
done

# User-owned startup files are the general extension point for shell setup.
# Source ordinary and dot files in lexical order; do not infer meaning from a
# filename. This lets users register a single file or symlink without teaching
# the image about tool-specific configuration names.
mdt_source_startup_files() {
    # zsh's default NOMATCH option rejects an empty directory. Keep the option
    # change local to this function so the user's shell settings are restored.
    if [ -n "${ZSH_VERSION:-}" ]; then
        setopt localoptions nonomatch
    fi
    for startup_file in \
        "$MDT_USER_CONFIG/shell-start.d/"* \
        "$MDT_USER_CONFIG/shell-start.d/".[!.]* \
        "$MDT_USER_CONFIG/shell-start.d/"..?*
    do
        if [ -f "$startup_file" ] && [ -r "$startup_file" ]; then
            set -a
            # shellcheck source=/dev/null
            . "$startup_file"
            set +a
        fi
    done
}
mdt_source_startup_files
unset -f mdt_source_startup_files

# Cgroup governance banner — shows the EFFECTIVE limits this container is running
# under (host-controlled, cgroup v2), so you can see at a glance whether you're on
# a governed host. Placement itself is invisible/immutable from in here
# (cgroupns=private), but /sys/fs/cgroup maps straight onto this container's own
# leaf cgroup, so reading it needs no host path traversal. Silently prints nothing
# per line whose file is unreadable or empty (ungoverned host, or knob unset).
# See "Host resource governance (cgroups/slices)" in DEVCONTAINER-LIFECYCLE.md.
mdt_cgroup_banner_line() {
    # $1 = file under /sys/fs/cgroup, $2 = label to print
    _mdt_cg_file="/sys/fs/cgroup/$1"
    [ -r "$_mdt_cg_file" ] || return 0
    _mdt_cg_val=$(cat "$_mdt_cg_file" 2>/dev/null)
    [ -n "$_mdt_cg_val" ] || return 0
    printf '  cgroup %-11s %s\n' "$2:" "$_mdt_cg_val"
}

mdt_cgroup_banner() {
    mdt_cgroup_banner_line memory.max  memory.max
    mdt_cgroup_banner_line memory.high memory.high
    mdt_cgroup_banner_line cpu.weight  cpu.weight
    mdt_cgroup_banner_line io.max      io.max
}

# KSM opt-in banner — reports whether THIS shell actually opted into KSM at
# exec time. $MDT_KSM_STATUS is set by customization/ksm-optin.c's constructor,
# which runs (per ELF startup order) before this shell imports its environment,
# so the value is already visible here. Unset entirely means the shim was never
# preloaded (ENABLE_KSM_OPTIN=false at build time) — prints nothing then, same
# silent-when-inapplicable convention as the cgroup banner above.
mdt_ksm_banner() {
    case "$MDT_KSM_STATUS" in
        enabled)     printf '  ksm         opted-in (KSM_OPTIN_VERBOSE=1 for exec-level detail)\n' ;;
        unavailable) printf '  ksm         unavailable (kernel <6.4, CONFIG_KSM off, or missing CAP_SYS_RESOURCE)\n' ;;
    esac
}

# Docker credential source - applies the configured socket (silent when fine; a
# wrong REMOTE_CONTAINERS_IPC is per VS Code window, and the helper fails with
# exit 255 on it) and prints the remediation line otherwise. The tool's header
# has the measured story; the doctor applies the same rule. A non-interactive
# shell (git hooks, agents) only gets the state recorded there, so it never
# waits on a credential helper. See docs/DESIGN-GUIDE.md "Docker Hub login has one holder".
mdt_docker_auth_note() {
    case $- in
        *i*) ;;
        *) return 0 ;;
    esac
    command -v mdt-docker-auth >/dev/null 2>&1 || return 0
    # A login exists but this shell cannot reach it. Silent when none is configured at all:
    # absence is `mdt doctor`'s line, not one per shell. The status is on stderr; stdout
    # carries nothing for `check`, so nothing here can reach an `eval`.
    _mdt_docker_auth_note=$(mdt-docker-auth check --hook 2>&1 >/dev/null)
    case "$_mdt_docker_auth_note" in
        docker\ auth:\ env*|docker\ auth:\ failing*) printf '  %s\n' "$_mdt_docker_auth_note" ;;
    esac
    # The configured window's socket: the helper and every pull need it in this shell.
    # `env` prints shell syntax for `eval`, or nothing when this shell already serves it.
    _mdt_docker_auth_export=$(mdt-docker-auth env 2>/dev/null)
    case "$_mdt_docker_auth_export" in
        export\ REMOTE_CONTAINERS_IPC=*) eval "$_mdt_docker_auth_export" ;;
    esac
    unset _mdt_docker_auth_note _mdt_docker_auth_export
}

case "$-" in
    *i*)
        for aliases_file in \
            "$MDT_CUSTOMIZATION_ROOT/aliases.sh" \
            "$MDT_USER_CONFIG/aliases.sh"
        do
            if [ -r "$aliases_file" ]; then
                # shellcheck source=/dev/null
                . "$aliases_file"
            fi
        done
        mdt_cgroup_banner
        mdt_ksm_banner
        mdt_docker_auth_note
        ;;
esac
