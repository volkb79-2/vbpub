# pwmcp unified image
# ====================
# Bundles the native Playwright run-server (connect() WS, port 3000),
# @playwright/mcp Streamable HTTP server (MCP surface, port 8931),
# chrome-devtools-mcp (CDP-based profiling, port 8932 via mcp-proxy), AND
# lighthouse-mcp (Lighthouse audit server, port 8933 via mcp-proxy) into
# a single container under a single hostname.
#
# Consumers reach all endpoints from any sibling container on the shared
# Docker network using ONE service alias "pwmcp":
#   ws://pwmcp:3000/              — Playwright connect() (full API, test suites)
#   http://pwmcp:8931/mcp         — @playwright/mcp (AI clients, VS Code Copilot, etc.)
#   http://pwmcp:8932/mcp         — chrome-devtools-mcp (performance tracing, CDP tools)
#   http://pwmcp:8933/mcp         — lighthouse-mcp (Lighthouse audit server)
#
# PLAYWRIGHT_VERSION MUST match the base image tag AND the version connect()
# consumers install (`pip install playwright==<PLAYWRIGHT_VERSION>`).
ARG PLAYWRIGHT_VERSION=1.64.1
ARG PLAYWRIGHT_DISTRO=noble
ARG PLAYWRIGHT_IMAGE_DIGEST=sha256:2f05f8a734509a7b3f26a912639488ee08f58a7b292d14d62271bcff9038768f

# Debian is held at the exact age-vetted release recorded by CMRU.
ARG DEBIAN_RELEASE=bookworm-20261104
ARG DEBIAN_IMAGE_DIGEST=sha256:734a72b3d6142a71993b4bc580ca01d8ca687f77a2c422d96a961d3376b179bc

# Pin @playwright/mcp (templated ARG).
ARG PLAYWRIGHT_MCP_VERSION=0.0.80

# Pin chrome-devtools-mcp (stdio-only CDP MCP server).
ARG CHROME_DEVTOOLS_MCP_VERSION=1.8.0

# Pin mcp-proxy (stdio→streamable-HTTP proxy for chrome-devtools-mcp).
ARG MCP_PROXY_VERSION=6.7.14

# Pin lighthouse (Node API for programmatic audits). NOT installed globally —
# the vendored lighthouse-mcp/package.json declares the exact same version as
# a non-caret dependency (npm resolves the actually-imported copy from THAT
# local install, not any global one). The build below asserts the two stay
# in sync; bump both together when updating this pin.
ARG LIGHTHOUSE_VERSION=13.4.1

