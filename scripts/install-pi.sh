#!/usr/bin/env bash
# SoundMask Pro — Lightweight One-Command Raspberry Pi Installer
# Usage:
#   curl -fsSL https://raw.githubusercontent.com/ProbablyModded/SoundMask_Pro/main/scripts/install-pi.sh | sudo bash
# Options:
#   --with-esp32      Install arduino-cli, ESP32 core, NeoPixel & ArduinoJson for in-app flashing
#   --esp32-only      Only install/repair the ESP32-C3 flashing toolchain for the soundmask user
#   --port PORT       Web UI port (default: 80)
#   --hostname NAME   mDNS hostname (default: soundmask -> http://soundmask.local)
#   --branch BRANCH   Git branch to track for auto-updates (default: main)
#   --repo URL        Git repo URL (default: https://github.com/ProbablyModded/SoundMask_Pro.git)
#   --uninstall       Stop/remove SoundMask services and /opt/SoundMask (keeps /var/lib/soundmask backup)
set -euo pipefail

REPO_URL="${SOUNDMASK_REPO_URL:-https://github.com/ProbablyModded/SoundMask_Pro.git}"
BRANCH="main"
WEB_PORT="80"
MDNS_HOST="soundmask"
WITH_ESP32=0
ESP32_ONLY=0
UNINSTALL=0

APP_ROOT="/opt/SoundMask"
DATA_ROOT="/var/lib/soundmask"
CONFIG_ROOT="/etc/soundmask"
ENV_FILE="$CONFIG_ROOT/soundmask.env"
PI_MARKER="$CONFIG_ROOT/.pi-install"
APP_USER="soundmask"
APP_GROUP="soundmask"
SERVICE_NAME="soundmask.service"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --with-esp32) WITH_ESP32=1; shift ;;
    --esp32-only) WITH_ESP32=1; ESP32_ONLY=1; shift ;;
    --port) WEB_PORT="$2"; shift 2 ;;
    --hostname) MDNS_HOST="$2"; shift 2 ;;
    --branch) BRANCH="$2"; shift 2 ;;
    --repo) REPO_URL="$2"; shift 2 ;;
    --uninstall) UNINSTALL=1; shift ;;
    -h|--help)
      sed -n '2,12p' "$0"
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      exit 1
      ;;
  esac
done

if [[ "${EUID}" -eq 0 ]]; then
  SUDO=""
else
  if ! command -v sudo >/dev/null 2>&1; then
    echo "Please run as root or install sudo." >&2
    exit 1
  fi
  SUDO="sudo"
fi

run_root() {
  if [[ -n "$SUDO" ]]; then
    "$SUDO" "$@"
  else
    "$@"
  fi
}

log() { printf '\n\033[1;36m[SoundMask Pro]\033[0m %s\n' "$*"; }

if [[ "$UNINSTALL" -eq 1 ]]; then
  log "Removing SoundMask Pro systemd services and $APP_ROOT..."
  for unit in \
    soundmask.service \
    soundmask-update-check.timer \
    soundmask-update-check.path \
    soundmask-update-check.service \
    soundmask-update-install.path \
    soundmask-update-install.service \
    soundmask-network-apply.path \
    soundmask-network-apply.service; do
    run_root systemctl disable --now "$unit" >/dev/null 2>&1 || true
    run_root rm -f "/etc/systemd/system/$unit"
  done
  run_root systemctl daemon-reload
  run_root rm -rf "$APP_ROOT" "$PI_MARKER"
  log "Uninstalled. User data preserved at $DATA_ROOT (remove manually if desired)."
  exit 0
fi

install_esp32_toolchain() {
  log "Installing arduino-cli & ESP32-C3 libraries for user '$APP_USER'..."
  if ! command -v arduino-cli >/dev/null 2>&1; then
    curl -fsSL https://raw.githubusercontent.com/arduino/arduino-cli/master/install.sh | BINDIR=/usr/local/bin run_root sh
  fi
  run_root install -d -o "$APP_USER" -g "$APP_GROUP" -m 0750 \
    "$DATA_ROOT/.arduino15" \
    "$DATA_ROOT/.arduino15/staging" \
    "$DATA_ROOT/Arduino"
  run_as_app_user() {
    run_root su -s /bin/sh "$APP_USER" -c \
      "HOME='$DATA_ROOT' ARDUINO_DIRECTORIES_DATA='$DATA_ROOT/.arduino15' ARDUINO_DIRECTORIES_DOWNLOADS='$DATA_ROOT/.arduino15/staging' ARDUINO_DIRECTORIES_USER='$DATA_ROOT/Arduino' PATH='/usr/local/bin:/usr/bin:/bin' $1"
  }
  run_as_app_user 'arduino-cli core update-index'
  run_as_app_user 'arduino-cli core install esp32:esp32'
  run_as_app_user 'arduino-cli lib install "Adafruit NeoPixel" "ArduinoJson@6.21.5"'
}

