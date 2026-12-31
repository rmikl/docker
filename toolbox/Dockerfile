# robert — "Swiss Army Knife" toolbox container for the plajster cluster,
# meant to sit next to the opencode container (same user model: robert,
# uid 1000, HOME=/home/robert).
#
# Base: debian:bookworm-slim, built amd64-only by the [Infra] Docker pipeline
# (repos/docker/pipelines/build.yaml -> Docker Hub rmikl/toolbox:1.0.<BUILDID>).
# debian:bookworm-slim matches the glibc baseline the other images in this
# repo assume.
#
# Purpose: k8s/gitops debug + scripting box (kubectl, helm, kustomize,
# argocd, stern, kubeconform, yq, sops, terraform, uv + python venv with a broad
# library set, sshpass, Azure CLI, full network/diagnostic toolkit) with a non-root
# sshd on :2222 — publickey auth ONLY (key seeded from a mounted secret by
# entrypoint.sh, host keys generated at runtime under /tmp). Secrets never
# live in the image. Also an Android build toolchain (JDK 17 + cmdline-tools
# + platform 35 + build-tools 35.0.0; no NDK, no CMake, no emulator) for
# Kotlin/Compose builds (e.g. linking the sherpa-onnx AAR).
FROM debian:bookworm-slim

# Tool versions pinned here; bump deliberately (ArgoCD/GitOps parity matters).
# Android cmdline-tools pinned by build number (dl.google.com zip is versioned
# by build, "latest" alias always tracks this one build).
ARG ANDROID_CMDLINE_TOOLS_BUILD=13114758
ARG KUBECTL_VERSION=v1.36.3
ARG HELM_VERSION=v3.22.2
ARG KUSTOMIZE_VERSION=v5.8.3
ARG ARGOCD_VERSION=v3.6.6
ARG STERN_VERSION=1.35.0
ARG KUBECONFORM_VERSION=v0.8.0
ARG TALOSCTL_VERSION=v1.15.0
ARG TERRAFORM_VERSION=1.17.3
ARG YQ_VERSION=v4.54.3
ARG SOPS_VERSION=v3.13.3
ARG UV_VERSION=0.13.14
ARG NODE_VERSION=22.16.0
# Pin Renovate CLI (docs 45.40.2; min 39.106.0 ze względu na GHSA-3F44-XW83-3PMG).
ARG RENOVATE_VERSION=45.40.2
# jenkins-lint (jenkinsci, MIT, Rust static musl amd64) — używany przez Etap 0
# Jenkinsfile CI (lint samej procedury deklaratywnej). Asset x86_64 musl zweryfikowany
# 2026-12-20 (release v2.4.4, HTTP 200).
ARG JENKINS_LINT_VERSION=v2.4.4

