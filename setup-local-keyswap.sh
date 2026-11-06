#!/usr/bin/env bash
set -Eeuo pipefail

APP_NAME="keyswap"
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
APP_SCRIPT="${SCRIPT_DIR}/keyswap.py"
USER_CONFIG_DIR="${HOME}/.config/${APP_NAME}"
USER_CONFIG_FILE="${USER_CONFIG_DIR}/config.json"
USER_SYSTEMD_DIR="${HOME}/.config/systemd/user"
USER_SERVICE_FILE="${USER_SYSTEMD_DIR}/${APP_NAME}.service"
USER_DROPIN_DIR="${USER_SYSTEMD_DIR}/${APP_NAME}.service.d"
USER_BIN_DIR="${HOME}/.local/bin"
USER_CLI_LINK="${USER_BIN_DIR}/${APP_NAME}"
CLI_SCRIPT="${SCRIPT_DIR}/bin/${APP_NAME}"

DEVICES=()
FORCE_CONFIG=0
NO_SERVICE=0

usage() {
  cat <<'EOF'
Usage:
  ./setup-local-keyswap.sh
  ./setup-local-keyswap.sh /dev/input/event0 [/dev/input/event21 ...]
  ./setup-local-keyswap.sh --force-config
  ./setup-local-keyswap.sh --no-service

What it does:
  - checks for required runtime libraries
  - creates ~/.config/keyswap/config.json if absent, using "devices": "auto"
    unless device paths are given
  - creates ~/.config/systemd/user/keyswap.service running this checkout
  - links ~/.local/bin/keyswap to this checkout's CLI
  - optionally enables and starts the user service

Options:
  --force-config   overwrite ~/.config/keyswap/config.json
  --no-service     do not enable/start the user service
  -h, --help       show this help
EOF
}

die() {
  echo "error: $*" >&2
  exit 1
}

parse_args() {
  while (($#)); do
    case "$1" in
      --force-config)
        FORCE_CONFIG=1
        shift
        ;;
      --no-service)
        NO_SERVICE=1
        shift
        ;;
      -h|--help)
        usage
        exit 0
        ;;
      /dev/input/event*|/dev/input/by-*|/dev/input/keyswap-*)
        DEVICES+=("$1")
        shift
        ;;
      *)
        die "unknown argument: $1"
        ;;
    esac
  done
}

validate() {
  [[ -f "${APP_SCRIPT}" ]] || die "missing ${APP_SCRIPT}"
  [[ -x "${CLI_SCRIPT}" ]] || die "missing ${CLI_SCRIPT}"

  for dev in "${DEVICES[@]+"${DEVICES[@]}"}"; do
    [[ -e "${dev}" ]] || die "device does not exist: ${dev}"
  done

  python3 - <<'PY' >/dev/null 2>&1 || die "python3-evdev is not installed. Install it with: sudo apt install python3-evdev"
import evdev
PY

  python3 - <<'PY' >/dev/null 2>&1 || die "libxkbcommon runtime is missing. Install it with: sudo apt install libxkbcommon0"
import ctypes
ctypes.cdll.LoadLibrary("libxkbcommon.so.0")
PY
}

write_config() {
  mkdir -p "${USER_CONFIG_DIR}"

  if [[ -f "${USER_CONFIG_FILE}" && "${FORCE_CONFIG}" -ne 1 ]]; then
    echo "Keeping existing config: ${USER_CONFIG_FILE}"
    return
  fi

  {
    echo "{"
    if ((${#DEVICES[@]} == 0)); then
      echo '  "devices": "auto",'
    else
      echo '  "devices": ['
      for i in "${!DEVICES[@]}"; do
        comma=","
        [[ $i -eq $((${#DEVICES[@]} - 1)) ]] && comma=""
        printf '    "%s"%s\n' "${DEVICES[$i]}" "${comma}"
      done
      echo '  ],'
    fi
    cat <<'EOF'
  "substitutions": {
    "C-nk_minus": "=",
    "C-nk_delete": ".",
    "A-C-S-g": "great!!!"
  },
  "expansions": {
    ":123": "1234567890"
  },
  "xkb": {
    "layout": "br"
  }
}
EOF
  } > "${USER_CONFIG_FILE}"

  echo "Wrote config: ${USER_CONFIG_FILE}"
}

write_service() {
  mkdir -p "${USER_SYSTEMD_DIR}"

  cat > "${USER_SERVICE_FILE}" <<EOF
[Unit]
Description=Keyswap keyboard substitution daemon

[Service]
Type=simple
ExecStart=/usr/bin/python3 ${APP_SCRIPT} run
WorkingDirectory=${SCRIPT_DIR}
Restart=on-failure
RestartSec=1

[Install]
WantedBy=default.target
EOF

  echo "Wrote user service: ${USER_SERVICE_FILE}"

  if [[ -d "${USER_DROPIN_DIR}" ]]; then
    echo "warning: ${USER_DROPIN_DIR} exists and may override this service; review or remove it." >&2
  fi
}

link_cli() {
  mkdir -p "${USER_BIN_DIR}"

  if [[ -e "${USER_CLI_LINK}" && ! -L "${USER_CLI_LINK}" ]]; then
    echo "warning: ${USER_CLI_LINK} exists and is not a symlink; leaving it unchanged." >&2
    return
  fi

  ln -sfn "${CLI_SCRIPT}" "${USER_CLI_LINK}"
  echo "Linked CLI: ${USER_CLI_LINK} -> ${CLI_SCRIPT}"
}

manual_test_hint() {
  cat <<EOF

Manual test first:
  python3 ${APP_SCRIPT} --verbose run

If that works, the service should work too.
EOF
}

start_service() {
  systemctl --user daemon-reload
  systemctl --user reset-failed "${APP_NAME}.service" || true
  systemctl --user enable --now "${APP_NAME}.service"

  echo
  systemctl --user status "${APP_NAME}.service" --no-pager
}

show_summary() {
  cat <<EOF

Setup complete.

Config:
  ${USER_CONFIG_FILE}

Service:
  ${USER_SERVICE_FILE}

CLI:
  ${USER_CLI_LINK}

Useful commands:
  systemctl --user restart ${APP_NAME}.service
  systemctl --user status ${APP_NAME}.service
  journalctl --user -u ${APP_NAME}.service -f

Edit mappings:
  ${USER_CONFIG_FILE}

Note:
  "devices": "auto" is recommended. If you pin devices manually, prefer
  stable paths (/dev/input/by-path, /dev/input/by-id, or custom udev
  symlinks) over raw /dev/input/eventN numbers.
EOF
}

main() {
  parse_args "$@"
  validate
  write_config
  write_service
  link_cli
  manual_test_hint

  if [[ "${NO_SERVICE}" -eq 0 ]]; then
    start_service
  fi

  show_summary
}

main "$@"
