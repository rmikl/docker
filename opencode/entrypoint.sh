#!/bin/bash
# entrypoint for the containerized robert setup (see Dockerfile header).
# 1) seeds the workspace PVC on first start (AGENTS.md, skills/, project
#    config, empty plan/ + repos/), 2) clones argo-local when GH_TOKEN is
#    present (idempotent, INDEPENDENT of the seed marker so existing PVCs
#    self-heal on restart), 3) idempotent git identity/hardening, 4) execs
#    the CMD (opencode serve) as the robert user.
set -eu

WS=/home/robert/robert

# --- one-time workspace seed ---------------------------------------------
if [ ! -e "${WS}/.seeded" ]; then
  echo "entrypoint: seeding workspace ${WS} from /opt/seed"
  cp -a /opt/seed/. "${WS}/"
  mkdir -p "${WS}/plan" "${WS}/repos" "${WS}/.data" "${WS}/.state" "${WS}/.cache"
  touch "${WS}/.seeded"
fi

# --- argo-local clone (idempotent; runs on every start until it succeeds) --
# Read-only in practice — the agents never push (AGENTS.md / repo subagent
# rules). Auth via GIT_ASKPASS so the token is never written into
# .git/config or a credential store.
if [ ! -d "${WS}/repos/argo-local/.git" ]; then
  if [ -n "${GH_TOKEN:-}" ]; then
    export GIT_ASKPASS=/usr/local/bin/oc-askpass.sh
    if git clone https://github.com/rmikl/argo-local.git "${WS}/repos/argo-local"; then
      echo "entrypoint: cloned argo-local"
    else
      echo "entrypoint: WARNING: argo-local clone failed (token expired?)" >&2
    fi
  else
    echo "entrypoint: WARNING: GH_TOKEN not set, skipping argo-local clone" >&2
  fi
fi

# --- git identity + hardening (idempotent, safe on every start) ----------
git config --global user.name "robert"
git config --global user.email "robert@localhost"
git config --global credential.helper ""
git config --global init.defaultBranch main

exec "$@"