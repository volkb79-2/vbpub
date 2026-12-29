# syntax=docker/dockerfile:1
# Devcontainer base image (pre-built)
# Supports multiple Debian + Python variants via build args.


ARG PYTHON_VERSION="3.14"
ARG DEBIAN_VERSION="trixie"
ARG BASE_IMAGE="mcr.microsoft.com/devcontainers/python:${PYTHON_VERSION}-${DEBIAN_VERSION}"
# BASE_IMAGE is set by `docker-bake.hcl` during build

# ── KSM opt-in shim (throwaway build stage) ──────────────────────────────────
# Compiles customization/ksm-optin.c; the main stage copies the .so unconditionally
# (a few KB, negligible cost — keeps this build stage uniform regardless of the
# ENABLE_KSM_OPTIN toggle below). Whether it actually activates depends on
# ENABLE_KSM_OPTIN, resolved in docker-bake.hcl into KSM_OPTIN_LD_PRELOAD (the
# shim's path when enabled, empty when disabled) and assigned to LD_PRELOAD
# further down. Host prerequisite for it to take effect: /sys/kernel/mm/ksm/run=1.
FROM ${BASE_IMAGE} AS ksm-build
COPY customization/ksm-optin.c /tmp/ksm-optin.c
RUN apt-get update && apt-get install -y --no-install-recommends gcc libc6-dev \
    && gcc -shared -fPIC -O2 -o /tmp/ksm-optin.so /tmp/ksm-optin.c

# ── Local-dev artifacts (explicit opt-in; empty in every release build) ───────
# `build-push.py --build --local-dev <manifest.toml>` overrides this empty stage
# with the verified local artifacts (bake named context `mdt-local-dev`), so a
# release build never depends on, or contains, anything local. Consumers mount
# it with `--mount=type=bind,from=mdt-local-dev` (never COPY: nothing from it
# may land in a layer).
FROM scratch AS mdt-local-dev

# ── Build inputs (never committed to a layer) ─────────────────────────────────
# The package lists, wheel set, requirements, customization tree, installer scripts and
# staged tool versions the install RUNs read. They used to be COPYed into /tmp of the
# image and shipped in every layer from there on (MDT-061). Now they are
# gathered here, in a throwaway stage, and each RUN that needs them bind-mounts the stage
# at /tmp/mdt-inputs (read-only, scoped to that RUN, never part of any layer).
# Release worktrees may be checked out under umask 077: the files are public package
# metadata and must stay readable for the unprivileged vscode install layers, hence the
# chmod here (this stage is discarded).
FROM ${BASE_IMAGE} AS mdt-build-inputs
COPY apt/backports.sources.in apt/packages.list ai-cli-tools.list /inputs/
COPY pip/wheels.list /inputs/pip/wheels.list
COPY pip/wheels/ /inputs/pip/wheels/
COPY requirements/toolkit.txt /inputs/requirements/toolkit.txt
COPY customization /inputs/customization
COPY scripts/manifest_sections.py scripts/mdt_cli.py scripts/install_pwmcp_instance.py scripts/install_ai_cli_tools.py scripts/check_wheel_set.py scripts/patch_etc_profile.py /inputs/
COPY build/tool-artifacts-staging/tool-versions.env /inputs/
RUN chmod -R a+rX /inputs

# Staged-artifact metadata (digests, source URLs) for manifest generation. A stage of its own on purpose:
# metadata.json is timestamped and changes on every build, so it must reach only the manifest RUN and never
# invalidate the cache of the tool-install RUNs that mount mdt-build-inputs.
FROM scratch AS mdt-build-metadata
COPY build/tool-artifacts-staging/metadata.json /metadata.json

FROM ${BASE_IMAGE}

SHELL ["/bin/bash", "-c"]

ARG PYTHON_VERSION
ARG DEBIAN_VERSION
ARG REGISTRY=""

ARG BACKPORTS_URI
ARG OCI_TITLE=""
ARG OCI_DESCRIPTION=""
ARG OCI_SOURCE=""
ARG OCI_DOCUMENTATION=""
ARG OCI_URL=""
ARG OCI_LICENSES=""
ARG OCI_VENDOR=""
ARG OCI_VERSION=""
ARG OCI_REVISION=""
ARG OCI_CREATED=""
ARG BUILD_TIMESTAMP=""
ARG TARGET=""
ARG IMAGE_VARIANT=""
ARG AWSCLI_VERSION
ARG B2_VERSION
ARG BAT_VERSION
ARG CRANE_VERSION
ARG REGCTL_VERSION
ARG CODEX_VERSION
ARG CLAUDE_CODE_VERSION
ARG ANTIGRAVITY_VERSION
ARG DELTA_VERSION
ARG GH_VERSION
ARG GRPCURL_VERSION
ARG LNAV_VERSION
ARG CONSUL_VERSION
ARG FD_VERSION
ARG FZF_VERSION
ARG POSTGRESQL_CLIENT_VERSION
ARG REDIS_TOOLS_VERSION
ARG RIPGREP_VERSION
ARG RGA_VERSION
ARG SHELLCHECK_VERSION
ARG VAULT_VERSION
ARG YQ_VERSION
ARG INSTALL_CODEX="true"
ARG INSTALL_CLAUDE_CODE="true"
ARG INSTALL_ANTIGRAVITY="true"
ARG INSTALL_AIDER="true"
ARG INSTALL_REASONIX="true"
ARG INSTALL_OPENCLAW="true"
ARG INSTALL_COPILOT="true"
ARG INSTALL_OPENCODE="true"
ARG INSTALL_CLAUDELINK="true"
ARG INSTALL_PI="true"
ARG INSTALL_PHP="false"
ARG PHP_VERSION
ARG NVIM_VER=""
ARG NVCHAD_VER=""
ARG NODE_MAJOR
ARG ENABLE_KSM_OPTIN="true"
ARG KSM_OPTIN_LD_PRELOAD="/usr/local/lib/ksm-optin.so"
ARG GITHUB_USERNAME
ARG GITHUB_REPO
ARG PWMCP_VERSION
ARG PWMCP_GETPY_URL
ARG PWMCP_GETPY_SHA256
ARG PWMCP_CONTRACT_URL
ARG PWMCP_CONTRACT_SHA256
ARG CIU_WHEEL_TAG
ARG CIU_WHEEL_ASSET_NAME
# CIU_WHEEL_URL: direct download URL for the .whl from the immutable ciu-v<semver> release.
# Resolved by resolve-devcontainers-release.py from ciu-latest/latest.json (or ciu-v* scan).
# The ciu-latest release no longer holds the wheel; it holds only a latest.json pointer.
ARG CIU_WHEEL_URL
# CIU_WHEEL_SHA256: expected sha256 hex digest of the wheel (from latest.json or .sha256 sidecar).
ARG CIU_WHEEL_SHA256
ARG CIU_INSTALL_REQUIRED="false"
ARG PACKAGE_MANIFEST_SOURCE=""
ARG DEVCONTAINERS_RELEASE=""
ARG DEVCONTAINERS_VERSION=""
ARG SECONDARY_PYTHON_VERSIONS=""
ARG REASONIX_VERSION
ARG OPENCODE_VERSION
ARG PI_VERSION
# Build provenance: "release" for every published image; "local-dev" only for an
# explicit `build-push.py --build --local-dev` build. MDT_LOCAL_ARTIFACTS_JSON is
# the verified list of local artifacts (name, version, sha256, path) and is empty
# for a release build. Both are recorded in OCI labels and the image manifest.
ARG MDT_BUILD_MODE="release"
ARG MDT_LOCAL_ARTIFACTS_JSON=""
# Group that owns the image-managed tool trees (/opt/mdt, /srv). Policy choice,
# not derived from anything: a high, fixed GID that is stable across rebuilds so
# volumes and derived images can rely on it. The build refuses a base that
# already uses it (see the group RUN below).
ARG MDT_GID="2750"
# Build-time only: "true" makes dpkg skip its per-file fsync while packages install (apt and dpkg -i), which
# is much faster on a throttled disk. A crash would corrupt only the discarded build container. The drop-in is
# removed again before the image ends, so the shipped image keeps dpkg's default. Set from cmru.toml [env].
ARG MDT_BUILD_UNSAFE_IO="false"

ENV DEBIAN_VERSION="${DEBIAN_VERSION}"
ENV BACKPORTS_URI="${BACKPORTS_URI}"

ENV DEBIAN_FRONTEND=noninteractive

USER root

RUN if [ "${MDT_BUILD_UNSAFE_IO}" = "true" ]; then \
        echo "force-unsafe-io" > /etc/dpkg/dpkg.cfg.d/99-mdt-build-unsafe-io; \
    fi

# Priority policy (stable 500, stable-backports 600; testing/oldstable stay 100 via preview-archives). Matches the
# archive NAME (`a=`), not the codename, which is why it is not templated by suite.
COPY --chmod=0644 apt/debian-priorities.pref /etc/apt/preferences.d/debian-priorities
# Vendor repositories (sury, pgdg, redis, docker) at 700, above backports' 600: see the file's comment.
COPY --chmod=0644 apt/vendor-origins.pref /etc/apt/preferences.d/vendor-origins
COPY --chmod=0755 scripts/mdt-perms /usr/local/bin/mdt-perms

# Ensure vscode user exists (non-devcontainers bases)
RUN set -euo pipefail; \
    if ! id -u vscode >/dev/null 2>&1; then \
        if ! getent group vscode >/dev/null 2>&1; then \
            groupadd -g 1000 vscode; \
        fi; \
        useradd -m -s /bin/bash -u 1000 -g 1000 vscode; \
    fi

# The `mdt` group owns every image-managed tool tree (/opt/mdt, /srv) so the
# runtime user can update tools in place without sudo, even after Dev
# Containers' updateRemoteUserUID has re-numbered `vscode`: that step edits the
# user's uid and primary gid and re-owns only $HOME, so ownership by uid 1000 is
# lost at runtime while membership of a separately numbered group is kept.
#
# Construction rule (D3): the roots are created `root:mdt 2775` BEFORE any content
# exists, and every later RUN that writes beneath them runs with `umask 0002`, so
# new entries inherit group `mdt` (setgid directories) and group-write. Nothing
# ever re-owns earlier-layer content: on overlayfs a recursive chgrp/chmod copies
# every touched file up into a new layer and doubles the image.
RUN set -euo pipefail; \
    if getent group "${MDT_GID}" >/dev/null; then \
        echo "ERROR: GID ${MDT_GID} is already used in the base image ($(getent group "${MDT_GID}")); pick another with --build-arg MDT_GID" >&2; \
        exit 1; \
    fi; \
    if getent group mdt >/dev/null; then \
        echo "ERROR: group 'mdt' already exists in the base image" >&2; \
        exit 1; \
    fi; \
    groupadd -g "${MDT_GID}" mdt; \
    usermod -aG mdt vscode; \
    roots="/opt/mdt /opt/mdt/bin /opt/mdt/npm /opt/mdt/venv /opt/mdt/venvs /opt/mdt/python"; \
    install -d -o root -g mdt ${roots}; \
    chgrp mdt ${roots}; \
    chmod 2775 ${roots}; \
    for d in ${roots}; do \
        test "$(stat -c '%a %U:%G' "$d")" = "2775 root:mdt" \
            || { echo "ERROR: $d is $(stat -c '%a %U:%G' "$d"), expected 2775 root:mdt" >&2; exit 1; }; \
    done