if [[ "$ESP32_ONLY" -eq 1 ]]; then
  if ! id -u "$APP_USER" >/dev/null 2>&1; then
    echo "User '$APP_USER' does not exist yet. Run the full installer first with --with-esp32." >&2
    exit 1
  fi
  install_esp32_toolchain
  log "ESP32-C3 flashing tools are ready! Refresh SoundMask -> Lights to flash."
  exit 0
fi

# Detect Raspberry Pi hardware & RAM to tune lightweight settings automatically
TOTAL_MEM_MB="$(awk '/MemTotal:/ {print int($2/1024)}' /proc/meminfo 2>/dev/null || echo 1024)"
MIX_SECONDS="90"
if [[ "$TOTAL_MEM_MB" -le 1200 ]]; then
  MIX_SECONDS="45"
elif [[ "$TOTAL_MEM_MB" -le 2200 ]]; then
  MIX_SECONDS="60"
fi
log "Detected ${TOTAL_MEM_MB} MB RAM — tuning mix render window to ${MIX_SECONDS}s (ultra-lightweight mode)."

log "Installing minimal system prerequisites (no desktop/PulseAudio bloat)..."
export DEBIAN_FRONTEND=noninteractive
run_root apt-get update -qq
run_root apt-get install -y --no-install-recommends \
  ca-certificates \
  curl \
  git \
  python3 \
  python3-venv \
  python3-pip \
  mpv \
  ffmpeg \
  alsa-utils \
  sqlite3 \
  avahi-daemon \
  rsync
run_root apt-get clean

# Create dedicated unprivileged service user
if ! id -u "$APP_USER" >/dev/null 2>&1; then
  run_root useradd \
    --system \
    --user-group \
    --create-home \
    --home-dir "$DATA_ROOT" \
    --shell /usr/sbin/nologin \
    "$APP_USER"
fi
getent group audio >/dev/null 2>&1 && run_root usermod -a -G audio "$APP_USER"
getent group dialout >/dev/null 2>&1 && run_root usermod -a -G dialout "$APP_USER"

# Fetch or sync repository into /opt/SoundMask
SCRIPT_SOURCE=""
if [[ -n "${BASH_SOURCE[0]:-}" && -f "${BASH_SOURCE[0]:-}" ]]; then
  SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
  if [[ -f "$SCRIPT_DIR/pyproject.toml" ]]; then
    SCRIPT_SOURCE="$SCRIPT_DIR"
  fi
fi

if [[ -n "$SCRIPT_SOURCE" && "$SCRIPT_SOURCE" != "$APP_ROOT" ]]; then
  log "Syncing local checkout ($SCRIPT_SOURCE) -> $APP_ROOT..."
  run_root install -d -m 0755 "$APP_ROOT"
  run_root rsync -a \
    --chown=root:root \
    --delete \
    --exclude ".venv/" \
    --exclude "__pycache__/" \
    --exclude ".pytest_cache/" \
    --exclude "data/" \
    "$SCRIPT_SOURCE/" "$APP_ROOT/"
elif [[ -z "$SCRIPT_SOURCE" ]]; then
  if [[ -d "$APP_ROOT/.git" ]]; then
    log "Updating existing checkout in $APP_ROOT..."
    run_root git config --system --add safe.directory "$APP_ROOT" 2>/dev/null || true
    run_root git -C "$APP_ROOT" fetch --depth=1 origin "$BRANCH"
    run_root git -C "$APP_ROOT" checkout -B "$BRANCH" FETCH_HEAD
  else
    log "Cloning $REPO_URL (shallow single-branch for minimal SD card usage)..."
    run_root rm -rf "$APP_ROOT"
    run_root git clone --depth=1 --branch "$BRANCH" "$REPO_URL" "$APP_ROOT"
  fi
fi

if [[ -d "$APP_ROOT/.git" ]]; then
  run_root chown -R "$APP_USER:$APP_GROUP" "$APP_ROOT/.git"
  if ! run_root git config --system --get-all safe.directory 2>/dev/null | grep -Fxq "$APP_ROOT"; then
    run_root git config --system --add safe.directory "$APP_ROOT"
  fi
fi

# Data directories (preserved on upgrades)
run_root install -d -m 0755 "$CONFIG_ROOT"
run_root install -d -o "$APP_USER" -g "$APP_GROUP" -m 0750 \
  "$DATA_ROOT" \
  "$DATA_ROOT/sounds" \
  "$DATA_ROOT/tokens" \
  "$DATA_ROOT/logs" \
  "$DATA_ROOT/mixes" \
  "$DATA_ROOT/generated"