# --- ksm-optin build stage ---------------------------------------------
# Compiles containers/pwmcp/ksm-optin.c -- the LD_PRELOAD shim that opts
# every pwmcp process into KSM (Kernel Samepage Merging) via
# prctl(PR_SET_MEMORY_MERGE). Vendored from
# dstdns/tools/ksm-optin/ksm-optin.c and compiled from source here (rather
# than shipping a prebuilt .so, which is arch-fragile). Built in a
# throwaway stage on a small Debian base so the final image never carries
# a compiler toolchain -- only the resulting .so is copied into the final
# stage below. See "KSM Opt-In" in README.md.
FROM debian:${DEBIAN_RELEASE}-slim@${DEBIAN_IMAGE_DIGEST} AS ksm-optin-builder
COPY containers/pwmcp/ksm-optin.c /tmp/ksm-optin.c
RUN apt-get update \
 && apt-get install -y --no-install-recommends gcc libc6-dev \
 && mkdir -p /opt/ksm \
 && cc -shared -fPIC -O2 -o /opt/ksm/ksm-optin.so /tmp/ksm-optin.c \
 && rm -rf /var/lib/apt/lists/*

# Base image digest pinned for reproducibility (resolved via
# 'docker buildx imagetools inspect mcr.microsoft.com/playwright:v<ver>-<distro>').
# Multi-arch manifest digest (linux/amd64 + linux/arm64):
#   mcr.microsoft.com/playwright:v1.62.0-noble@sha256:baed2032d533817f3dbe6425de795788430ba345e819a1201337009ba17c9d07
# Update this digest whenever PLAYWRIGHT_VERSION or PLAYWRIGHT_DISTRO changes.
FROM mcr.microsoft.com/playwright:v${PLAYWRIGHT_VERSION}-${PLAYWRIGHT_DISTRO}@${PLAYWRIGHT_IMAGE_DIGEST}
ARG PLAYWRIGHT_VERSION
ARG PLAYWRIGHT_IMAGE_DIGEST
ARG PLAYWRIGHT_MCP_VERSION
ARG CHROME_DEVTOOLS_MCP_VERSION
ARG MCP_PROXY_VERSION
ARG LIGHTHOUSE_VERSION

LABEL org.opencontainers.image.title="pwmcp" \
      org.opencontainers.image.description="Unified Playwright run-server + @playwright/mcp + chrome-devtools-mcp + lighthouse-mcp, single hostname" \
      org.opencontainers.image.source="https://github.com/volkb79-2/vbpub" \
      org.opencontainers.image.documentation="https://github.com/volkb79-2/vbpub/tree/main/pwmcp"

# Browsers are already present at $PLAYWRIGHT_BROWSERS_PATH for this exact
# version, so skip the postinstall browser download entirely.
ENV PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1

# Default allowed-hosts for standalone usage (no ciu compose override).
# ciu compose will inject the deployment-specific names via this env var.
ENV PWMCP_MCP_ALLOWED_HOSTS="localhost:8931,127.0.0.1:8931"

# Default allowed-hosts for chrome-devtools-mcp (via mcp-proxy, port 8932).
# mcp-proxy does not have a native --allowed-hosts flag; this env var tracks
# the expected hosts for documentation / external-mode Traefik rules.
ENV PWMCP_DEVTOOLS_ALLOWED_HOSTS="localhost:8932,127.0.0.1:8932"

# Default allowed-hosts for lighthouse-mcp (via mcp-proxy, port 8933).
# Same mcp-proxy allowlist gap as devtools-mcp (informational only).
ENV PWMCP_LIGHTHOUSE_ALLOWED_HOSTS="localhost:8933,127.0.0.1:8933"

# Native run-server gateway defaults. Consumers override these through the
# CIU config, but standalone image execution remains safe and bounded.
ENV PWMCP_RUN_SERVER_PORT=3000 \
    PWMCP_RUN_SERVER_UPSTREAM_PORT=3001 \
    PWMCP_MCP_UPSTREAM_PORT=8934 \
    PWMCP_RUN_SERVER_ADMIN_PORT=8940 \
    PWMCP_RUN_SERVER_DEFAULT_LEASE_S=1800 \
    PWMCP_RUN_SERVER_MAX_LEASE_S=7200 \
    PWMCP_RUN_SERVER_MAX_CLIENTS=2 \
    PWMCP_RUN_SERVER_IDLE_RECYCLE_S=30 \
    PWMCP_CONTRACT_PATH=/opt/pwmcp/contract.json

# Run-as-uid–agnostic cache/home. The image's default USER is 1000:1000 (home
# /home/ubuntu, writable by 1000), but consumers commonly OVERRIDE `user:` to a
# hardened uid (e.g. 10001 + cap_drop=ALL). For that uid the base image's home is
# owned by 1000 mode 0750 → unwritable, and @playwright/mcp — which writes its
# per-session browser profile under `XDG_CACHE_HOME || os.homedir()/.cache` —
# fails to launch chromium with EACCES on ~/.cache/ms-playwright-mcp.
# Pin HOME + the XDG cache base to world-writable /tmp (mode 1777) so the image
# works under ANY run-as uid without the consumer needing a compose-level override.
# (Same /tmp-as-writable-runtime pattern already used for supervisord above.)
ENV HOME=/tmp \
    XDG_CACHE_HOME=/tmp/.cache

# KSM (Kernel Samepage Merging) opt-in -- default ON. entrypoint.sh reads
# this and, when "1", sets LD_PRELOAD=/opt/ksm/ksm-optin.so before
# `exec supervisord`; supervisord's children (run-server, the gateway, mcp,
# devtools-mcp, lighthouse-mcp) inherit LD_PRELOAD, so every one of them
# opts in. Set to "0" to disable. The shim itself fails soft: on a host
# kernel <6.4 or with CONFIG_KSM off, the prctl call errors, the shim logs a
# warning, and the process starts normally -- so leaving this on by default
# is safe everywhere. See "KSM Opt-In" in README.md.
ENV PWMCP_KSM_OPTIN=1

# Install playwright JS package (run-server needs it; base image ships only
# browser binaries), @playwright/mcp (MCP Streamable HTTP server), and supervisord
# (PID-1 process manager that reaps children and forwards SIGTERM).
#
# @playwright/mcp is pinned to 0.0.80 (bundles a Playwright 1.63 prerelease
# client, while the service uses the explicitly selected base-image Chromium).
# Review this compatibility relationship when bumping PLAYWRIGHT_VERSION.
#
# TODO(repro): pin supervisor=<ver> — determine the exact apt package version for
# ubuntu noble (24.04) by running: apt-cache show supervisor | grep Version
RUN npm install -g "playwright@${PLAYWRIGHT_VERSION}" "@playwright/mcp@${PLAYWRIGHT_MCP_VERSION}" "chrome-devtools-mcp@${CHROME_DEVTOOLS_MCP_VERSION}" "mcp-proxy@${MCP_PROXY_VERSION}" \
 && npm cache clean --force \
 && apt-get update \
 && apt-get install -y --no-install-recommends supervisor \
 && rm -rf /var/lib/apt/lists/* /tmp/* /var/tmp/*

# Resolve the chromium binary path from the globally-installed playwright JS
# package and write it to a file read by the entrypoint. @playwright/mcp bundles
# its own playwright-core which may target a different chromium revision than the
# one installed in the base image. Using --executable-path bypasses the bundled
# chromium discovery and points directly at the binary that is actually present.
RUN node -e "const {chromium}=require('/usr/lib/node_modules/playwright');process.stdout.write(chromium.executablePath())" \
    > /etc/pwmcp-chromium-path.txt

# supervisord needs a writable runtime dir when running as uid 1000.
# Use /tmp-based paths (already world-writable) instead of /var/run.
RUN mkdir -p /var/log/supervisor \
 && chmod 1777 /var/log/supervisor

# KSM opt-in shim, compiled in the ksm-optin-builder stage above (world
# readable by default from that build, so uid 1000 can load it via
# LD_PRELOAD). entrypoint.sh decides whether to actually set LD_PRELOAD
# based on PWMCP_KSM_OPTIN.
COPY --from=ksm-optin-builder /opt/ksm/ksm-optin.so /opt/ksm/ksm-optin.so

COPY containers/pwmcp/supervisord.conf /etc/supervisor/conf.d/pwmcp.conf
# browser_mode=shared config (P03): both configs are always baked into the
# image; PWMCP_BROWSER_MODE selects which one the entrypoint passes to
# supervisord at container start -- no divergent Dockerfiles.
COPY containers/pwmcp/supervisord.shared.conf /etc/supervisor/conf.d/pwmcp-shared.conf
COPY containers/pwmcp/entrypoint.sh /usr/local/bin/pwmcp-entrypoint.sh
COPY containers/pwmcp/wait-for-cdp.sh /usr/local/bin/wait-for-cdp.sh
COPY containers/pwmcp/pwmcp-ua-args.sh /usr/local/bin/pwmcp-ua-args.sh
RUN chmod +x /usr/local/bin/pwmcp-entrypoint.sh /usr/local/bin/wait-for-cdp.sh /usr/local/bin/pwmcp-ua-args.sh

# PWMCP-09 overridable user agent (opt-in, off by default). The preset table and the
# validator are the client package's own module, copied verbatim so the image and the
# client share ONE source of truth (client/src/pwmcp_client/user_agent.py). entrypoint.sh
# runs it as a script; ua-override applies the matching client hints in shared mode.
COPY client/src/pwmcp_client/user_agent.py /opt/pwmcp/pwmcp_user_agent.py
COPY containers/pwmcp/ua-override/ /opt/pwmcp/ua-override/
COPY containers/pwmcp/supervisord.ua-override.part /etc/supervisor/conf.d/pwmcp-ua-override.part

# Native Playwright traffic passes through a stdlib-only absolute-lease and
# concurrency gateway. The actual run-server is loopback-only on port 3001.
COPY containers/pwmcp/run-server-gateway/ /opt/pwmcp/run-server-gateway/
COPY pwmcp.contract.json /opt/pwmcp/contract.json

# The Playwright MCP CLI's --port mode still exposes its legacy /sse listener.
# Keep that process loopback-only and expose the stream-only /mcp surface through
# this stdlib gateway, which also preserves the Host allowlist.
COPY containers/pwmcp/mcp-gateway/ /opt/pwmcp/mcp-gateway/

# Shared-mode admin API (Node stdlib http only -- no new framework dependency).
COPY containers/pwmcp/admin-server/ /opt/pwmcp/admin-server/

# Install vendored lighthouse-mcp server (dependencies: @modelcontextprotocol/sdk, chrome-launcher, lighthouse).
COPY containers/pwmcp/lighthouse-mcp/ /opt/pwmcp/lighthouse-mcp/
RUN cd /opt/pwmcp/lighthouse-mcp && npm ci --omit=dev && npm cache clean --force \
 && installed="$(node -e "process.stdout.write(require('./node_modules/lighthouse/package.json').version)")" \
 && if [ "$installed" != "${LIGHTHOUSE_VERSION}" ]; then \
      echo "LIGHTHOUSE_VERSION ARG (${LIGHTHOUSE_VERSION}) drifted from lighthouse-mcp/package.json's installed lighthouse (${installed}) — bump both together." >&2; \
      exit 1; \
    fi \
 && rm -rf /tmp/*

# Run as the non-root uid shipped by the base image (compose may override).
USER 1000:1000

# The entrypoint script exports PWMCP_CHROMIUM_PATH then execs supervisord.
# supervisord is PID 1 — it reaps children and forwards SIGTERM to all programs.
ENTRYPOINT ["/usr/local/bin/pwmcp-entrypoint.sh"]