# Core system packages
RUN --mount=type=bind,from=mdt-build-inputs,source=/inputs,target=/tmp/mdt-inputs \
    set -euo pipefail; \
    if [ -f /etc/apt/sources.list.d/yarn.list ]; then \
        rm -f /etc/apt/sources.list.d/yarn.list; \
    fi; \
    BACKPORTS_SUITE="${DEBIAN_VERSION}-backports"; \
    sed -e "s|@URI@|${BACKPORTS_URI}|g" -e "s|@SUITE@|${BACKPORTS_SUITE}|g" /tmp/mdt-inputs/backports.sources.in > "/etc/apt/sources.list.d/${BACKPORTS_SUITE}.sources"; \
    apt-get update; \
    # Package list lives in apt/packages.list (one per line; '#' starts a comment). \
    sed 's/#.*//' /tmp/mdt-inputs/packages.list | xargs apt-get install -y --no-install-recommends; \
    sed -i 's/^# *en_US.UTF-8 UTF-8/en_US.UTF-8 UTF-8/' /etc/locale.gen; \
    locale-gen en_US.UTF-8; \
    update-locale LANG=en_US.UTF-8 LC_ALL=en_US.UTF-8; \
    echo "user_allow_other" >> /etc/fuse.conf; \
    rm -rf /var/lib/apt/lists/*

# Upstream Node.js runtime for npm-based AI tooling.
RUN set -euo pipefail; \
    curl -fsSL "https://deb.nodesource.com/setup_${NODE_MAJOR}.x" | bash -; \
    apt-get install -y --no-install-recommends nodejs; \
    node --version; \
    npm --version; \
    rm -rf /var/lib/apt/lists/*

# Image-managed tools live outside the mounted home, in the `mdt` group tree
# /opt/mdt (docs/DESIGN-GUIDE.md "Environment variables"). Global npm installs
# and uv-managed interpreters therefore default to those trees, which the
# runtime user can write through the `mdt` group.
ENV NPM_CONFIG_PREFIX="/opt/mdt/npm"
ENV UV_PYTHON_INSTALL_DIR="/opt/mdt/python"

# The ONE definition of the command search path (D5). Image tools win over
# anything else; ~/.local/bin is last, for the user's own additions only. The
# base image's own PATH sits in the middle, unchanged. The managed prefix and suffix
# are also written to /usr/local/share/mdt-cockpit/path-entries (see the login-shell hook
# below): a login shell that starts with a CLEARED environment (su -, sudo -i, ssh, cron)
# has no ENV to read them from - a file does.
ENV MDT_PATH_PREFIX="/opt/mdt/bin:/opt/mdt/venv/bin:/opt/mdt/npm/bin:/srv/pwmcp-instance/bin"
ENV MDT_PATH_SUFFIX="/home/vscode/.local/bin"
ENV PATH="${MDT_PATH_PREFIX}:${PATH}:${MDT_PATH_SUFFIX}"

# metadata.json is timestamped and only used by manifest generation later in
# this Dockerfile. Keep it out of the tool-install cache boundary.
#
# downloads/ is NOT COPYed: it's ~1 GB of tarballs that both this stage and the
# "Modern tools installation" RUN below only ever read from and then discard.
# COPYing it would commit that ~1 GB to a real layer that no later RUN can ever
# reclaim (deleting a file in a later layer just whiteouts it — the earlier
# layer's bytes are still there in every pull/push). A build-context bind mount
# is scoped to the single RUN that declares it and is never part of any layer,
# so it costs nothing in the final image. Each consuming RUN below re-declares
# the same bind mount independently.

# Neovim and NvChad are shipped from upstream GitHub releases/tags.
RUN --mount=type=bind,source=build/tool-artifacts-staging/downloads,target=/tmp/tool-artifacts-staging/downloads \
    --mount=type=bind,from=mdt-build-inputs,source=/inputs,target=/tmp/mdt-inputs \
    set -euo pipefail; \
    STAGE_DIR="/tmp/tool-artifacts-staging"; \
    DOWNLOADS_DIR="${STAGE_DIR}/downloads"; \
    if [ -f "/tmp/mdt-inputs/tool-versions.env" ]; then \
        set -a; . "/tmp/mdt-inputs/tool-versions.env"; set +a; \
    fi; \
    : "${NVIM_VER:?Missing NVIM_VER build arg or staged tool version}"; \
    : "${NVCHAD_VER:?Missing NVCHAD_VER build arg or staged tool version}"; \
    nvim_archive="${DOWNLOADS_DIR}/nvim-${NVIM_VER}.tar.gz"; \
    nvchad_archive="${DOWNLOADS_DIR}/nvchad-${NVCHAD_VER}.tar.gz"; \
    if [ ! -f "${nvim_archive}" ]; then \
        echo "[ERROR] Missing staged Neovim archive: ${nvim_archive}" >&2; \
        exit 1; \
    fi; \
    if [ ! -f "${nvchad_archive}" ]; then \
        echo "[ERROR] Missing staged NvChad archive: ${nvchad_archive}" >&2; \
        exit 1; \
    fi; \
    rm -rf /opt/nvim-linux-x86_64 /etc/xdg/nvim; \
    tar -C /opt -xzf "${nvim_archive}"; \
    nvim_root="$(find /opt -maxdepth 1 -type d -name 'nvim-linux-x86_64' | head -1)"; \
    if [ -z "${nvim_root}" ] || [ ! -x "${nvim_root}/bin/nvim" ]; then \
        echo "[ERROR] Failed to unpack Neovim from ${nvim_archive}" >&2; \
        exit 1; \
    fi; \
    ln -sfn "${nvim_root}/bin/nvim" /usr/local/bin/nvim; \
    install -D -m 0644 "${nvim_root}/share/man/man1/nvim.1" /usr/local/share/man/man1/nvim.1; \
    mkdir -p /tmp/nvchad-extract; \
    tar -C /tmp/nvchad-extract -xzf "${nvchad_archive}"; \
    nvchad_root="$(find /tmp/nvchad-extract -mindepth 1 -maxdepth 1 -type d | head -1)"; \
    if [ -z "${nvchad_root}" ] || [ ! -f "${nvchad_root}/init.lua" ]; then \
        echo "[ERROR] Failed to unpack NvChad from ${nvchad_archive}" >&2; \
        exit 1; \
    fi; \
    install -d -m 0755 /etc/xdg/nvim; \
    cp -a "${nvchad_root}/." /etc/xdg/nvim/; \
    chown -R root:root /etc/xdg/nvim; \
    install -m 0644 /tmp/mdt-inputs/customization/nvim/sysinit.vim /etc/xdg/nvim/sysinit.vim; \
    rm -rf /tmp/nvchad-extract; \
    nvim --version | head -1

# PHP 8.5 runtime for the php85 flavor. Debian trixie ships PHP 8.4, so the
# 8.5 packages come from packages.sury.org.
RUN set -euo pipefail; \
    if [ "${INSTALL_PHP}" != "true" ]; then \
        echo "[INFO] PHP flavor disabled — skipping PHP runtime install."; \
    else \
        install -d -m 0755 /etc/apt/keyrings; \
        curl -fsSL https://packages.sury.org/php/apt.gpg | gpg --dearmor -o /etc/apt/keyrings/sury-php.gpg; \
        chmod a+r /etc/apt/keyrings/sury-php.gpg; \
        echo "deb [signed-by=/etc/apt/keyrings/sury-php.gpg] https://packages.sury.org/php/ $(. /etc/os-release && echo \"${VERSION_CODENAME}\") main" > /etc/apt/sources.list.d/sury-php.list; \
        apt-get update; \
        apt-get install -y --no-install-recommends \
            "php${PHP_VERSION}-cli" \
            "php${PHP_VERSION}-fpm" \
            "php${PHP_VERSION}-mbstring" \
            "php${PHP_VERSION}-xml" \
            "php${PHP_VERSION}-curl" \
            "php${PHP_VERSION}-zip" \
            "php${PHP_VERSION}-gd" \
            "php${PHP_VERSION}-intl" \
            "php${PHP_VERSION}-xdebug" \
            composer; \
        php --version; \
        composer --version; \
        rm -rf /var/lib/apt/lists/*; \
    fi

# Image defaults, installed where each tool already reads SYSTEM-WIDE
# configuration (D7), so the user's home starts empty and a user overrides a
# default by creating their own file. Every placement is verified in the built
# image by the image-runtime lane (tests/runtime). docs/DESIGN-GUIDE.md
# "System-wide defaults" records the per-tool lookup and why.
RUN --mount=type=bind,from=mdt-build-inputs,source=/inputs,target=/tmp/mdt-inputs \
    set -euo pipefail; \
    share_dir="/usr/local/share/mdt-cockpit"; \
    install -d -m 0755 "${share_dir}"; \
    install -m 0755 /tmp/mdt-inputs/customization/profile.sh "${share_dir}/profile.sh"; \
    install -m 0755 /tmp/mdt-inputs/customization/lesspipe.sh "${share_dir}/lesspipe.sh"; \
    install -m 0644 /tmp/mdt-inputs/customization/README.md "${share_dir}/README.md"; \
    install -m 0644 /tmp/mdt-inputs/customization/aliases.sh "${share_dir}/aliases.sh"; \
    install -m 0644 /tmp/mdt-inputs/customization/aliases.sh.example "${share_dir}/aliases.sh.example"; \
    install -m 0644 /tmp/mdt-inputs/customization/.env.ai.example "${share_dir}/.env.ai.example"; \
    install -D -m 0644 /tmp/mdt-inputs/customization/claude-od.d/settings.json "${share_dir}/claude-od.d/settings.json"; \
    install -m 0644 /tmp/mdt-inputs/customization/shell.env "${share_dir}/shell.env"; \
    install -m 0644 /tmp/mdt-inputs/customization/bashrc "${share_dir}/bashrc"; \
    install -m 0644 /tmp/mdt-inputs/customization/zshrc "${share_dir}/zshrc"; \
    install -m 0644 /tmp/mdt-inputs/customization/htoprc "${share_dir}/htoprc"; \
    install -m 0644 /tmp/mdt-inputs/customization/mc.ini "${share_dir}/mc.ini"; \
    install -m 0644 /tmp/mdt-inputs/customization/nanorc "${share_dir}/nanorc"; \
    install -D -m 0644 /tmp/mdt-inputs/customization/lnav/formats/nyxloom/nyxloom_events.json /etc/lnav/formats/nyxloom/nyxloom_events.json; \
    install -m 0644 /tmp/mdt-inputs/customization/htoprc /etc/htoprc; \
    install -D -m 0644 /tmp/mdt-inputs/customization/mc.ini /etc/mc/mc.ini; \
    install -m 0644 /tmp/mdt-inputs/customization/tmux.conf "${share_dir}/tmux.conf"; \
    install -m 0644 /tmp/mdt-inputs/customization/tmux.conf /etc/tmux.conf; \
    install -m 0644 /tmp/mdt-inputs/customization/gitconfig "${share_dir}/gitconfig"; \
    cat /tmp/mdt-inputs/customization/gitconfig >> /etc/gitconfig; \
    install -m 0644 /tmp/mdt-inputs/customization/inputrc "${share_dir}/inputrc"; \
    test -f /etc/inputrc; \
    cat /tmp/mdt-inputs/customization/inputrc >> /etc/inputrc; \
    install -m 0644 /tmp/mdt-inputs/customization/vimrc.local "${share_dir}/vimrc.local"; \
    install -D -m 0644 /tmp/mdt-inputs/customization/vimrc.local /etc/vim/vimrc.local; \
    test -f /etc/nanorc && test -f /etc/bash.bashrc && test -f /etc/zsh/zshrc && test -f /etc/zsh/zprofile; \
    printf '\n# mdt-cockpit defaults (nano reads ~/.nanorc afterwards, so a user setting wins).\n# Appended, not included: nano refuses `set` commands in an included file.\n' >> /etc/nanorc; \
    cat /tmp/mdt-inputs/customization/nanorc >> /etc/nanorc; \
    printf '\n# mdt-cockpit interactive defaults (your ~/.bashrc runs afterwards).\n[ -r %s/bashrc ] && . %s/bashrc\n' "${share_dir}" "${share_dir}" >> /etc/bash.bashrc; \
    printf '\n# mdt-cockpit interactive defaults (your ~/.zshrc runs afterwards).\n[[ -r %s/zshrc ]] && source %s/zshrc\n' "${share_dir}" "${share_dir}" >> /etc/zsh/zshrc; \
    printf '%s\n%s\n' "${MDT_PATH_PREFIX}" "${MDT_PATH_SUFFIX}" > "${share_dir}/path-entries"; \
    chmod 0644 "${share_dir}/path-entries"; \
    python3 /tmp/mdt-inputs/patch_etc_profile.py /etc/profile; \
    install -m 0644 /tmp/mdt-inputs/customization/path-hook.sh "${share_dir}/path-hook.sh"; \
    printf '\n# mdt-cockpit: put the image PATH back in login shells (zsh does not read /etc/profile).\n. %s/path-hook.sh\n' "${share_dir}" >> /etc/zsh/zprofile; \
    install -d -m 0755 /etc/profile.d; \
    printf '%s\n' \
        '#!/bin/sh' \
        '# mdt-cockpit login-shell hook (bash, sh): see path-hook.sh for why PATH is restored here.' \
        '# shellcheck source=/dev/null' \
        '. /usr/local/share/mdt-cockpit/path-hook.sh' \
        '# shellcheck source=/dev/null' \
        '. /usr/local/share/mdt-cockpit/profile.sh' > /etc/profile.d/50-mdt-cockpit.sh; \
    chmod 0644 /etc/profile.d/50-mdt-cockpit.sh

ENV LANG=en_US.UTF-8
ENV LC_ALL=en_US.UTF-8

# There is deliberately no pre-fetch of PACKAGE_MANIFEST_SOURCE here: the versioned manifest of a build is
# GENERATED by the manifest RUN below (in-image /usr/local/share/mdt-cockpit/manifest.md) and extracted post-build
# by build-push.py into package-manifests-versioned/. It cannot exist in the build context or at the
# OCI_DOCUMENTATION blob URL of a new BUILD_DATE, so a download would 404 and fail every release build.

# Modern tools installation from local pre-staged artifacts.
RUN --mount=type=cache,target=/root/.npm,sharing=locked \
    --mount=type=cache,target=/root/.cache/pip,sharing=locked \
    --mount=type=bind,source=build/tool-artifacts-staging/downloads,target=/tmp/tool-artifacts-staging/downloads \
    --mount=type=bind,from=mdt-build-inputs,source=/inputs,target=/tmp/mdt-inputs \
    set -euo pipefail; \
    STAGE_DIR="/tmp/tool-artifacts-staging"; \
    DOWNLOADS_DIR="${STAGE_DIR}/downloads"; \
    TOOL_VERSIONS_ENV="/tmp/mdt-inputs/tool-versions.env"; \
    if [ ! -f "${TOOL_VERSIONS_ENV}" ]; then \
        echo "[ERROR] Missing staged tool version file: ${TOOL_VERSIONS_ENV}" >&2; \
        exit 1; \
    fi; \
    if [ ! -d "${DOWNLOADS_DIR}" ]; then \
        echo "[ERROR] Missing staged downloads directory: ${DOWNLOADS_DIR}" >&2; \
        exit 1; \
    fi; \
    set -a; . "${TOOL_VERSIONS_ENV}"; set +a; \
    php_system_packages=(); \
    if [ "${INSTALL_PHP}" = "true" ]; then \
        php_system_packages=( \
            "composer" \
            "php${PHP_VERSION}-cli" \
            "php${PHP_VERSION}-fpm" \
            "php${PHP_VERSION}-mbstring" \
            "php${PHP_VERSION}-xml" \
            "php${PHP_VERSION}-curl" \
            "php${PHP_VERSION}-zip" \
            "php${PHP_VERSION}-gd" \
            "php${PHP_VERSION}-intl" \
            "php${PHP_VERSION}-xdebug" \
        ); \
    fi; \
    require_file() { \
        local path="$1"; \
        if [ ! -f "${path}" ]; then \
            echo "[ERROR] Missing staged artifact: ${path}" >&2; \
            exit 1; \
        fi; \
    }; \
    install_from_tar() { \
        local tarball="$1"; \
        local bin_name="$2"; \
        local workdir="$3"; \
        mkdir -p "${workdir}"; \
        tar -xzf "${tarball}" -C "${workdir}"; \
        local bin_path=""; \
        bin_path="$(find "${workdir}" -type f -name "${bin_name}" -perm -111 | head -1)"; \
        if [ -z "${bin_path}" ]; then \
            echo "[ERROR] Failed to locate ${bin_name} in ${tarball}" >&2; \
            exit 1; \
        fi; \
        install -m 755 "${bin_path}" "/usr/local/bin/${bin_name}"; \
    }; \
    install_manpage_from_tree() { \
        local tree="$1"; \
        local man_name="$2"; \
        local destination="$3"; \
        local man_path=""; \
        man_path="$(find "${tree}" -type f -name "${man_name}" -print -quit)"; \
        if [ -z "${man_path}" ]; then \
            echo "[ERROR] Missing expected manpage ${man_name} in ${tree}" >&2; \
            exit 1; \
        fi; \
        install -D -m 0644 "${man_path}" "${destination}"; \
    }; \
    install_shell_completion() { \
        local tree="$1"; \
        local source_name="$2"; \
        local destination="$3"; \
        local completion_path=""; \
        completion_path="$(find "${tree}" -type f -name "${source_name}" -print -quit)"; \
        if [ -z "${completion_path}" ]; then \
            echo "[ERROR] Missing expected shell completion ${source_name} in ${tree}" >&2; \
            exit 1; \
        fi; \
        install -D -m 0644 "${completion_path}" "${destination}"; \
    }; \
    build_htop_from_source() { \
        local tarball="$1"; \
        local workdir="/tmp/htop-build"; \
        local build_deps=(autoconf automake build-essential gettext libtool pkg-config libncurses-dev); \
        apt-get update; \
        DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends "${build_deps[@]}"; \
        rm -rf "${workdir}"; \
        mkdir -p "${workdir}"; \
        tar -xzf "${tarball}" -C "${workdir}" --strip-components=1; \
        cd "${workdir}"; \
        if [ -x ./autogen.sh ]; then \
            ./autogen.sh; \
        fi; \
        ./configure --prefix=/usr --sysconfdir=/etc --localstatedir=/var; \
        make -j"$(nproc)"; \
        make install; \
        cd /; \
        rm -rf "${workdir}"; \
        DEBIAN_FRONTEND=noninteractive apt-get purge -y --auto-remove "${build_deps[@]}"; \
        rm -rf /var/lib/apt/lists/*; \
    }; \
    require_file "${DOWNLOADS_DIR}/b2-${B2_VER}-linux"; \
    require_file "${DOWNLOADS_DIR}/b2-${B2_VER}-linux_hashes.txt"; \
    EXPECTED_B2_SHA256="$(grep '^sha256' "${DOWNLOADS_DIR}/b2-${B2_VER}-linux_hashes.txt" | awk '{print $2}')"; \
    echo "${EXPECTED_B2_SHA256}  ${DOWNLOADS_DIR}/b2-${B2_VER}-linux" | sha256sum -c -; \
    install -m 755 "${DOWNLOADS_DIR}/b2-${B2_VER}-linux" /usr/local/bin/b2; \
    require_file "${DOWNLOADS_DIR}/crane-${CRANE_VER}-checksums.txt"; \
    require_file "${DOWNLOADS_DIR}/crane-${CRANE_VER}.tar.gz"; \
    EXPECTED_CRANE_SHA256="$(grep 'go-containerregistry_Linux_x86_64.tar.gz$' "${DOWNLOADS_DIR}/crane-${CRANE_VER}-checksums.txt" | awk '{print $1}')"; \
    echo "${EXPECTED_CRANE_SHA256}  ${DOWNLOADS_DIR}/crane-${CRANE_VER}.tar.gz" | sha256sum -c -; \
    install_from_tar "${DOWNLOADS_DIR}/crane-${CRANE_VER}.tar.gz" crane /tmp/crane-extract; \
    require_file "${DOWNLOADS_DIR}/regctl-${REGCTL_VER}.sha256"; \
    require_file "${DOWNLOADS_DIR}/regctl-${REGCTL_VER}-linux-amd64"; \
    (cd "${DOWNLOADS_DIR}" && sha256sum -c "regctl-${REGCTL_VER}.sha256"); \
    install -m 755 "${DOWNLOADS_DIR}/regctl-${REGCTL_VER}-linux-amd64" /usr/local/bin/regctl; \
    require_file "${DOWNLOADS_DIR}/gdu-${GDU_VER}-sha256sums.txt"; \
    require_file "${DOWNLOADS_DIR}/gdu-${GDU_VER}.tgz"; \
    EXPECTED_GDU_SHA256="$(grep 'gdu_linux_amd64_static.tgz$' "${DOWNLOADS_DIR}/gdu-${GDU_VER}-sha256sums.txt" | awk '{print $1}')"; \
    echo "${EXPECTED_GDU_SHA256}  ${DOWNLOADS_DIR}/gdu-${GDU_VER}.tgz" | sha256sum -c -; \
    mkdir -p /tmp/gdu-extract; \
    tar -xzf "${DOWNLOADS_DIR}/gdu-${GDU_VER}.tgz" -C /tmp/gdu-extract; \
    require_file /tmp/gdu-extract/gdu_linux_amd64_static; \
    install -m 755 /tmp/gdu-extract/gdu_linux_amd64_static /usr/local/bin/gdu; \
    # dust: upstream publishes no checksum file; the staged sidecar carries the GitHub release asset digest. \
    require_file "${DOWNLOADS_DIR}/dust-${DUST_VER}.sha256"; \
    require_file "${DOWNLOADS_DIR}/dust-${DUST_VER}.tar.gz"; \
    (cd "${DOWNLOADS_DIR}" && sha256sum -c "dust-${DUST_VER}.sha256"); \
    install_from_tar "${DOWNLOADS_DIR}/dust-${DUST_VER}.tar.gz" dust /tmp/dust-extract; \
    # ov (pager): .deb verified against the staged upstream checksums file. \
    require_file "${DOWNLOADS_DIR}/ov-${OV_VER}-checksums.txt"; \
    require_file "${DOWNLOADS_DIR}/ov_${OV_VER}_amd64.deb"; \
    (cd "${DOWNLOADS_DIR}" && grep "ov_${OV_VER}_amd64.deb" "ov-${OV_VER}-checksums.txt" | sha256sum -c -); \
    dpkg -i "${DOWNLOADS_DIR}/ov_${OV_VER}_amd64.deb"; \
    # dry (Docker TUI): plain binary verified against the staged upstream checksums file. \
    require_file "${DOWNLOADS_DIR}/dry-${DRY_VER}-checksums.txt"; \
    require_file "${DOWNLOADS_DIR}/dry-${DRY_VER}-linux-amd64"; \
    EXPECTED_DRY_SHA256="$(grep 'dry-linux-amd64$' "${DOWNLOADS_DIR}/dry-${DRY_VER}-checksums.txt" | awk '{print $1}')"; \
    test -n "${EXPECTED_DRY_SHA256}" || { echo "[ERROR] no dry-linux-amd64 line in the staged dry checksums file" >&2; exit 1; }; \
    echo "${EXPECTED_DRY_SHA256}  ${DOWNLOADS_DIR}/dry-${DRY_VER}-linux-amd64" | sha256sum -c -; \
    install -m 755 "${DOWNLOADS_DIR}/dry-${DRY_VER}-linux-amd64" /usr/local/bin/dry; \
    # yazi (file manager, glibc zip): upstream publishes no checksum file; the staged sidecar carries the GitHub release asset digest. \
    require_file "${DOWNLOADS_DIR}/yazi-${YAZI_VER}.sha256"; \
    require_file "${DOWNLOADS_DIR}/yazi-${YAZI_VER}.zip"; \
    (cd "${DOWNLOADS_DIR}" && sha256sum -c "yazi-${YAZI_VER}.sha256"); \
    unzip -q -o "${DOWNLOADS_DIR}/yazi-${YAZI_VER}.zip" -d /tmp/yazi-extract; \
    install -m 755 "$(find /tmp/yazi-extract -type f -name yazi -print -quit)" /usr/local/bin/yazi; \
    install -m 755 "$(find /tmp/yazi-extract -type f -name ya -print -quit)" /usr/local/bin/ya; \
    # sss (unreleased bash script; SSS_VER is the full default-branch commit resolved at staging): sidecar carries the sha256 recorded at staging. \
    require_file "${DOWNLOADS_DIR}/sss-${SSS_VER}.sha256"; \
    require_file "${DOWNLOADS_DIR}/sss-${SSS_VER}"; \
    (cd "${DOWNLOADS_DIR}" && sha256sum -c "sss-${SSS_VER}.sha256"); \
    install -m 755 "${DOWNLOADS_DIR}/sss-${SSS_VER}" /usr/local/bin/sss; \
    require_file "${DOWNLOADS_DIR}/bat-${BAT_VER}.tar.gz"; \
    require_file "${DOWNLOADS_DIR}/delta-${DELTA_VER}.tar.gz"; \
    require_file "${DOWNLOADS_DIR}/fd-${FD_VER}.tar.gz"; \
    require_file "${DOWNLOADS_DIR}/rga-${RGA_VER}.tar.gz"; \
    require_file "${DOWNLOADS_DIR}/ripgrep-${RIPGREP_VER}.tar.gz"; \
    install_from_tar "${DOWNLOADS_DIR}/bat-${BAT_VER}.tar.gz" bat /tmp/bat-extract; \
    install_manpage_from_tree /tmp/bat-extract bat.1 /usr/local/share/man/man1/bat.1; \
    install_shell_completion /tmp/bat-extract bat.bash /usr/share/bash-completion/completions/bat; \
    install_shell_completion /tmp/bat-extract bat.fish /usr/share/fish/vendor_completions.d/bat.fish; \
    install_shell_completion /tmp/bat-extract bat.zsh /usr/share/zsh/vendor-completions/_bat; \
    install_from_tar "${DOWNLOADS_DIR}/delta-${DELTA_VER}.tar.gz" delta /tmp/delta-extract; \
    install_from_tar "${DOWNLOADS_DIR}/fd-${FD_VER}.tar.gz" fd /tmp/fd-extract; \
    install_manpage_from_tree /tmp/fd-extract fd.1 /usr/local/share/man/man1/fd.1; \
    ln -sfn fd /usr/local/bin/fdfind; \
    ln -sfn fd.1 /usr/local/share/man/man1/fdfind.1; \
    install_shell_completion /tmp/fd-extract fd.bash /usr/share/bash-completion/completions/fd; \
    install_shell_completion /tmp/fd-extract fd.fish /usr/share/fish/vendor_completions.d/fd.fish; \
    install_shell_completion /tmp/fd-extract _fd /usr/share/zsh/vendor-completions/_fd; \
    install_from_tar "${DOWNLOADS_DIR}/rga-${RGA_VER}.tar.gz" rga /tmp/rga-extract; \
    install_from_tar "${DOWNLOADS_DIR}/rga-${RGA_VER}.tar.gz" rga-fzf /tmp/rga-extract; \
    install_from_tar "${DOWNLOADS_DIR}/rga-${RGA_VER}.tar.gz" rga-fzf-open /tmp/rga-extract; \
    install_from_tar "${DOWNLOADS_DIR}/rga-${RGA_VER}.tar.gz" rga-preproc /tmp/rga-extract; \
    install_from_tar "${DOWNLOADS_DIR}/ripgrep-${RIPGREP_VER}.tar.gz" rg /tmp/ripgrep-extract; \
    install_manpage_from_tree /tmp/ripgrep-extract rg.1 /usr/local/share/man/man1/rg.1; \
    install_shell_completion /tmp/ripgrep-extract rg.bash /usr/share/bash-completion/completions/rg; \
    install_shell_completion /tmp/ripgrep-extract rg.fish /usr/share/fish/vendor_completions.d/rg.fish; \
    install_shell_completion /tmp/ripgrep-extract _rg /usr/share/zsh/vendor-completions/_rg; \
    require_file "${DOWNLOADS_DIR}/htop-${HTOP_VER}.tar.gz"; \
    build_htop_from_source "${DOWNLOADS_DIR}/htop-${HTOP_VER}.tar.gz"; \
    require_file "${DOWNLOADS_DIR}/shellcheck-${SHELLCHECK_VER}.tar.xz"; \
    tar -xf "${DOWNLOADS_DIR}/shellcheck-${SHELLCHECK_VER}.tar.xz" -C /tmp; \
    install -m 755 "/tmp/shellcheck-v${SHELLCHECK_VER}/shellcheck" /usr/local/bin/shellcheck; \
    require_file "${DOWNLOADS_DIR}/fzf-${FZF_VER}.tar.gz"; \
    tar -xzf "${DOWNLOADS_DIR}/fzf-${FZF_VER}.tar.gz" -C /tmp; \
    install -m 755 /tmp/fzf /usr/local/bin/fzf; \
    require_file "${DOWNLOADS_DIR}/yq-${YQ_VER}-linux_amd64"; \
    install -m 755 "${DOWNLOADS_DIR}/yq-${YQ_VER}-linux_amd64" /usr/local/bin/yq; \
    require_file "${DOWNLOADS_DIR}/gh-${GH_VER}.tar.gz"; \
    tar -xzf "${DOWNLOADS_DIR}/gh-${GH_VER}.tar.gz" -C /tmp; \
    install -m 755 "/tmp/gh_${GH_VER}_linux_amd64/bin/gh" /usr/local/bin/gh; \
    install -d -m 0755 /usr/local/share/man; \
    cp -a "/tmp/gh_${GH_VER}_linux_amd64/share/man/." /usr/local/share/man/; \
    require_file "${DOWNLOADS_DIR}/grpcurl-${GRPCURL_VER}.tar.gz"; \
    install_from_tar "${DOWNLOADS_DIR}/grpcurl-${GRPCURL_VER}.tar.gz" grpcurl /tmp/grpcurl-extract; \
    require_file "${DOWNLOADS_DIR}/consul_${CONSUL_VER}_SHA256SUMS"; \
    require_file "${DOWNLOADS_DIR}/consul_${CONSUL_VER}_linux_amd64.zip"; \
    (cd "${DOWNLOADS_DIR}" && grep "consul_${CONSUL_VER}_linux_amd64.zip" "consul_${CONSUL_VER}_SHA256SUMS" | sha256sum -c -); \
    unzip -q -o "${DOWNLOADS_DIR}/consul_${CONSUL_VER}_linux_amd64.zip" -d /tmp/consul-extract; \
    install -m 755 /tmp/consul-extract/consul /usr/local/bin/consul; \
    require_file "${DOWNLOADS_DIR}/vault_${VAULT_VER}_SHA256SUMS"; \
    require_file "${DOWNLOADS_DIR}/vault_${VAULT_VER}_linux_amd64.zip"; \
    (cd "${DOWNLOADS_DIR}" && grep "vault_${VAULT_VER}_linux_amd64.zip" "vault_${VAULT_VER}_SHA256SUMS" | sha256sum -c -); \
    unzip -q -o "${DOWNLOADS_DIR}/vault_${VAULT_VER}_linux_amd64.zip" -d /tmp/vault-extract; \
    install -m 755 /tmp/vault-extract/vault /usr/local/bin/vault; \
    require_file "${DOWNLOADS_DIR}/awscli-${AWSCLI_VER}.zip"; \
    unzip -q "${DOWNLOADS_DIR}/awscli-${AWSCLI_VER}.zip" -d /tmp/awscli; \
    /tmp/awscli/aws/install -i /usr/local/aws -b /usr/local/bin; \
    # Container inspection tools — installed from pre-staged + checksum-verified artifacts. \
    # dtop: Rust target triple naming; x86_64 → x86_64-unknown-linux-gnu, arm64 → aarch64-unknown-linux-gnu. \
    dtop_arch="$(uname -m)"; \
    case "${dtop_arch}" in \
        x86_64|amd64)   dtop_triple="x86_64-unknown-linux-gnu" ;; \
        aarch64|arm64)  dtop_triple="aarch64-unknown-linux-gnu" ;; \
        *)              echo "[ERROR] Unsupported arch for dtop: ${dtop_arch}" >&2; exit 1 ;; \
    esac; \
    require_file "${DOWNLOADS_DIR}/dtop-${DTOP_VER}-sha256.sum"; \
    require_file "${DOWNLOADS_DIR}/dtop-${DTOP_VER}.tar.gz"; \
    EXPECTED_DTOP_SHA256="$(grep "\*dtop-${dtop_triple}.tar.gz" "${DOWNLOADS_DIR}/dtop-${DTOP_VER}-sha256.sum" | awk '{print $1}')"; \
    echo "${EXPECTED_DTOP_SHA256}  ${DOWNLOADS_DIR}/dtop-${DTOP_VER}.tar.gz" | sha256sum -c -; \
    install_from_tar "${DOWNLOADS_DIR}/dtop-${DTOP_VER}.tar.gz" dtop /tmp/dtop-extract; \
    # lazydocker: uses uname -m arch naming (x86_64 / arm64 / armv7 / armv6). \
    lazydocker_arch="$(uname -m)"; \
    case "${lazydocker_arch}" in \
        x86_64|amd64)   lazydocker_arch="x86_64" ;; \
        aarch64|arm64)  lazydocker_arch="arm64" ;; \
        armv7l|armv7)   lazydocker_arch="armv7" ;; \
        armv6l|armv6)   lazydocker_arch="armv6" ;; \
    esac; \
    require_file "${DOWNLOADS_DIR}/lazydocker-${LAZYDOCKER_VER}-checksums.txt"; \
    require_file "${DOWNLOADS_DIR}/lazydocker-${LAZYDOCKER_VER}.tar.gz"; \
    EXPECTED_LAZYDOCKER_SHA256="$(grep "lazydocker_${LAZYDOCKER_VER}_Linux_${lazydocker_arch}.tar.gz\$" "${DOWNLOADS_DIR}/lazydocker-${LAZYDOCKER_VER}-checksums.txt" | awk '{print $1}')"; \
    echo "${EXPECTED_LAZYDOCKER_SHA256}  ${DOWNLOADS_DIR}/lazydocker-${LAZYDOCKER_VER}.tar.gz" | sha256sum -c -; \
    install_from_tar "${DOWNLOADS_DIR}/lazydocker-${LAZYDOCKER_VER}.tar.gz" lazydocker /tmp/lazydocker-extract; \
    # glances (PyPI): installed at build time with pinned version from tool-versions.env. \
    # NOTE: glances is the single network exception — its transitive dep closure (psutil, \
    # ujson, etc.) is platform+Python-specific; pre-staging all wheels is impractical. \
    python3 -m pip install --no-cache-dir "glances==${GLANCES_VER}"; \
    # dive: uses dpkg architecture naming (amd64 / arm64). \
    dive_arch="$(dpkg --print-architecture)"; \
    require_file "${DOWNLOADS_DIR}/dive-${DIVE_VER}-checksums.txt"; \
    require_file "${DOWNLOADS_DIR}/dive_${DIVE_VER}_linux_${dive_arch}.deb"; \
    (cd "${DOWNLOADS_DIR}" && grep "dive_${DIVE_VER}_linux_${dive_arch}.deb" "dive-${DIVE_VER}-checksums.txt" | sha256sum -c -); \
    dpkg -i "${DOWNLOADS_DIR}/dive_${DIVE_VER}_linux_${dive_arch}.deb"; \
    # syft: pre-staged tar.gz + checksum-verified; replaces insecure get.anchore.io | sh. \
    syft_arch="$(dpkg --print-architecture)"; \
    require_file "${DOWNLOADS_DIR}/syft-${SYFT_VER}-checksums.txt"; \
    require_file "${DOWNLOADS_DIR}/syft-${SYFT_VER}.tar.gz"; \
    EXPECTED_SYFT_SHA256="$(grep "syft_${SYFT_VER}_linux_${syft_arch}.tar.gz\$" "${DOWNLOADS_DIR}/syft-${SYFT_VER}-checksums.txt" | awk '{print $1}')"; \
    echo "${EXPECTED_SYFT_SHA256}  ${DOWNLOADS_DIR}/syft-${SYFT_VER}.tar.gz" | sha256sum -c -; \
    install_from_tar "${DOWNLOADS_DIR}/syft-${SYFT_VER}.tar.gz" syft /tmp/syft-extract; \
    # lnav: JSONL/log viewer (tstack/lnav); ships as a zip with the binary nested \
    # under lnav-<ver>/. No upstream checksum file is published for zip releases. \
    require_file "${DOWNLOADS_DIR}/lnav-${LNAV_VER}-linux-musl-x86_64.zip"; \
    unzip -q "${DOWNLOADS_DIR}/lnav-${LNAV_VER}-linux-musl-x86_64.zip" -d /tmp/lnav-extract; \
    install -m 755 "/tmp/lnav-extract/lnav-${LNAV_VER}/lnav" /usr/local/bin/lnav; \
    install_manpage_from_tree /tmp/lnav-extract lnav.1 /usr/local/share/man/man1/lnav.1; \
    # Security & Debug Tools — installed from pre-staged + checksum-verified artifacts. \
    # hadolint: single static binary (no archive); asset has no version in the name. \
    # The per-asset .sha256 file contains a single line: "<hex>  hadolint-Linux-x86_64". \
    # Extract the hash and reform the check against the renamed local path. \
    require_file "${DOWNLOADS_DIR}/hadolint-${HADOLINT_VER}.sha256"; \
    require_file "${DOWNLOADS_DIR}/hadolint-${HADOLINT_VER}"; \
    EXPECTED_HADOLINT_SHA256="$(grep "hadolint-linux-x86_64" "${DOWNLOADS_DIR}/hadolint-${HADOLINT_VER}.sha256" | awk '{print $1}')"; \
    echo "${EXPECTED_HADOLINT_SHA256}  ${DOWNLOADS_DIR}/hadolint-${HADOLINT_VER}" | sha256sum -c -; \
    install -m 755 "${DOWNLOADS_DIR}/hadolint-${HADOLINT_VER}" /usr/local/bin/hadolint; \
    hadolint --version; \
    # grype: vulnerability scanner (anchore/grype); tar.gz + checksums file. \
    # Saved locally with a version-prefixed name; extract hash and reform check line. \
    grype_arch="$(dpkg --print-architecture)"; \
    require_file "${DOWNLOADS_DIR}/grype-${GRYPE_VER}-checksums.txt"; \
    require_file "${DOWNLOADS_DIR}/grype-${GRYPE_VER}.tar.gz"; \
    EXPECTED_GRYPE_SHA256="$(grep "grype_${GRYPE_VER}_linux_${grype_arch}.tar.gz\$" "${DOWNLOADS_DIR}/grype-${GRYPE_VER}-checksums.txt" | awk '{print $1}')"; \
    echo "${EXPECTED_GRYPE_SHA256}  ${DOWNLOADS_DIR}/grype-${GRYPE_VER}.tar.gz" | sha256sum -c -; \
    install_from_tar "${DOWNLOADS_DIR}/grype-${GRYPE_VER}.tar.gz" grype /tmp/grype-extract; \
    grype version; \
    # cdebug: container debugging tool (iximiuz/cdebug); tar.gz + checksums.txt. \
    # Upstream asset names have NO version embedded (cdebug_linux_amd64.tar.gz). \
    # Saved locally with a version prefix; extract hash and reform check against local name. \
    cdebug_arch="$(dpkg --print-architecture)"; \
    require_file "${DOWNLOADS_DIR}/cdebug-${CDEBUG_VER}-checksums.txt"; \
    require_file "${DOWNLOADS_DIR}/cdebug-${CDEBUG_VER}.tar.gz"; \
    EXPECTED_CDEBUG_SHA256="$(grep "cdebug_linux_${cdebug_arch}.tar.gz\$" "${DOWNLOADS_DIR}/cdebug-${CDEBUG_VER}-checksums.txt" | awk '{print $1}')"; \
    echo "${EXPECTED_CDEBUG_SHA256}  ${DOWNLOADS_DIR}/cdebug-${CDEBUG_VER}.tar.gz" | sha256sum -c -; \
    install_from_tar "${DOWNLOADS_DIR}/cdebug-${CDEBUG_VER}.tar.gz" cdebug /tmp/cdebug-extract; \
    cdebug --version; \
    mandb -q; \
    install -o vscode -g vscode -m 0644 "${TOOL_VERSIONS_ENV}" /tmp/ai-tool-versions.env; \
    ( umask 0002; TOOLS_FILE=/tmp/mdt-inputs/ai-cli-tools.list python3 /tmp/mdt-inputs/install_ai_cli_tools.py root ); \
    mdt-perms fix /opt/mdt/bin; \
    rm -rf \
        /tmp/bat-extract \
        /tmp/crane-extract \
        /tmp/gdu-extract \
        /tmp/dust-extract \
        /tmp/yazi-extract \
        /tmp/grpcurl-extract \
        /tmp/delta-extract \
        /tmp/fd-extract \
        /tmp/antigravity-extract \
        /tmp/rga-extract \
        /tmp/ripgrep-extract \
        "/tmp/shellcheck-v${SHELLCHECK_VER}" \
        /tmp/fzf \
        "/tmp/gh_${GH_VER}_linux_amd64" \
        /tmp/consul-extract \
        /tmp/vault-extract \
        /tmp/dtop-extract \
        /tmp/lazydocker-extract \
        /tmp/syft-extract \
        /tmp/lnav-extract \
        /tmp/grype-extract \
        /tmp/cdebug-extract \
        /tmp/awscli

# npm-based agent CLIs get a distinct image-owned layer and prefix. The prefix is
# group `mdt` (umask 0002 + the setgid roots created above), so the runtime user
# can `npm install -g` / update here without sudo; ~/.local/bin stays last on
# PATH for the user's own additions.
RUN --mount=type=cache,target=/tmp/mdt-build-cache/npm,uid=0,gid=0,sharing=locked \
    --mount=type=bind,from=mdt-build-inputs,source=/inputs,target=/tmp/mdt-inputs \
    set -euo pipefail; \
    umask 0002; \
    set -a; . /tmp/ai-tool-versions.env; set +a; \
    NPM_CONFIG_PREFIX=/opt/mdt/npm NPM_CONFIG_CACHE=/tmp/mdt-build-cache/npm TOOLS_FILE=/tmp/mdt-inputs/ai-cli-tools.list \
        python3 /tmp/mdt-inputs/install_ai_cli_tools.py npm-image; \
    mdt-perms fix /opt/mdt/npm

# Latest PostgreSQL and Redis clients (override versions via build args)
RUN --mount=type=cache,target=/var/cache/apt,sharing=locked \
    --mount=type=cache,target=/var/lib/apt,sharing=locked \
    set -euo pipefail; \
    install -d -m 0755 /etc/apt/keyrings; \
    curl -fsSL https://www.postgresql.org/media/keys/ACCC4CF8.asc | gpg --dearmor -o /etc/apt/keyrings/postgresql.gpg; \
    echo "deb [signed-by=/etc/apt/keyrings/postgresql.gpg] http://apt.postgresql.org/pub/repos/apt $(lsb_release -cs)-pgdg main" > /etc/apt/sources.list.d/pgdg.list; \
    curl -fsSL https://packages.redis.io/gpg | gpg --dearmor -o /etc/apt/keyrings/redis-archive-keyring.gpg; \
    echo "deb [signed-by=/etc/apt/keyrings/redis-archive-keyring.gpg] https://packages.redis.io/deb $(lsb_release -cs) main" > /etc/apt/sources.list.d/redis.list; \
    apt-get update; \
    if [ -n "${POSTGRESQL_CLIENT_VERSION}" ] && [ "${POSTGRESQL_CLIENT_VERSION}" != "latest" ]; then \
        apt-get install -y --no-install-recommends "postgresql-client-${POSTGRESQL_CLIENT_VERSION}"; \
    else \
        apt-get install -y --no-install-recommends postgresql-client; \
    fi; \
    if [ -n "${REDIS_TOOLS_VERSION}" ] && [ "${REDIS_TOOLS_VERSION}" != "latest" ]; then \
        apt-get install -y --no-install-recommends "redis-tools=${REDIS_TOOLS_VERSION}"; \
    else \
        apt-get install -y --no-install-recommends redis-tools; \
    fi; \
    rm -rf /var/lib/apt/lists/*

# ── Docker CLI (client + buildx + compose plugins; NO daemon) ─────────────────
# The mdt image is a cockpit that drives docker against a mounted socket
# (docker-outside-of-docker), so it needs the client + plugins but not dockerd.
# Official Docker apt repo (trixie is published); same keyring pattern as above.
# Source: https://docs.docker.com/engine/install/debian/
RUN --mount=type=cache,target=/var/cache/apt,sharing=locked \
    --mount=type=cache,target=/var/lib/apt,sharing=locked \
    set -euo pipefail; \
    install -d -m 0755 /etc/apt/keyrings; \
    curl -fsSL https://download.docker.com/linux/debian/gpg | gpg --dearmor -o /etc/apt/keyrings/docker.gpg; \
    chmod a+r /etc/apt/keyrings/docker.gpg; \
    echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/debian $(. /etc/os-release && echo "${VERSION_CODENAME}") stable" > /etc/apt/sources.list.d/docker.list; \
    apt-get update; \
    apt-get install -y --no-install-recommends docker-ce-cli docker-buildx-plugin docker-compose-plugin; \
    rm -rf /var/lib/apt/lists/*

# Debian testing, the preview archive: a permanent source (apt/testing.sources) pinned to 100 together with
# oldstable and oldstable-backports (apt/preview-archives.pref) - visible, never auto-selected. Both files
# are copied HERE, after the LAST other `apt-get update` in the image (the docker-cli layer above), so no
# other layer fetches testing indexes and a testing-mirror hiccup cannot fail an unrelated layer. Only the
# skopeo step below runs `apt-get update` with testing configured. The final image has both files. Skopeo has
# no ordering dependency on the layers above (nothing uses it before the manifest listing at the end).
COPY --chmod=0644 apt/testing.sources /etc/apt/sources.list.d/testing.sources
COPY --chmod=0644 apt/preview-archives.pref /etc/apt/preferences.d/preview-archives

# Skopeo from Debian testing (trixie ships 1.18.x, testing 1.22.x). FAILS CLOSED: if testing does not offer
# a skopeo that apt would install, or the install fails, the build stops with a clear message instead of
# silently shipping the older trixie skopeo. Only for skopeo, a temporary pin of 701 (chosen to outrank both the vendor
# origin pins at 700 and stable-backports at 600, so neither a vendor nor a backported skopeo can win) lifts testing's package; the pin is removed in the same RUN, so the image leaves this step with
# testing at 100.
RUN set -euo pipefail; \
    pin=/etc/apt/preferences.d/skopeo-testing; \
    trap 'rm -f "${pin}"' EXIT; \
    printf 'Package: skopeo\nPin: release a=testing\nPin-Priority: 701\n' > "${pin}"; \
    apt-get update; \
    simulated="$(apt-get install --dry-run -y skopeo 2>&1)"; \
    if ! grep -q "^Inst skopeo " <<<"${simulated}"; then \
        echo "[ERROR] Debian testing offers no skopeo that apt would install; refusing to silently keep trixie's skopeo" >&2; \
        exit 1; \
    fi; \
    apt-get install -y --no-install-recommends skopeo; \
    echo "[INFO] skopeo installed from Debian testing: $(skopeo --version)"; \
    rm -f "${pin}"; \
    rm -rf /var/lib/apt/lists/*

# ── Primary Python venv — full development toolkit ────────────────────────────
# Installed into /opt/mdt/venv using the base-image Python. The roots were created
# `root:mdt 2775` up front; every RUN that writes beneath them uses `umask 0002`
# and ends with `mdt-perms fix`, which repairs only entries this RUN created.
# Consumer-facing list: see README.md § "Primary Venv Packages".
RUN --mount=type=cache,target=/tmp/mdt-build-cache/pip,uid=0,gid=0,sharing=locked \
    --mount=type=bind,from=mdt-build-inputs,source=/inputs,target=/tmp/mdt-inputs \
    set -euo pipefail; \
    umask 0002; \
    export PIP_CACHE_DIR=/tmp/mdt-build-cache/pip; \
    python3 -m venv /opt/mdt/venv; \
    /opt/mdt/venv/bin/python -m pip install --upgrade pip setuptools wheel --disable-pip-version-check --quiet; \
    /opt/mdt/venv/bin/python -m pip install --disable-pip-version-check --quiet \
        -r /tmp/mdt-inputs/requirements/toolkit.txt; \
    mdt-perms fix /opt/mdt/venv
# Aider gets its own layer, after the venv+toolkit.txt one above: it's the
# only "venv" mode entry in ai-cli-tools.list, and its own dependency closure
# (tree-sitter grammars, litellm, tokenizers, ...) is the single largest
# contributor in the venv — keeping it a separate RUN makes that visible
# directly in `docker history` instead of requiring a dependency-closure
# probe to split it back out of a merged layer.
RUN --mount=type=cache,target=/tmp/mdt-build-cache/pip,uid=0,gid=0,sharing=locked \
    --mount=type=bind,from=mdt-build-inputs,source=/inputs,target=/tmp/mdt-inputs \
    set -euo pipefail; \
    umask 0002; \
    export PIP_CACHE_DIR=/tmp/mdt-build-cache/pip; \
    set -a; . /tmp/ai-tool-versions.env; set +a; \
    TOOLS_FILE=/tmp/mdt-inputs/ai-cli-tools.list python3 /tmp/mdt-inputs/install_ai_cli_tools.py venv; \
    mdt-perms fix /opt/mdt/venv
# Aider is installed after toolkit.txt and may change packages shared with the
# first-party wheels. Reconcile the primary venv from the single requirements
# source now, before the offline wheel layer; otherwise a successful Aider
# install can silently leave (for example) rich/Pygments below Nyxloom's
# declared runtime floors.
RUN --mount=type=cache,target=/tmp/mdt-build-cache/pip,uid=0,gid=0,sharing=locked \
    --mount=type=bind,from=mdt-build-inputs,source=/inputs,target=/tmp/mdt-inputs \
    set -euo pipefail; \
    umask 0002; \
    export PIP_CACHE_DIR=/tmp/mdt-build-cache/pip; \
    /opt/mdt/venv/bin/python -m pip install \
        --disable-pip-version-check --upgrade --quiet \
        -r /tmp/mdt-inputs/requirements/toolkit.txt; \
    mdt-perms fix /opt/mdt/venv
# ── Secondary Python venvs — lean (uv + debugpy + ruff only) ─────────────────
# Driven by SECONDARY_PYTHON_VERSIONS build arg (space-separated dotted versions, e.g. "3.11 3.9").
# Each version gets /opt/mdt/venvs/py{nodot} (e.g. py311, py39).
# Install project deps on demand: uv pip install -r requirements.txt --python /opt/mdt/venvs/py311/bin/python
# Consumer-facing docs: see README.md § "Multi-Python Devcontainer Variants".
RUN set -euo pipefail; \
    umask 0002; \
    if [ -n "${SECONDARY_PYTHON_VERSIONS}" ]; then \
        for pyver in ${SECONDARY_PYTHON_VERSIONS}; do \
            venv_name="py${pyver//./}"; \
            echo "Installing secondary Python ${pyver} → /opt/mdt/venvs/${venv_name}"; \
            /opt/mdt/venv/bin/uv python install "${pyver}"; \
            /opt/mdt/venv/bin/uv venv --python "${pyver}" "/opt/mdt/venvs/${venv_name}"; \
            /opt/mdt/venv/bin/uv pip install \
                --python "/opt/mdt/venvs/${venv_name}/bin/python" \
                --quiet \
                uv debugpy ruff; \
        done; \
        mdt-perms fix /opt/mdt/venvs /opt/mdt/python; \
    fi
# ── First-party wheels (pip/wheels.list) ─────────────────────────────────────
# Resolved and downloaded pre-build by scripts/resolve-devcontainers-release.py.
# pip/wheels/ holds the .whl files (cli-extended, ciu, cmru, topos, nyxloom, run-gate, cgprofile, augeaswrap and agctl
# from their GitHub Releases; run-gate has no dependencies, cgprofile needs cli-extended and augeaswrap;
# its `report` extra is not installed).
# Installed with --no-index --find-links (no build-time network): each wheel's
# runtime deps must already be in the venv. requirements/toolkit.txt is the
# source of those floors: Jinja2/PyYAML/tomli_w for ciu, textual for topos, and
# rich/pygments plus the shared validation libraries for nyxloom. Keeping the
# floors here makes a missing offline dependency fail during the final venv
# reconciliation, before the first-party wheel layer, rather than being
# discovered there.
# FATAL in every build mode unless the wheel set is EXACTLY the one this build reported
# (scripts/check_wheel_set.py): pip/wheels/ must equal the resolver's RESOLVED.json (no
# leftover, no extra file, matching sha256), a local-dev build's wheels come ONLY from the
# `mdt-local-dev` context (never from pip/wheels/, so they cannot leak into a later
# release build), and together they must supply exactly the distributions wheels.list
# declares. Only the files the check emits are installed, and the installed set with its
# sha256 is recorded in the image (first-party-wheels.json) for the runtime lane.
# Source: https://github.com/volkb79-2/vbpub/releases — first-party project releases.
RUN --mount=type=bind,from=mdt-local-dev,source=/,target=/tmp/mdt-local-dev \
    --mount=type=bind,from=mdt-build-inputs,source=/inputs,target=/tmp/mdt-inputs \
    set -euo pipefail; \
    umask 0002; \
    wheels_dir="/tmp/mdt-inputs/pip/wheels"; \
    wheels_list="/tmp/mdt-inputs/pip/wheels.list"; \
    install -d -m 0755 /usr/local/share/mdt-cockpit; \
    python3 /tmp/mdt-inputs/check_wheel_set.py \
        --wheels-dir "${wheels_dir}" \
        --wheels-list "${wheels_list}" \
        --build-mode "${MDT_BUILD_MODE}" \
        --local-dir /tmp/mdt-local-dev \
        --install-list /tmp/first-party-wheels.install \
        --record /usr/local/share/mdt-cockpit/first-party-wheels.json; \
    chmod 0644 /usr/local/share/mdt-cockpit/first-party-wheels.json; \
    mapfile -t install_files < /tmp/first-party-wheels.install; \
    find_links=(--find-links="${wheels_dir}"); \
    if [ "${MDT_BUILD_MODE}" = "local-dev" ]; then find_links+=(--find-links=/tmp/mdt-local-dev/wheels); fi; \
    /opt/mdt/venv/bin/python -m pip install \
        --disable-pip-version-check \
        --no-index \
        "${find_links[@]}" \
        "${install_files[@]}"; \
    rm -f /tmp/first-party-wheels.install; \
    mdt-perms fix /opt/mdt/venv

# PWMCP instance in /srv (root:mdt 2775, created above). It is installed as the
# unprivileged build user, which is a member of group `mdt`, under umask 0002 —
# the same construction rule as the other trees, and the reason /srv is no longer
# owned by `vscode`. A release build fetches the commit-pinned installer and
# bundle; an explicit local-dev build supplies the verified local ones through
# the `mdt-local-dev` named context (bind-mounted, never copied into a layer).
# /srv is claimed HERE, after the last apt step, and not with the other roots:
# Debian's base-files postinst runs `install_directory srv 755 root` whenever apt
# (re)configures base-files, which silently re-modes /srv to 755 (observed in the
# first real build: the unprivileged PWMCP install below was refused). The final
# `mdt-perms check` proves the mode survived to the end of the build.
RUN set -euo pipefail; \
    install -d -o root -g mdt /srv; \
    chgrp mdt /srv; \
    chmod 2775 /srv; \
    test "$(stat -c '%a %U:%G' /srv)" = "2775 root:mdt"

USER vscode
RUN --mount=type=bind,from=mdt-local-dev,source=/,target=/tmp/mdt-local-dev \
    --mount=type=bind,from=mdt-build-inputs,source=/inputs,target=/tmp/mdt-inputs \
    set -euo pipefail; \
    umask 0002; \
    local_args=(); \
    if [ "${MDT_BUILD_MODE}" = "local-dev" ]; then local_args=(--local-dev-dir /tmp/mdt-local-dev); fi; \
    python3 /tmp/mdt-inputs/install_pwmcp_instance.py \
        --getpy-url "${PWMCP_GETPY_URL}" \
        --getpy-sha256 "${PWMCP_GETPY_SHA256}" \
        --contract-url "${PWMCP_CONTRACT_URL}" \
        --contract-sha256 "${PWMCP_CONTRACT_SHA256}" \
        --version "${PWMCP_VERSION}" \
        "${local_args[@]}"; \
    mdt-perms fix /srv
USER root
# /tmp/ai-tool-versions.env is the one generated file left in /tmp (written by the tool-install RUN, read by the
# npm and venv RUNs); every static build input is bind-mounted from mdt-build-inputs and never lands in a layer.
RUN rm -f /tmp/ai-tool-versions.env
# ── In-container devcontainer finalize (postCreateCommand) ──────────────────
# Baked into the image so any mdt-based repo wires only:
#   "postCreateCommand": "finalize_container_environment.py"
# It runs generic, ciu-AGNOSTIC setup (PATH, aliases, vscode settings, tool
# verification) and brackets it with the consumer's own hooks discovered from
# its .devcontainer/finalize.{pre,post}.d/*.sh — that is where repo-specific (and
# any ciu) setup lives, so mdt ships+encourages ciu without ENFORCING it. The
# symmetric host-side script (initialize_container_environment.py) is NOT baked in
# — it runs on the host before the container exists, so it ships as a vendorable
# template under templates/. See DEVCONTAINER-LIFECYCLE.md.
COPY scripts/finalize_container_environment.py /usr/local/bin/finalize_container_environment.py
COPY scripts/mdt_cli.py /usr/local/bin/mdt_cli.py
COPY scripts/mdt_buildkit_builder.py /usr/local/lib/mdt_buildkit_builder.py
RUN chmod 0755 /usr/local/bin/finalize_container_environment.py

# Operator CLI: host-exec/host-shell (run a command / open a shell in the
# HOST's namespaces via docker-outside-of-docker --privileged --pid=host
# nsenter, for agents/developers who need host-level access from inside the
# devcontainer) + doctor (the cgroup2 mount-flag self-heal that runs
# automatically after every host-exec/host-shell — see customization/mdt and
# host-setup/CGROUP-NOTES.md §5). host-escape is kept as a thin backward-
# compat alias for `mdt host-exec`/`mdt host-shell`.
COPY customization/mdt /usr/local/bin/mdt
COPY customization/host-escape /usr/local/bin/host-escape
COPY customization/claude-od /usr/local/bin/claude-od
RUN chmod 0755 /usr/local/bin/mdt /usr/local/bin/host-escape /usr/local/bin/claude-od

# mdt-tmux: read, reconnect and clean up the per-terminal tmux sessions a VS Code
# reconnect leaves behind (README "VS Code terminal sessions"; the script's `help`
# has the classification rules). It is the only Python CLI installed from scripts/
# at this point, and it uses the stdlib only, so the image's python3 runs it as-is.
COPY --chmod=0755 scripts/mdt-tmux /usr/local/bin/mdt-tmux

# mdt-docker-auth: the docker.io credential source for this shell - the configured VS Code
# generation's socket when one is exported (the helper forwards over it and fails with exit
# 255 otherwise), a one-time repair from an estate credential file, and the measured verdict
# `mdt doctor` reports. Stdlib only; the script's header has the measurements and the
# precedence rules. See docs/DESIGN-GUIDE.md "Docker Hub login has one holder".
COPY --chmod=0755 scripts/mdt-docker-auth.py /usr/local/bin/mdt-docker-auth

# rollout-cockpit-tools.sh: the digest-checked first-party wheel rollout installer. On PATH so
# `cmru`'s post-transaction `[project.auto_install]` (CTL-158/KI-248) resolves it without a
# per-host CMRU_ROLLOUT_INSTALLER export. It reads the group-writable /opt/mdt/venv and needs
# curl (already in the image); running it against a host is an explicit operator action.
COPY --chmod=0755 scripts/rollout-cockpit-tools.sh /usr/local/bin/rollout-cockpit-tools.sh

# Repo-owned consumer template: agents do not auto-discover files under
# /usr/local/share, so projects explicitly copy/adapt this as AGENTS.md and use
# a one-line CLAUDE.md adapter. Exact versions remain in the generated manifest.
COPY templates/AGENTS.md /usr/local/share/mdt-cockpit/AGENTS.md.example

# Canonical user-facing manifest generated directly from live probes
# (pip freeze, dpkg-query, php -m, tool versions). The same manifest is
# extracted post-build into package-manifests-versioned/ so the committed
# and in-image versions are always identical (see build-push.py).
RUN --mount=type=bind,from=mdt-build-inputs,source=/inputs,target=/tmp/mdt-inputs \
    --mount=type=bind,from=mdt-build-metadata,source=/,target=/tmp/mdt-metadata \
    set -euo pipefail; \
    manifest_dir="/usr/local/share/mdt-cockpit"; \
    canonical_manifest="${manifest_dir}/manifest.md"; \
    inventory_manifest="${manifest_dir}/installed-tools-manifest.md"; \
    mkdir -p "${manifest_dir}"; \
    \
    # Build-time-resolved versions of the tools that report no version themselves (dry, sss): this RUN is a \
    # separate shell from the tool-install RUN, so it reads the same staged file. Sourced WITHOUT `set -a`: \
    # the probes below run the tools, and an exported AIDER_COMMIT/AIDER_VER/AIDER_BEFORE is read by aider's \
    # own AIDER_* option prefix (the 20261027 manifest recorded its usage banner as the version). \
    . /tmp/mdt-inputs/tool-versions.env; \
    : "${DRY_VER:?Missing DRY_VER from the staged tool-versions.env}"; \
    : "${SSS_VER:?Missing SSS_VER from the staged tool-versions.env}"; \
    \
    # Derive target package name from PACKAGE_MANIFEST_SOURCE if set
    # (e.g. "package-manifests-versioned/mdt-cockpit/...").
    _pkg_name=""; \
    _manifest_path="${PACKAGE_MANIFEST_SOURCE:-}"; \
    if [ -n "${_manifest_path}" ]; then \
        _pkg_name="$(echo "${_manifest_path}" | cut -d/ -f2)"; \
    fi; \
    if [ -z "${_pkg_name}" ]; then \
        _pkg_name="${OCI_TITLE:-}"; \
    fi; \
    \
    b2_version_output="$(b2 version 2>&1 | head -1 || true)"; \
    if [ -z "${b2_version_output}" ]; then \
        b2_version_output="$(b2 --version 2>&1 | head -1 || true)"; \
    fi; \
    shellcheck_version_output="$(shellcheck --version 2>&1 | awk -F': ' '/version/ {print $2; exit}' || true)"; \
    if [ -z "${shellcheck_version_output}" ]; then \
        shellcheck_version_output="$(shellcheck --version 2>&1 | head -1 || true)"; \
    fi; \
    claudelink_version_output="$(claudelink --version 2>/dev/null | head -1 || true)"; \
    if [ -z "${claudelink_version_output}" ]; then \
        claudelink_version_output="$(npm list -g --prefix /opt/mdt/npm claudelink --depth=0 2>/dev/null | grep 'claudelink@' | sed -n 's/.*claudelink@//p')"; \
    fi; \
    # First-party wheels (pip/wheels.list) and aider: the installed distribution's metadata, not a `--version` \
    # probe (aider's is a configargparse banner that any AIDER_* variable in the environment turns into usage). \
    dist_version() { /opt/mdt/venv/bin/python -c 'import importlib.metadata as m, sys; print(m.version(sys.argv[1]))' "$1" 2>/dev/null || true; }; \
    ciu_version_output="$(dist_version ciu)"; \
    cmru_version_output="$(dist_version cmru)"; \
    topos_version_output="$(dist_version topos)"; \
    nyxloom_version_output="$(dist_version nyxloom)"; \
    run_gate_version_output="$(dist_version run-gate)"; \
    cgprofile_version_output="$(dist_version cgprofile)"; \
    augeaswrap_version_output="$(dist_version augeaswrap)"; \
    agctl_version_output="$(dist_version agctl)"; \
    cli_extended_version_output="$(dist_version cli-extended)"; \
    aider_version_output="$(dist_version aider-chat)"; \
    custom_tooling_file="$(mktemp /tmp/custom-tooling.XXXXXX)"; \
    python_packages_file="$(mktemp /tmp/python-packages.XXXXXX)"; \
    system_packages_file="$(mktemp /tmp/system-packages.XXXXXX)"; \
    php_extensions_file="$(mktemp /tmp/php-extensions.XXXXXX)"; \
    { \
        echo "ksm-optin=${ENABLE_KSM_OPTIN}"; \
        if [ -n "${cmru_version_output}" ]; then \
            echo "cmru=${cmru_version_output}"; \
        else \
            echo "cmru=not-installed"; \
        fi; \
        if [ -n "${ciu_version_output}" ]; then \
            echo "CIU=${ciu_version_output}"; \
        else \
            echo "CIU=not-installed"; \
        fi; \
        echo "topos=${topos_version_output:-not-installed}"; \
        echo "nyxloom=${nyxloom_version_output:-not-installed}"; \
        echo "run-gate=${run_gate_version_output:-not-installed}"; \
        echo "cgprofile=${cgprofile_version_output:-not-installed}"; \
        echo "augeaswrap=${augeaswrap_version_output:-not-installed}"; \
        echo "agctl=${agctl_version_output:-not-installed}"; \
        echo "cli-extended=${cli_extended_version_output:-not-installed}"; \
        if [ -n "${aider_version_output}" ]; then \
            echo "aider=${aider_version_output}"; \
        else \
            echo "aider=not-installed"; \
        fi; \
        if command -v reasonix >/dev/null 2>&1; then \
            echo "reasonix=$(reasonix --version 2>&1 | head -1 || true)"; \
        else \
            echo "reasonix=not-installed"; \
        fi; \
        if command -v openclaw >/dev/null 2>&1; then \
            echo "openclaw=$(openclaw --version 2>&1 | head -1 || true)"; \
        else \
            echo "openclaw=not-installed"; \
        fi; \
        if command -v copilot >/dev/null 2>&1; then \
            echo "copilot=$(copilot --version 2>&1 | head -1 || true)"; \
        else \
            echo "copilot=not-installed"; \
        fi; \
        if command -v opencode >/dev/null 2>&1; then \
            echo "opencode=$(opencode --version 2>&1 | head -1 || true)"; \
        else \
            echo "opencode=not-installed"; \
        fi; \
        if command -v claudelink >/dev/null 2>&1; then \
            echo "claudelink=${claudelink_version_output}"; \
        else \
            echo "claudelink=not-installed"; \
        fi; \
        if command -v pi >/dev/null 2>&1; then \
            echo "pi=$(pi --version 2>&1 | head -1 || true)"; \
        else \
            echo "pi=not-installed"; \
        fi; \
        if command -v agy >/dev/null 2>&1; then \
            echo "antigravity=$(agy --version 2>&1 | head -1)"; \
        else \
            echo "antigravity=not-installed"; \
        fi; \
        if command -v dtop >/dev/null 2>&1; then \
            echo "dtop=$(dtop --version 2>&1 | head -1)"; \
        else \
            echo "dtop=not-installed"; \
        fi; \
        if command -v lazydocker >/dev/null 2>&1; then \
            echo "lazydocker=$(lazydocker --version 2>&1 | awk '/^Version:/ { print $2; exit }')"; \
        else \
            echo "lazydocker=not-installed"; \
        fi; \
        if command -v lnav >/dev/null 2>&1; then \
            echo "lnav=$(lnav -V 2>&1 | awk '{print $2}')"; \
        else \
            echo "lnav=not-installed"; \
        fi; \
        if command -v glances >/dev/null 2>&1; then \
            echo "glances=$(glances --version 2>&1 | head -1)"; \
        else \
            echo "glances=not-installed"; \
        fi; \
        if command -v dive >/dev/null 2>&1; then \
            echo "dive=$(dive --version 2>&1 | head -1)"; \
        else \
            echo "dive=not-installed"; \
        fi; \
        if command -v syft >/dev/null 2>&1; then \
            echo "syft=$(syft --version 2>&1 | head -1)"; \
        else \
            echo "syft=not-installed"; \
        fi; \
        if command -v hadolint >/dev/null 2>&1; then \
            echo "hadolint=$(hadolint --version 2>&1 | head -1)"; \
        else \
            echo "hadolint=not-installed"; \
        fi; \
        if command -v grype >/dev/null 2>&1; then \
            echo "grype=$(grype version 2>&1 | awk '/^Version:/ { print $2; exit }')"; \
        else \
            echo "grype=not-installed"; \
        fi; \
        if command -v cdebug >/dev/null 2>&1; then \
            echo "cdebug=$(cdebug --version 2>&1 | head -1)"; \
        else \
            echo "cdebug=not-installed"; \
        fi; \
        echo "awscli=$(aws --version 2>&1)"; \
        echo "b2=${b2_version_output}"; \
        echo "bat=$(bat --version 2>&1 | head -1)"; \
        echo "crane=$(crane version 2>&1 | head -1)"; \
        echo "gdu=$(gdu --version 2>&1 | awk '/^Version:/ { sub(/^v/, "", $2); print $2; exit }')"; \
        echo "dust=$(dust --version 2>&1 | awk '{ print $2; exit }')"; \
        echo "ov=$(ov --version 2>&1 | awk '/^ov version/ { print $3; exit }')"; \
        echo "dry=${DRY_VER}"; \
        echo "yazi=$(yazi --version 2>&1 | awk '/Version:/ { print $2; exit }')"; \
        echo "sss=unreleased script, default-branch commit ${SSS_VER}"; \
        echo "regctl=$(regctl version 2>&1 | awk '/^VCSTag:/ { sub(/^v/, "", $2); print $2; exit }')"; \
        if command -v claude >/dev/null 2>&1; then \
            # A broken or half-updated CLI must fail the build, not be recorded as an error string. \
            # The assignment's status is the probe's (a failure aborts or is caught here), and \
            # `head -1` is avoided because pipefail would report the pager's SIGPIPE status. \
            v="$(claude --version 2>&1)" || { echo "[ERROR] claude --version failed" >&2; exit 1; }; \
            test -n "${v}" || { echo "[ERROR] claude --version printed nothing" >&2; exit 1; }; \
            echo "claude=${v%%$'\n'*}"; \
        else \
            echo "claude=not-installed"; \
        fi; \
        if command -v codex >/dev/null 2>&1; then \
            v="$(codex --version 2>&1)" || { echo "[ERROR] codex --version failed" >&2; exit 1; }; \
            test -n "${v}" || { echo "[ERROR] codex --version printed nothing" >&2; exit 1; }; \
            echo "codex=${v%%$'\n'*}"; \
        else \
            echo "codex=not-installed"; \
        fi; \
        echo "consul=$(consul version 2>&1 | head -1)"; \
        echo "delta=$(delta --version 2>&1 | head -1)"; \
        echo "fd=$(fd --version 2>&1 | head -1)"; \
        echo "fzf=$(fzf --version 2>&1)"; \
        echo "gh=$(gh --version 2>&1 | head -1)"; \
        echo "nvim=$(nvim --version 2>&1 | head -1 | awk '{print $2}' | sed 's/^v//')"; \
        echo "htop=$(htop --version 2>&1 | head -1)"; \
        echo "nvchad=${NVCHAD_VER}"; \
        echo "node=$(node --version 2>&1 | head -1)"; \
        echo "npm=$(npm --version 2>&1 | head -1)"; \
        echo "grpcurl=$(grpcurl --version 2>&1 | head -1)"; \
        echo "psql=$(psql --version 2>&1)"; \
        echo "redis-cli=$(redis-cli --version 2>&1)"; \
        echo "rga=$(rga --version 2>&1 | head -1)"; \
        echo "ripgrep=$(rg --version 2>&1 | head -1)"; \
        echo "shellcheck=${shellcheck_version_output}"; \
        echo "vault=$(vault version 2>&1 | head -1)"; \
        echo "yq=$(yq --version 2>&1)"; \
        if [ "${INSTALL_PHP}" = "true" ]; then \
            echo "php=$(php --version 2>&1 | head -1)"; \
            if command -v composer >/dev/null 2>&1; then \
                echo "composer=$(composer --version 2>/dev/null | head -1)"; \
            fi; \
        fi; \
    } > "${custom_tooling_file}"; \
    /opt/mdt/venv/bin/pip list --format=freeze > "${python_packages_file}"; \
    # The system-package inventory is apt/packages.list (bind-mounted at /tmp/mdt-inputs/packages.list), never a second \
    # hand-maintained list that drifts from it, plus the packages the vendor-repository layers install \
    # (Docker CLI, Node.js, PostgreSQL and Redis clients). A name that is not installed fails the build. \
    mapfile -t apt_packages < <(sed 's/#.*//' /tmp/mdt-inputs/packages.list | tr -s '[:space:]' '\n' | sed '/^$/d'); \
    test "${#apt_packages[@]}" -gt 0 || { echo "[ERROR] /tmp/mdt-inputs/packages.list yielded no package names" >&2; exit 1; }; \
    dpkg-query -W -f='${Package}=${Version}\n' "${apt_packages[@]}" \
        docker-ce-cli docker-buildx-plugin docker-compose-plugin nodejs 'postgresql-client*' redis-tools \
        | sort -u > "${system_packages_file}"; \
    if [ "${INSTALL_PHP}" = "true" ]; then \
        dpkg-query -W -f='${Package}=${Version}\n' \
            composer "php${PHP_VERSION}-cli" "php${PHP_VERSION}-fpm" "php${PHP_VERSION}-mbstring" "php${PHP_VERSION}-xml" "php${PHP_VERSION}-curl" "php${PHP_VERSION}-zip" "php${PHP_VERSION}-gd" "php${PHP_VERSION}-intl" "php${PHP_VERSION}-xdebug" \
            >> "${system_packages_file}"; \
    fi; \
    if [ "${INSTALL_PHP}" = "true" ]; then \
        php -m 2>/dev/null | tail -n +2 > "${php_extensions_file}"; \
    fi; \
    python3 /tmp/mdt-inputs/manifest_sections.py unified \
        --output "${canonical_manifest}" \
        --debian-version "${DEBIAN_VERSION}" \
        --python-version "${PYTHON_VERSION}" \
        --image-version "${OCI_VERSION}" \
        --built-at "${BUILD_TIMESTAMP}" \
        --devcontainers-release "${DEVCONTAINERS_RELEASE}" \
        --devcontainers-version "${DEVCONTAINERS_VERSION}" \
        --custom-tooling-file "${custom_tooling_file}" \
        --python-packages-file "${python_packages_file}" \
        --system-packages-file "${system_packages_file}" \
        --artifact-metadata "/tmp/mdt-metadata/metadata.json" \
        --description "${OCI_DESCRIPTION_BASE:-${OCI_DESCRIPTION:-}}" \
        --target "${TARGET:-}" \
        --variant "${IMAGE_VARIANT:-}" \
        --package-name "${_pkg_name}" \
        --username "${GITHUB_USERNAME}" \
        --repo "${GITHUB_REPO}" \
        --install-php "${INSTALL_PHP:-false}" \
        --php-extensions-file "${php_extensions_file}" \
        --build-mode "${MDT_BUILD_MODE}" \
        --local-artifacts-json "${MDT_LOCAL_ARTIFACTS_JSON}"; \
    python3 /tmp/mdt-inputs/manifest_sections.py installed \
        --output "${inventory_manifest}" \
        --debian-version "${DEBIAN_VERSION}" \
        --python-version "${PYTHON_VERSION}" \
        --image-version "${OCI_VERSION}" \
        --built-at "${BUILD_TIMESTAMP}" \
        --variant "${IMAGE_VARIANT:-}" \
        --devcontainers-release "${DEVCONTAINERS_RELEASE}" \
        --devcontainers-version "${DEVCONTAINERS_VERSION}" \
        --custom-tooling-file "${custom_tooling_file}" \
        --python-packages-file "${python_packages_file}" \
        --system-packages-file "${system_packages_file}" \
        --artifact-metadata "/tmp/mdt-metadata/metadata.json"; \
    rm -f "${custom_tooling_file}" "${python_packages_file}" "${system_packages_file}" "${php_extensions_file}"; \
    chown root:root "${canonical_manifest}" "${inventory_manifest}"; \
    chmod 644 "${canonical_manifest}" "${inventory_manifest}"; \
    _image_tag="${DEBIAN_VERSION}-py${PYTHON_VERSION}${IMAGE_VARIANT:+-${IMAGE_VARIANT}}-${OCI_VERSION}"; \
    _registry="${REGISTRY:-unpublished.local}"; \
    _image_ref="${_registry}/${GITHUB_USERNAME}/${_pkg_name}:${_image_tag}"; \
    printf '\nIMAGE_MANIFEST="%s"\nINVENTORY_MANIFEST="%s"\nMDT_IMAGE_TAG="%s"\nMDT_IMAGE_REF="%s"\nMDT_IMAGE_VERSION="%s"\nMDT_IMAGE_BUILT_AT="%s"\nMDT_IMAGE_CREATED="%s"\nMDT_IMAGE_REVISION="%s"\n' \
        "${canonical_manifest}" "${inventory_manifest}" "${_image_tag}" "${_image_ref}" \
        "${OCI_VERSION}" "${BUILD_TIMESTAMP}" "${OCI_CREATED}" "${OCI_REVISION}" >> /etc/os-release

