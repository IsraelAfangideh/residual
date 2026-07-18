# Shared helpers for the fleet toolkit. Source this file; do not execute it.
# shellcheck shell=bash

# --- output -----------------------------------------------------------------
if [ -t 2 ] && [ -z "${NO_COLOR:-}" ]; then
  _c_red=$'\033[31m'; _c_grn=$'\033[32m'; _c_ylw=$'\033[33m'
  _c_blu=$'\033[34m'; _c_dim=$'\033[2m';  _c_rst=$'\033[0m'
else
  _c_red=; _c_grn=; _c_ylw=; _c_blu=; _c_dim=; _c_rst=
fi

log()  { printf '%s==>%s %s\n'  "$_c_blu" "$_c_rst" "$*" >&2; }
ok()   { printf '%s ok %s %s\n' "$_c_grn" "$_c_rst" "$*" >&2; }
warn() { printf '%swarn%s %s\n' "$_c_ylw" "$_c_rst" "$*" >&2; }
err()  { printf '%sERR%s %s\n'  "$_c_red" "$_c_rst" "$*" >&2; }
die()  { err "$*"; exit 1; }
dim()  { printf '%s%s%s\n' "$_c_dim" "$*" "$_c_rst" >&2; }

# --- helpers ----------------------------------------------------------------
have() { command -v "$1" >/dev/null 2>&1; }

require() {
  local miss=0 c
  for c in "$@"; do have "$c" || { err "missing required command: $c"; miss=1; }; done
  [ "$miss" -eq 0 ] || die "install the missing commands and retry"
}

# confirm "message" -> 0 on yes. Auto-yes with FLEET_YES=1 or when non-interactive.
confirm() {
  [ "${FLEET_YES:-0}" = "1" ] && return 0
  [ -t 0 ] || return 0
  local reply
  printf '%s [y/N] ' "$1" >&2
  read -r reply || return 1
  case "$reply" in [yY] | [yY][eE][sS]) return 0 ;; *) return 1 ;; esac
}

# Absolute path of the fleet root (the directory that contains lib/common.sh).
fleet_root() { ( cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd ); }

# Load config/fleet.env if present, then apply defaults. Idempotent.
load_env() {
  local root envf
  root="$(fleet_root)"
  envf="${FLEET_ENV:-$root/config/fleet.env}"
  if [ -f "$envf" ]; then
    set -a
    # shellcheck disable=SC1090
    . "$envf"
    set +a
  fi
  : "${WORKSPACE_DIR:=$HOME/work}"
  : "${FLEET_CONFIG_DIR:=$HOME/.config/fleet}"
  : "${FLEET_REPOS:=$root/config/repos.tsv}"
  export WORKSPACE_DIR FLEET_CONFIG_DIR FLEET_REPOS
}

# Iterate a repo manifest, calling `cb <clone_url> <setup_cmd>` per entry.
# Manifest format: first whitespace-delimited token is the clone URL; the rest
# of the line (if any) is the setup command. Full-line '#' comments and blank
# lines are ignored.
each_repo() {
  local manifest="$1" cb="$2" line url rest
  [ -f "$manifest" ] || die "manifest not found: $manifest"
  while IFS= read -r line || [ -n "$line" ]; do
    case "$line" in '' | '#'*) continue ;; esac
    read -r url rest <<<"$line"
    [ -n "$url" ] || continue
    "$cb" "$url" "$rest"
  done <"$manifest"
}

# Local directory name for a clone URL (basename minus a trailing .git).
repo_dirname() {
  local url="$1" base
  base="${url##*/}"
  printf '%s\n' "${base%.git}"
}

# Host portion of a clone URL, for either scp-style (git@host:owner/repo) or
# https://host/owner/repo forms. Empty if it cannot be determined.
repo_host() {
  local url="$1"
  case "$url" in
    *://*) url="${url#*://}"; url="${url#*@}"; printf '%s\n' "${url%%/*}" ;;
    *@*:*) url="${url#*@}"; printf '%s\n' "${url%%:*}" ;;
    *) printf '%s\n' '' ;;
  esac
}