# Core tooling for shell work, networking, ssh and python.
RUN apt-get update && \
    apt-get install -y --no-install-recommends \
      bash ca-certificates curl wget gnupg git jq yamllint \
      openssh-client openssh-server rsync \
      dnsutils iputils-ping traceroute mtr-tiny iproute2 netcat-openbsd \
      nmap openssl httpie postgresql-client sqlite3 \
      ripgrep fd-find procps tree diffutils patch vim-tiny \
      unzip tar gzip bzip2 zstd zip age python3 python3-venv python3-pip \
      openjdk-17-jdk libstdc++6 zlib1g && \
    rm -rf /var/lib/apt/lists/* && \
    ln -sf /usr/bin/fdfind /usr/local/bin/fd

# gh CLI + Doppler CLI from their official apt repos (pattern per
# opencode/Dockerfile).
RUN mkdir -p -m 755 /etc/apt/keyrings && \
    curl -fsSL https://cli.github.com/packages/githubcli-archive-keyring.gpg \
      -o /etc/apt/keyrings/githubcli-archive-keyring.gpg && \
    echo "deb [arch=amd64 signed-by=/etc/apt/keyrings/githubcli-archive-keyring.gpg] https://cli.github.com/packages stable main" \
      > /etc/apt/sources.list.d/github-cli.list && \
    curl -fsSL https://packages.doppler.com/public/cli/gpg.DE2A7741A397C129.key \
      | gpg --dearmor -o /usr/share/keyrings/doppler-archive-keyring.gpg && \
    echo "deb [signed-by=/usr/share/keyrings/doppler-archive-keyring.gpg] https://packages.doppler.com/public/cli/deb/debian any-version main" \
      > /etc/apt/sources.list.d/doppler-cli.list && \
    apt-get update && \
    apt-get install -y --no-install-recommends gh doppler && \
    rm -rf /var/lib/apt/lists/*

# Extended on-call toolkit: ssh password auth, traffic capture, system and
# storage diagnostics, SMB/CIFS + NFS for NAS debugging, VPN keys. No
# credentials are baked in — sshpass must get the password at runtime from
# the operator (SSH_ASKPASS / stdin), never from an image layer.
RUN apt-get update && \
    apt-get install -y --no-install-recommends \
      sshpass lsb-release apt-transport-https \
      htop iotop sysstat lsof strace ltrace gdb bc \
      tmux screen shellcheck moreutils ncdu zsh bash-completion colordiff \
      tcpdump ngrep socat iperf3 iftop nethogs bmon vnstat whois ipcalc \
      ethtool pciutils dmidecode lm-sensors smartmontools hdparm \
      smbclient cifs-utils nfs-common wireguard-tools && \
    rm -rf /var/lib/apt/lists/*

# Azure CLI (az) — NOT baked in: the deb costs ~640 MB on disk, too heavy for
# a Jenkins sidecar image. If az is needed at runtime, install it on demand:
#   curl -fsSL https://packages.microsoft.com/keys/microsoft.asc \
#     | gpg --dearmor -o /etc/apt/keyrings/microsoft.gpg && \
#     echo "deb [arch=amd64 signed-by=/etc/apt/keyrings/microsoft.gpg] https://packages.microsoft.com/repos/azure-cli/ bookworm main" \
#       > /etc/apt/sources.list.d/azure-cli.list && \
#     apt-get update && apt-get install -y --no-install-recommends azure-cli
# (Azure DevOps REST is also reachable with curl + AZURE_DEVOPS_TOKEN.)

# kubectl (+ sha256 verification).
RUN curl -fsSL "https://dl.k8s.io/release/${KUBECTL_VERSION}/bin/linux/amd64/kubectl" -o /usr/local/bin/kubectl && \
    curl -fsSL "https://dl.k8s.io/release/${KUBECTL_VERSION}/bin/linux/amd64/kubectl.sha256" -o /tmp/kubectl.sha256 && \
    echo "$(cat /tmp/kubectl.sha256)  /usr/local/bin/kubectl" | sha256sum -c - && \
    chmod 0755 /usr/local/bin/kubectl && \
    rm -f /tmp/kubectl.sha256

# helm
RUN curl -fsSL "https://get.helm.sh/helm-${HELM_VERSION}-linux-amd64.tar.gz" -o /tmp/helm.tar.gz && \
    tar -xzf /tmp/helm.tar.gz -C /tmp linux-amd64/helm && \
    install -m 0755 /tmp/linux-amd64/helm /usr/local/bin/helm && \
    rm -rf /tmp/helm.tar.gz /tmp/linux-amd64

# kustomize
RUN curl -fsSL "https://github.com/kubernetes-sigs/kustomize/releases/download/kustomize%2F${KUSTOMIZE_VERSION}/kustomize_${KUSTOMIZE_VERSION}_linux_amd64.tar.gz" -o /tmp/kustomize.tar.gz && \
    tar -xzf /tmp/kustomize.tar.gz -C /tmp kustomize && \
    install -m 0755 /tmp/kustomize /usr/local/bin/kustomize && \
    rm -rf /tmp/kustomize.tar.gz /tmp/kustomize

# argocd
RUN curl -fsSL "https://github.com/argoproj/argo-cd/releases/download/${ARGOCD_VERSION}/argocd-linux-amd64" -o /usr/local/bin/argocd && \
    chmod 0755 /usr/local/bin/argocd

# stern
RUN curl -fsSL "https://github.com/stern/stern/releases/download/v${STERN_VERSION}/stern_${STERN_VERSION}_linux_amd64.tar.gz" -o /tmp/stern.tar.gz && \
    tar -xzf /tmp/stern.tar.gz -C /tmp stern && \
    install -m 0755 /tmp/stern /usr/local/bin/stern && \
    rm -rf /tmp/stern.tar.gz /tmp/stern

# kubeconform
RUN curl -fsSL "https://github.com/yannh/kubeconform/releases/download/${KUBECONFORM_VERSION}/kubeconform-linux-amd64.tar.gz" -o /tmp/kubeconform.tar.gz && \
    tar -xzf /tmp/kubeconform.tar.gz -C /tmp kubeconform && \
    install -m 0755 /tmp/kubeconform /usr/local/bin/kubeconform && \
    rm -rf /tmp/kubeconform.tar.gz /tmp/kubeconform

# yq
RUN curl -fsSL "https://github.com/mikefarah/yq/releases/download/${YQ_VERSION}/yq_linux_amd64" -o /usr/local/bin/yq && \
    chmod 0755 /usr/local/bin/yq

# sops
RUN curl -fsSL "https://github.com/getsops/sops/releases/download/${SOPS_VERSION}/sops-${SOPS_VERSION}.linux.amd64" -o /usr/local/bin/sops && \
    chmod 0755 /usr/local/bin/sops

# talosctl — klient Talos (diagnostyka węzłów: dmesg/logs/service/read-only).
# Wersja spięta z klastrem (Talos v1.15.0). Oficjalny binarny release amd64.
RUN curl -fsSL "https://github.com/siderolabs/talos/releases/download/${TALOSCTL_VERSION}/talosctl-linux-amd64" -o /usr/local/bin/talosctl && \
    chmod 0755 /usr/local/bin/talosctl

# terraform — IaC dla repo infrastructure (LXC/proxy; unzip jest w warstwie apt).
RUN curl -fsSL "https://releases.hashicorp.com/terraform/${TERRAFORM_VERSION}/terraform_${TERRAFORM_VERSION}_linux_amd64.zip" \
      -o /tmp/terraform.zip && \
    unzip -q /tmp/terraform.zip -d /tmp/terraform && \
    install -m 0755 /tmp/terraform/terraform /usr/local/bin/terraform && \
    rm -rf /tmp/terraform.zip /tmp/terraform

# trivy — k8s/IaC/image scanning. Single .deb from the GitHub release
# (baked into the layer; the vuln DB is downloaded at runtime to ~/.cache/trivy,
# which sits on the shared PVC and stays warm across runs).
ARG TRIVY_VERSION=0.77.0
RUN curl -fsSL "https://github.com/aquasecurity/trivy/releases/download/v${TRIVY_VERSION}/trivy_${TRIVY_VERSION}_Linux-64bit.deb" \
      -o /tmp/trivy.deb && \
    dpkg -i /tmp/trivy.deb && \
    rm -f /tmp/trivy.deb

# opencode CLI via the official V2 installer — same pattern/pin as
# docker/opencode/Dockerfile (opencode.ai/install is the legacy v1 installer
# and REJECTS 2.x versions). Installs to $HOME/.opencode/bin (HOME=/root at
# build time); move to /usr/local/bin so the binary is baked into the image.
ARG OPENCODE_VERSION=2.4.5
RUN curl -fsSL https://opencode.ai/v2/install | bash -s -- --version "${OPENCODE_VERSION}" --no-modify-path && \
    mv /root/.opencode/bin/opencode /usr/local/bin/opencode && \
    opencode --version

# jenkins-lint — statyczny binarz Rust (musl) bez zależności runtime.
# Single URL, wykrywa aktualny asset przez redirect do właściwego tagu.
RUN curl -fsSL "https://github.com/jenkinsci/jenkins-lint/releases/download/${JENKINS_LINT_VERSION}/jenkins-lint-x86_64-unknown-linux-musl.tar.gz" \
      -o /tmp/jenkins-lint.tar.gz && \
    tar -xzf /tmp/jenkins-lint.tar.gz -C /tmp jenkins-lint && \
    install -m 0755 /tmp/jenkins-lint /usr/local/bin/jenkins-lint && \
    rm -f /tmp/jenkins-lint.tar.gz /tmp/jenkins-lint

# uv + uvx
RUN curl -fsSL "https://github.com/astral-sh/uv/releases/download/${UV_VERSION}/uv-x86_64-unknown-linux-gnu.tar.gz" -o /tmp/uv.tar.gz && \
    tar -xzf /tmp/uv.tar.gz -C /tmp && \
    install -m 0755 /tmp/uv-x86_64-unknown-linux-gnu/uv /usr/local/bin/uv && \
    install -m 0755 /tmp/uv-x86_64-unknown-linux-gnu/uvx /usr/local/bin/uvx && \
    rm -rf /tmp/uv.tar.gz /tmp/uv-x86_64-unknown-linux-gnu

# Node + Renovate CLI — self-hosted Renovate uruchamiany z toolboxa przez
# `tb renovate` (zamiast CronJoba/Job-a w klastrze). Node 22 (LTS) z oficjalnego
# tarballu; CLI pinowana globalnie, cache ląduje w HOME na opencode-shared (RWX SMB).
RUN curl -fsSL "https://nodejs.org/dist/v${NODE_VERSION}/node-v${NODE_VERSION}-linux-x64.tar.xz" \
      -o /tmp/node.tar.xz && \
    tar -xJf /tmp/node.tar.xz -C /opt && \
    mv "/opt/node-v${NODE_VERSION}-linux-x64" /opt/node && \
    ln -sf /opt/node/bin/node /usr/local/bin/node && \
    ln -sf /opt/node/bin/npm /usr/local/bin/npm && \
    npm install -g --prefix /usr/local --no-audit --no-fund "renovate@${RENOVATE_VERSION}" && \
    rm -f /tmp/node.tar.xz

# Python venv with the usual scripting/automation libs (no system pip installs).
RUN python3 -m venv /opt/venv && \
    /opt/venv/bin/pip install --no-cache-dir --upgrade pip && \
    /opt/venv/bin/pip install --no-cache-dir \
      pyyaml ruamel.yaml kubernetes requests httpx "psycopg[binary]" \
      jsonschema jinja2 pydantic paramiko rich \
      boto3 docker redis sqlalchemy alembic pymongo \
      pandas numpy scapy dnspython netaddr cryptography pyjwt msal \
      azure-identity azure-core azure-mgmt-core azure-mgmt-resource \
      azure-mgmt-compute azure-mgmt-containerregistry \
      azure-storage-blob azure-keyvault-secrets \
      typer click loguru tenacity tabulate python-dateutil pytz croniter \
      deepdiff xmltodict jsonpath-ng pytest ruff

# Android SDK toolchain (JDK 17 already installed above; no NDK, no CMake,
# no emulator — only what a Kotlin/Compose + sherpa-onnx AAR build needs).
# sdkmanager writes under /opt, so this whole layer runs as root BEFORE the
# non-root user is created; ownership is handed over in the user layer below.
# (~200-300 MB on disk after install; no leftover zip in the layer. The
# cmdline-tools zip has no 'latest' dir — it always unpacks to
# 'cmdline-tools', hence the mv to the sdkmanager-pinned layout.)
RUN mkdir -p /opt/android-sdk/cmdline-tools && \
    curl -fsSL "https://dl.google.com/android/repository/commandlinetools-linux-${ANDROID_CMDLINE_TOOLS_BUILD}_latest.zip" \
      -o /tmp/cmdline-tools.zip && \
    unzip -q /tmp/cmdline-tools.zip -d /tmp && \
    mv /tmp/cmdline-tools /opt/android-sdk/cmdline-tools/latest && \
    rm -f /tmp/cmdline-tools.zip && \
    yes | /opt/android-sdk/cmdline-tools/latest/bin/sdkmanager --licenses && \
    yes | /opt/android-sdk/cmdline-tools/latest/bin/sdkmanager \
      "platform-tools" "platforms;android-35" "build-tools;35.0.0"

# Non-root user mirroring the local ~/robert layout.
# usermod -p '*': unlock account for pubkey auth with UsePAM no (password login
# stays impossible; default '!' in /etc/shadow makes sshd reject pubkeys).
# /run/sshd: privilege separation dir required by OpenSSH on Debian (normally
# created by systemd-tmpfiles, absent in container images).
# /opt/android-sdk: SDK dirs land here as root; hand them to robert so he
# can sdkmanager-install extra packages at runtime.
RUN groupadd --gid 1000 robert && \
    useradd --uid 1000 --gid robert --create-home --shell /bin/bash robert && \
    usermod -p '*' robert && \
    mkdir -p /home/robert/robert/shared /home/robert/robert/repos /home/robert/.ssh /run/sshd && \
    chmod 0755 /home/robert /run/sshd && \
    chmod 0700 /home/robert/.ssh && \
    chown -R robert:robert /home/robert /opt/venv /opt/android-sdk

COPY sshd_config_toolbox /etc/ssh/sshd_config_toolbox
COPY entrypoint.sh /usr/local/bin/entrypoint.sh
# Explicit chmod rather than relying on the git-recorded file mode (same trap
# as opencode/Dockerfile).
RUN chmod 0755 /usr/local/bin/entrypoint.sh

# Smoke-test: every key binary answers a version flag.
RUN kubectl version --client && \
    helm version && \
    kustomize version && \
    argocd version --client && \
    stern --version && \
    kubeconform -v && \
    talosctl version --client --short && \
    terraform version && \
    yq --version && \
    jenkins-lint --version && \
    sops --version && \
    yamllint --version && \
    trivy --version && \
    opencode --version && \
    uv --version && \
    gh --version && \
    doppler --version && \
    node --version && \
    renovate --version && \
    java -version && \
    /opt/android-sdk/cmdline-tools/latest/bin/sdkmanager --version && \
    /opt/venv/bin/python3 -c "import yaml, ruamel.yaml, kubernetes, requests, httpx, psycopg, jsonschema, jinja2, pydantic, paramiko, rich, boto3, docker, redis, sqlalchemy, pandas, numpy, scapy, dns, azure.identity, azure.mgmt.resource, msal, typer, loguru, pytest" && \
    sshpass -V && \
    for b in tcpdump htop lsof strace socat smbclient iperf3 ncdu tmux; do command -v "$b" >/dev/null || { echo "brak binarki: $b" >&2; exit 1; }; done

USER robert
WORKDIR /home/robert/robert

# Java/Android toolchain env. GRADLE_USER_HOME sits on the shared PVC
# (opencode-shared, RWX SMB), so the Gradle dependency cache survives pod
# restarts and stays warm across runs.
ENV HOME=/home/robert \
    JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64 \
    ANDROID_HOME=/opt/android-sdk \
    ANDROID_SDK_ROOT=/opt/android-sdk \
    GRADLE_USER_HOME=/home/robert/robert/shared/.cache/gradle \
    LANG=C.UTF-8 \
    GIT_TERMINAL_PROMPT=0 \
    GIT_AUTHOR_NAME=rmikl \
    GIT_AUTHOR_EMAIL=robert.miklas@protonmail.com \
    GIT_COMMITTER_NAME=rmikl \
    GIT_COMMITTER_EMAIL=robert.miklas@protonmail.com \
    PATH=/opt/venv/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:/opt/android-sdk/cmdline-tools/latest/bin:/opt/android-sdk/platform-tools

EXPOSE 2222

ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