# Keep the complete vscode home EMPTY in the image (D7). Nothing the image ships
# lives in the home: tools are under /opt/mdt and /srv, defaults are wired
# system-wide (see the customization RUN above). The only thing moved out of the
# base image's home is Oh My Zsh (VS Code image family), which becomes the
# image-owned /opt/mdt/oh-my-zsh. Everything else a base image or an earlier step
# left there is deleted by name; anything UNKNOWN fails the build instead of being
# silently deleted or shipped, so a new write into the home is noticed.
RUN set -euo pipefail; \
    umask 0002; \
    home=/home/vscode; \
    if [ -L "${home}/.oh-my-zsh" ]; then echo 'ERROR: /home/vscode/.oh-my-zsh is an unclassified symlink' >&2; exit 1; fi; \
    if [ -d "${home}/.oh-my-zsh" ]; then \
        if [ -e /opt/mdt/oh-my-zsh ]; then echo 'ERROR: /opt/mdt/oh-my-zsh already exists' >&2; exit 1; fi; \
        cp -a "${home}/.oh-my-zsh" /opt/mdt/oh-my-zsh; \
        chown -R root:mdt /opt/mdt/oh-my-zsh; \
        mdt-perms fix /opt/mdt/oh-my-zsh; \
        rm -rf "${home}/.oh-my-zsh"; \
    fi; \
    rm -rf "${home}/.cache" "${home}/.npm"; \
    rm -f "${home}/.bashrc" "${home}/.bash_logout" "${home}/.profile" "${home}/.zprofile" "${home}/.zshrc"; \
    for dir in .config .local; do \
        if [ -d "${home}/${dir}" ] && [ -z "$(find "${home}/${dir}" -mindepth 1 -print -quit)" ]; then rmdir "${home}/${dir}"; fi; \
    done; \
    remaining="$(find "${home}" -mindepth 1 -maxdepth 1 -print)"; \
    if [ -n "${remaining}" ]; then \
        echo 'ERROR: image build left entries in /home/vscode; classify and relocate them:' >&2; \
        printf '%s\n' "${remaining}" >&2; \
        exit 1; \
    fi

