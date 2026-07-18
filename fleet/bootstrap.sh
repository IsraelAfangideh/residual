#!/usr/bin/env bash
# bootstrap.sh — provision a fat Linux VM to host the Claude Code agent fleet.
#
# Installs Docker (native — no OrbStack), Node.js + Claude Code, uv, tmux, git
# and friends, then tunes the box for many long-running concurrent sessions
# (swap, swappiness, inotify limits, open-file limits).
#
# Idempotent: safe to re-run. Every step checks before it acts.
#
# Usage (run as the user that will run the fleet, with sudo available):
#     ./fleet/bootstrap.sh
# or as root:
#     sudo ./fleet/bootstrap.sh
#
# Targets Debian/Ubuntu (apt). Config comes from config/fleet.env — see
# config/fleet.env.example.
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/common.sh
. "$SCRIPT_DIR/lib/common.sh"
load_env

# --- privilege + target user ------------------------------------------------
if [ "$(id -u)" -eq 0 ]; then
  SUDO=""
  TARGET_USER="${FLEET_USER:-${SUDO_USER:-root}}"
else
  have sudo || die "sudo not found and not running as root"
  SUDO="sudo"
  TARGET_USER="${FLEET_USER:-$(id -un)}"
fi

# Create a dedicated user only if one was explicitly requested and is missing.
if [ -n "${FLEET_USER:-}" ] && ! id -u "$FLEET_USER" >/dev/null 2>&1; then
  log "creating fleet user: $FLEET_USER"
  $SUDO useradd -m -s /bin/bash "$FLEET_USER"
fi

TARGET_HOME="$(getent passwd "$TARGET_USER" | cut -d: -f6)"
[ -n "$TARGET_HOME" ] || die "cannot resolve home directory for $TARGET_USER"

# Run a command as the target user (login shell, so PATH/rc are honored).
as_user() {
  if [ "$(id -un)" = "$TARGET_USER" ]; then
    bash -lc "$*"
  else
    $SUDO -u "$TARGET_USER" -H bash -lc "$*"
  fi
}

log "fleet user      : $TARGET_USER ($TARGET_HOME)"
log "workspace       : $WORKSPACE_DIR"
[ "$TARGET_USER" = root ] && warn "running the fleet as root is discouraged; set FLEET_USER in fleet.env"

# --- distro guard -----------------------------------------------------------
. /etc/os-release 2>/dev/null || die "cannot read /etc/os-release"
case "${ID:-}:${ID_LIKE:-}" in
  *debian* | ubuntu:*) : ;;
  *) die "this bootstrap targets Debian/Ubuntu (apt); detected ID=$ID. Install the equivalents by hand." ;;
esac

export DEBIAN_FRONTEND=noninteractive

# --- base packages ----------------------------------------------------------
install_base() {
  log "installing base packages"
  $SUDO apt-get update -qq
  $SUDO apt-get install -y -qq \
    ca-certificates curl gnupg lsb-release \
    git tmux jq ripgrep unzip build-essential
  ok "base packages present"
}

# --- Docker (native) --------------------------------------------------------
install_docker() {
  if have docker; then ok "docker already installed: $(docker --version)"; return; fi
  log "installing Docker CE"
  $SUDO install -m 0755 -d /etc/apt/keyrings
  curl -fsSL "https://download.docker.com/linux/${ID}/gpg" \
    | $SUDO gpg --dearmor -o /etc/apt/keyrings/docker.gpg
  $SUDO chmod a+r /etc/apt/keyrings/docker.gpg
  # ID / VERSION_CODENAME come from the /etc/os-release sourced at startup.
  local codename="${VERSION_CODENAME:-${UBUNTU_CODENAME:-}}"
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/${ID} ${codename} stable" \
    | $SUDO tee /etc/apt/sources.list.d/docker.list >/dev/null
  $SUDO apt-get update -qq
  $SUDO apt-get install -y -qq \
    docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
  $SUDO systemctl enable --now docker
  ok "docker installed: $(docker --version)"
}

# Add the fleet user to the docker group so it can drive Docker without sudo —
# this is the native replacement for OrbStack's Mac container shim.
enable_docker_group() {
  if id -nG "$TARGET_USER" | tr ' ' '\n' | grep -qx docker; then
    ok "$TARGET_USER already in docker group"
  else
    log "adding $TARGET_USER to docker group"
    $SUDO usermod -aG docker "$TARGET_USER"
    warn "$TARGET_USER must log out/in (or run 'newgrp docker') for group to take effect"
  fi
}

# --- Node.js + Claude Code --------------------------------------------------
install_node() {
  local major="${NODE_MAJOR:-20}"
  if have node && [ "$(node -p 'process.versions.node.split(".")[0]' 2>/dev/null || echo 0)" -ge 18 ]; then
    ok "node already installed: $(node --version)"
  else
    log "installing Node.js ${major}.x (NodeSource)"
    curl -fsSL "https://deb.nodesource.com/setup_${major}.x" | $SUDO -E bash -
    $SUDO apt-get install -y -qq nodejs
    ok "node installed: $(node --version)"
  fi
}