run_root touch "$DATA_ROOT/logs/service.log" "$DATA_ROOT/logs/updates.log"
run_root chown "$APP_USER:$APP_GROUP" "$DATA_ROOT/logs/service.log" "$DATA_ROOT/logs/updates.log"
run_root touch "$PI_MARKER"

# Lightweight env config
ensure_env() {
  local key="$1"
  local val="$2"
  if ! run_root grep -q "^${key}=" "$ENV_FILE" 2>/dev/null; then
    printf '%s=%s\n' "$key" "$val" | run_root tee -a "$ENV_FILE" >/dev/null
  fi
}

if [[ ! -f "$ENV_FILE" ]]; then
  SECRET="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
  cat <<EOF | run_root tee "$ENV_FILE" >/dev/null
SOUNDMASK_ENV=production
SOUNDMASK_HOST=0.0.0.0
SOUNDMASK_PORT=${WEB_PORT}
SOUNDMASK_DATA_DIR=${DATA_ROOT}
SOUNDMASK_SESSION_SECRET=${SECRET}
SOUNDMASK_MIX_SECONDS=${MIX_SECONDS}
SOUNDMASK_REPO_URL=${REPO_URL%.git}
EOF
else
  ensure_env "SOUNDMASK_ENV" "production"
  ensure_env "SOUNDMASK_HOST" "0.0.0.0"
  ensure_env "SOUNDMASK_PORT" "$WEB_PORT"
  ensure_env "SOUNDMASK_DATA_DIR" "$DATA_ROOT"
  ensure_env "SOUNDMASK_MIX_SECONDS" "$MIX_SECONDS"
fi
run_root chmod 0640 "$ENV_FILE"
run_root chown root:"$APP_GROUP" "$ENV_FILE"

# Build lean virtualenv (--no-cache-dir keeps SD card spotless)
log "Installing Python package in lightweight virtualenv..."
if [[ ! -d "$APP_ROOT/.venv" ]]; then
  run_root python3 -m venv "$APP_ROOT/.venv"
fi
run_root "$APP_ROOT/.venv/bin/pip" install --no-cache-dir --upgrade pip setuptools wheel
run_root "$APP_ROOT/.venv/bin/pip" install --no-cache-dir --upgrade "$APP_ROOT"

# Optional ESP32-C3 flashing toolchain
if [[ "$WITH_ESP32" -eq 1 ]]; then
  install_esp32_toolchain
fi

# Configure mDNS hostname (http://soundmask.local)
if command -v hostnamectl >/dev/null 2>&1; then
  run_root hostnamectl set-hostname "$MDNS_HOST" || true
fi

# Install tuned Raspberry Pi systemd units + root-owned auto-update watchers
log "Installing tuned low-memory systemd services & auto-update watchers..."
run_root install -m 0644 "$APP_ROOT/systemd/soundmask-pi.service" "/etc/systemd/system/$SERVICE_NAME"
for unit in \
  soundmask-update-check.service \
  soundmask-update-check.timer \
  soundmask-update-check.path \
  soundmask-update-install.service \
  soundmask-update-install.path \
  soundmask-network-apply.service \
  soundmask-network-apply.path; do
  run_root install -m 0644 "$APP_ROOT/systemd/$unit" "/etc/systemd/system/$unit"
done

run_root systemctl daemon-reload
run_root systemctl enable --now avahi-daemon >/dev/null 2>&1 || true
run_root systemctl enable "$SERVICE_NAME"
run_root systemctl restart "$SERVICE_NAME"
run_root systemctl enable --now \
  soundmask-update-check.timer \
  soundmask-update-check.path \
  soundmask-update-install.path \
  soundmask-network-apply.path >/dev/null 2>&1 || true

IP_ADDR="$(hostname -I 2>/dev/null | awk '{print $1}' || echo "DEVICE-IP")"
PORT_SUFFIX=""
if [[ "$WEB_PORT" != "80" ]]; then PORT_SUFFIX=":${WEB_PORT}"; fi

printf '\n\033[1;32m✔ SoundMask Pro is installed and running!\033[0m\n'
printf '  Open:  \033[1mhttp://%s.local%s\033[0m\n' "$MDNS_HOST" "$PORT_SUFFIX"
printf '  Or:    \033[1mhttp://%s%s\033[0m\n' "$IP_ADDR" "$PORT_SUFFIX"
printf '  Logs:  sudo journalctl -u %s -f\n' "$SERVICE_NAME"
printf '  Kiosk: http://%s.local%s/kiosk\n\n' "$MDNS_HOST" "$PORT_SUFFIX"