# The image must not keep the build-only dpkg setting (see MDT_BUILD_UNSAFE_IO above). It is
# removed BEFORE the read-only final assertions below: nothing after the /etc/profile check may
# mention dpkg or apt at all (scripts/test_path_hook.py pins that), and this is the last write.
RUN rm -f /etc/dpkg/dpkg.cfg.d/99-mdt-build-unsafe-io

# Final-stage assertion of the `mdt` group contract (D3): beneath /opt/mdt and /srv
# nothing but symlinks may be outside group mdt, every directory is setgid with
# group rwx, every regular file is group-writable. This only READS (no layer
# change). The image-runtime lane re-checks the same contract in a running
# container.
RUN mdt-perms check /opt/mdt /srv

# Final-stage assertion that /etc/profile still keeps an inherited PATH. /etc/profile is a
# base-files conffile, so a later apt step (or a runtime upgrade of base-files) could reconcile it
# back to the stock unconditional assignments - the same kind of drift that re-moded /srv. This
# only READS; the build fails instead of shipping an image whose login shells drop PATH additions.
RUN grep -qxF '  PATH="${PATH:-/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin}"' /etc/profile \
    && grep -qxF '  PATH="${PATH:-/usr/local/bin:/usr/bin:/bin:/usr/local/games:/usr/games}"' /etc/profile \
    || { echo "ERROR: /etc/profile no longer keeps an inherited PATH (the build patched it earlier; a later step undid that)" >&2; exit 1; }

