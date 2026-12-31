#!/bin/bash
set -eu

# Runtime prep for the toolbox sshd: host keys, authorized_keys from the
# mounted secret, per-user environment, sane git config — then exec sshd.

# 1. Host key (generated fresh on each start; /tmp is ephemeral).
if [ ! -f /tmp/ssh_host_keys/ssh_host_ed25519_key ]; then
    mkdir -p /tmp/ssh_host_keys
    ssh-keygen -t ed25519 -N "" -f /tmp/ssh_host_keys/ssh_host_ed25519_key >/dev/null 2>&1
fi
chmod 700 /tmp/ssh_host_keys
chmod 600 /tmp/ssh_host_keys/ssh_host_ed25519_key

# 2. authorized_keys from the secret mount; refuse to start without it.
chmod 700 /home/robert/.ssh
SECRETS_SRC=/run/secrets/toolbox/authorized_keys
if [ ! -s "$SECRETS_SRC" ]; then
    echo "entrypoint: missing or empty $SECRETS_SRC — refusing to start sshd" >&2
    exit 1
fi
cp "$SECRETS_SRC" /home/robert/.ssh/authorized_keys
chmod 600 /home/robert/.ssh/authorized_keys

# 3. Per-user environment (PermitUserEnvironment yes in sshd config).
#    SSH sessions get their ENV from this file — sshd does not inherit the
#    container ENV (Dockerfile ENV covers only PID-1-spawned processes).
#    Values of secrets (GH_TOKEN) are passed through, never echoed.
{
    echo 'PATH=/opt/venv/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:/opt/android-sdk/cmdline-tools/latest/bin:/opt/android-sdk/platform-tools'
    echo 'HOME=/home/robert'
    echo 'LANG=C.UTF-8'
    echo 'GIT_TERMINAL_PROMPT=0'
    echo 'GIT_AUTHOR_NAME=rmikl'
    echo 'GIT_AUTHOR_EMAIL=robert.miklas@protonmail.com'
    echo 'GIT_COMMITTER_NAME=rmikl'
    echo 'GIT_COMMITTER_EMAIL=robert.miklas@protonmail.com'
    echo 'JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64'
    echo 'ANDROID_HOME=/opt/android-sdk'
    echo 'ANDROID_SDK_ROOT=/opt/android-sdk'
    # Gradle cache lives on the shared PVC (opencode-shared) so it survives pod restarts.
    echo 'GRADLE_USER_HOME=/home/robert/robert/shared/.cache/gradle'
    for var in KUBERNETES_SERVICE_HOST KUBERNETES_SERVICE_PORT \
               KUBERNETES_SERVICE_PORT_HTTPS GH_TOKEN RENOVATE_GITHUB_TOKEN; do
        if [ -n "${!var:-}" ]; then
            echo "${var}=${!var}"
        fi
    done
} > /home/robert/.ssh/environment
chmod 600 /home/robert/.ssh/environment

# 4. Idempotent git config (HOME is /home/robert for user robert).
git config --global user.name "rmikl"
git config --global user.email "robert.miklas@protonmail.com"
git config --global credential.helper ""
git config --global core.fileMode false
git config --global safe.directory "*"

# 4b. Interactive shell profile (so `tb` / `toolbox` drops into a clear prompt
#     with /opt/venv/bin on PATH).
cat > /home/robert/.bashrc <<'EOF'
export PATH="/opt/venv/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:/opt/android-sdk/cmdline-tools/latest/bin:/opt/android-sdk/platform-tools"
export JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64
export ANDROID_HOME=/opt/android-sdk
export ANDROID_SDK_ROOT=/opt/android-sdk
# Gradle cache lives on the shared PVC (opencode-shared) so it survives pod restarts.
export GRADLE_USER_HOME=/home/robert/robert/shared/.cache/gradle
export PS1='\[\e[1;36m\][toolbox \w]\$\[\e[0m\] '
alias ll='ls -la'
alias k='kubectl'
EOF
cat > /home/robert/.bash_profile <<'EOF'
[ -f ~/.bashrc ] && . ~/.bashrc
EOF

# 5. Hand over to sshd.
exec /usr/sbin/sshd -D -e -f /etc/ssh/sshd_config_toolbox
