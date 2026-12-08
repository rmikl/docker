# opencode — containerized robert setup

Image for the `oc.rmikl.pl` deployment (argo-local `apps/infra/opencode`).
Built amd64-only by the [Infra] Docker pipeline -> Docker Hub `rmikl/opencode`
(master: tag `1.0.<BuildId>`, PR builds: commit hash — use the PR tag to
test before merging).

## What's inside

- `debian:bookworm-slim` + pinned `opencode` (official installer, `--version`),
  `git`, `gh`, `python3`, `jq`, `curl`, `openssh-client`.
- Non-root user `robert` (uid 1000). MCP servers are all remote (mcpproxy),
  so no node/stdio-MCP runtime is needed.
- `seed/` — workspace templates (AGENTS.md, skills/, project
  `.opencode/opencode.json`), copied into the PVC on first start by
  `entrypoint.sh`. Keep `seed/AGENTS.md` + `seed/skills/` in sync with
  `~/robert` on the mac. To re-seed a running PVC: delete `~/robert/.seeded`
  and restart the pod.
- `entrypoint.sh` — seed + optional `argo-local` clone (needs `GH_TOKEN`) +
  git config + `exec "$@"`.

## Config & secrets (all outside the image)

- Config: ConfigMap `opencode-config` (`opencode.json` = the robert config;
  mcpproxy Bearer via `{file:...}` substitution, never hardcoded).
- Files: Secret `opencode-secrets` mounted at `~/.config/opencode/.secrets/`
  (`mcpproxy-cluster-token`, `litellm-home-api-key`) — read by the config
  (`{file:}`) and by `skills/rag-session-distill/scripts/rag.py`.
- Env: `OPENCODE_SERVER_PASSWORD` (web UI login), `OPENROUTER_API_KEY`,
  `GH_TOKEN` — all from `opencode-secrets` (ExternalSecret <- Doppler).

## Auth chain at oc.rmikl.pl

1. ingress-nginx basic auth (`oc-basic-auth` secret, htpasswd line from
   Doppler `AI_OC_BASIC_AUTH_HTPASSWD`).
2. opencode's own server password (`OPENCODE_SERVER_PASSWORD`) — the web UI
   asks for it on first connect ("use password").

## Pipeline note

Master builds only build dirs changed by the push (see
`pipelines/build.yaml` — the old "rebuild everything on master" behaviour
filled the agent disk). This file doubles as the harmless touch that makes
a pipeline-only commit also (re)build this image when needed.