install_claude() {
  if have claude; then ok "Claude Code already installed: $(claude --version 2>/dev/null || echo present)"; return; fi
  log "installing Claude Code (npm -g @anthropic-ai/claude-code)"
  $SUDO npm install -g @anthropic-ai/claude-code
  ok "Claude Code installed"
}

# --- uv (Python) ------------------------------------------------------------
install_uv() {
  if as_user 'command -v uv >/dev/null 2>&1'; then
    ok "uv already installed: $(as_user 'uv --version')"
  else
    log "installing uv for $TARGET_USER"
    as_user 'curl -LsSf https://astral.sh/uv/install.sh | sh'
    ok "uv installed"
  fi
  # Expose uv on the system PATH so non-login shells (dispatchers, cron) see it.
  local uvbin="$TARGET_HOME/.local/bin/uv"
  if [ -x "$uvbin" ] && [ ! -e /usr/local/bin/uv ]; then
    $SUDO ln -sf "$uvbin" /usr/local/bin/uv
    ok "symlinked uv into /usr/local/bin"
  fi
}

# --- system tuning ----------------------------------------------------------
configure_swap() {
  if [ -n "$(swapon --show --noheadings 2>/dev/null)" ]; then
    ok "swap already active: $(swapon --show=NAME,SIZE --noheadings | tr '\n' ' ')"
    return
  fi
  local size="${SWAP_SIZE:-32G}"
  log "creating ${size} swapfile"
  if ! $SUDO fallocate -l "$size" /swapfile 2>/dev/null; then
    warn "fallocate failed; falling back to dd (slower)"
    $SUDO dd if=/dev/zero of=/swapfile bs=1M count="$(numfmt --from=iec "$size" | awk '{print int($1/1048576)}')" status=none
  fi
  $SUDO chmod 600 /swapfile
  $SUDO mkswap /swapfile >/dev/null
  $SUDO swapon /swapfile
  grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' | $SUDO tee -a /etc/fstab >/dev/null
  ok "swap active: $(swapon --show=NAME,SIZE --noheadings | tr '\n' ' ')"
}

configure_sysctl() {
  log "applying sysctl tuning (inotify, swappiness)"
  $SUDO tee /etc/sysctl.d/99-fleet.conf >/dev/null <<EOF
# Managed by fleet/bootstrap.sh — tuning for many concurrent agent sessions.
fs.inotify.max_user_watches = ${INOTIFY_WATCHES:-1048576}
fs.inotify.max_user_instances = ${INOTIFY_INSTANCES:-8192}
vm.swappiness = ${SWAPPINESS:-10}
fs.file-max = ${NOFILE:-1048576}
EOF
  $SUDO sysctl -q --system
  ok "sysctl applied (watches=$(cat /proc/sys/fs/inotify/max_user_watches))"
}

configure_limits() {
  log "raising open-file limits"
  $SUDO tee /etc/security/limits.d/99-fleet.conf >/dev/null <<EOF
# Managed by fleet/bootstrap.sh
*  soft  nofile  ${NOFILE:-1048576}
*  hard  nofile  ${NOFILE:-1048576}
EOF
  ok "nofile limit set to ${NOFILE:-1048576} (takes effect on next login)"
}

# --- workspace + git defaults ----------------------------------------------
prepare_workspace() {
  log "preparing workspace + fleet config dirs"
  as_user "mkdir -p '$WORKSPACE_DIR' '$FLEET_CONFIG_DIR' '$TARGET_HOME/.ssh'"
  as_user "chmod 700 '$FLEET_CONFIG_DIR' '$TARGET_HOME/.ssh'"
  # Long-diff friendliness + push defaults for a headless box.
  as_user "git config --global push.default current || true"
  as_user "git config --global pull.ff only || true"
  ok "workspace ready at $WORKSPACE_DIR"
}

main() {
  install_base
  install_docker
  enable_docker_group
  install_node
  install_claude
  install_uv
  configure_swap
  configure_sysctl
  configure_limits
  prepare_workspace

  echo >&2
  ok "bootstrap complete"
  cat >&2 <<EOF

Next steps:
  1. Re-login (or 'newgrp docker') so the docker group applies.
  2. Authenticate Claude Code:            claude   (then /login)
  3. Set up git auth for your hosts:      ./fleet/bin/fleet-credentials setup
  4. List your repos in config/repos.tsv, then:  ./fleet/bin/fleet-clone
  5. Sanity-check the box:                ./fleet/bin/fleet-doctor

Drive it from your Mac over SSH; sessions live in tmux so you can detach and
reattach from laptop or phone. See fleet/README.md.
EOF
}

main "$@"
