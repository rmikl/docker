# robert — containerized opencode setup for the plajster cluster (oc.rmikl.pl).
#
# Base: debian:bookworm-slim, built amd64-only by the [Infra] Docker pipeline
# (repos/docker/pipelines/build.yaml -> Docker Hub rmikl/opencode), same flow
# as mcpproxy/dsh. The opencode binary is a standalone Bun build — no node
# runtime needed, and ALL MCP servers are remote (mcpproxy.rmikl.pl), so no
# stdio-MCP deps either. debian:bookworm-slim matches the glibc baseline the
# other images in this repo assume.
#
# Tooling parity with the local ~/robert setup:
#   - git + gh CLI   -> repo subagent (GitOps repos in ~/robert/repos)
#   - python3        -> skills scripts (rag.py, list_sessions.py — stdlib only)
#   - jq, curl, openssh-client -> general shell tooling the agents use
#
# Layout (user robert, uid 1000, HOME=/home/robert):
#   /home/robert/robert           <- PVC: workspace (AGENTS.md, skills, plan,
#                                    repos) + .data/.state/.cache via XDG_* env
#                                    (mirrors the local ~/robert layout —
#                                    skills/rag-sessions/list_sessions.py
#                                    already knows ~/robert/.data/opencode).
#   /home/robert/.config/opencode <- ConfigMap (opencode.json) + Secret volume
#                                    (.secrets/<token files>, read via {file:}
#                                    substitution in the config and by rag.py).
# Secrets never live in the image. entrypoint.sh seeds the workspace from
# /opt/seed on first start and clones argo-local when GH_TOKEN is present.
FROM debian:bookworm-slim

# Pin in sync with the local install on the mac (~/.opencode/bin/opencode).
ARG OPENCODE_VERSION=2.4.5

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
      ca-certificates curl git jq python3 openssh-client bash tar gzip && \
    rm -rf /var/lib/apt/lists/*

# gh CLI from the official apt repo.
RUN mkdir -p -m 755 /etc/apt/keyrings && \
    curl -fsSL https://cli.github.com/packages/githubcli-archive-keyring.gpg \
      -o /etc/apt/keyrings/githubcli-archive-keyring.gpg && \
    echo "deb [arch=amd64 signed-by=/etc/apt/keyrings/githubcli-archive-keyring.gpg] https://cli.github.com/packages stable main" \
      > /etc/apt/sources.list.d/github-cli.list && \
    apt-get update && \
    apt-get install -y --no-install-recommends gh && \
    rm -rf /var/lib/apt/lists/*

# opencode via the official V2 installer (opencode.ai/install is the legacy
# v1 installer and REJECTS 2.x versions — build 772 died on exactly that).
# Resolves @opencode/cli-linux-x64@2.4.5 from npm. Installs to
# $HOME/.opencode/bin (HOME=/root at build time); move to /usr/local/bin so
# the binary is baked into the image (no re-download on every pod start).
RUN curl -fsSL https://opencode.ai/v2/install | bash -s -- --version "${OPENCODE_VERSION}" --no-modify-path && \
    mv /root/.opencode/bin/opencode /usr/local/bin/opencode && \
    opencode --version

RUN groupadd --gid 1000 robert && \
    useradd --uid 1000 --gid robert --create-home --shell /bin/bash robert && \
    mkdir -p /home/robert/.config/opencode /home/robert/robert && \
    chown -R robert:robert /home/robert

# Workspace seed: AGENTS.md, skills/, project .opencode/opencode.json.
# Copied into the PVC by entrypoint.sh on first start (delete the .seeded
# marker to re-seed).
COPY --chown=robert:robert seed/ /opt/seed/
COPY entrypoint.sh oc-askpass.sh /usr/local/bin/
# Explicit chmod rather than relying on the git-recorded file mode: files
# added via web/API land as 100644 and silently drop the execute bit (same
# trap as deepseek-harness).
RUN chmod 0755 /usr/local/bin/entrypoint.sh /usr/local/bin/oc-askpass.sh

USER robert
WORKDIR /home/robert/robert

# Mirror the local robert layout: XDG dirs inside ~/robert.
ENV HOME=/home/robert \
    XDG_DATA_HOME=/home/robert/robert/.data \
    XDG_STATE_HOME=/home/robert/robert/.state \
    XDG_CACHE_HOME=/home/robert/robert/.cache \
    LANG=C.UTF-8 \
    GIT_TERMINAL_PROMPT=0 \
    OPENCODE_DISABLE_AUTOUPDATE=true

EXPOSE 8080

ENTRYPOINT ["entrypoint.sh"]
CMD ["opencode", "serve", "--hostname", "0.0.0.0", "--port", "8080"]