# ── KSM opt-in: every process in mdt-based containers becomes KSM-mergeable,
# unless disabled at build time via ENABLE_KSM_OPTIN=false (docker-bake.hcl
# resolves that into KSM_OPTIN_LD_PRELOAD — the shim's path, or "" to leave
# LD_PRELOAD unset). Silent by default (KSM_OPTIN_VERBOSE=1 to log); per-command
# opt-out via `LD_PRELOAD= <cmd>`. Decided 2026-07-15: this host trades ksmd CPU
# for RAM. NOTE for tooling that manipulates LD_PRELOAD (sanitizers, valgrind):
# compose their preloads as "theirs:ours" or unset ours for that run.
COPY --from=ksm-build /tmp/ksm-optin.so /usr/local/lib/ksm-optin.so
ENV LD_PRELOAD=${KSM_OPTIN_LD_PRELOAD}

USER vscode

# Long-lived default command for a devcontainer that sets `"overrideCommand": false` and `"init": true`
# (MDT-107). Killing the `sleep` child only starts the next one; SIGTERM from `docker stop` exits 0.
# The base image's own CMD is `python3`, which exits at once without a terminal.
CMD ["/bin/sh", "-c", "trap 'exit 0' TERM; while :; do sleep 3600 & wait $!; done"]

# Keep volatile release metadata after every filesystem instruction. A new
# revision/date must not invalidate apt, tool, or venv layers.
LABEL org.opencontainers.image.title="${OCI_TITLE}" \
    org.opencontainers.image.description="${OCI_DESCRIPTION}" \
    org.opencontainers.image.source="${OCI_SOURCE}" \
    org.opencontainers.image.documentation="${OCI_DOCUMENTATION}" \
    org.opencontainers.image.url="${OCI_URL}" \
    org.opencontainers.image.licenses="${OCI_LICENSES}" \
    org.opencontainers.image.vendor="${OCI_VENDOR}" \
    org.opencontainers.image.version="${OCI_VERSION}" \
    org.opencontainers.image.revision="${OCI_REVISION}" \
    org.opencontainers.image.created="${OCI_CREATED}" \
    net.volkb79.base-devcontainers-release="${DEVCONTAINERS_RELEASE}" \
    net.volkb79.base-devcontainers-version="${DEVCONTAINERS_VERSION}" \
    net.volkb79.mdt.build-mode="${MDT_BUILD_MODE}" \
    net.volkb79.mdt.local-artifacts="${MDT_LOCAL_ARTIFACTS_JSON}"
