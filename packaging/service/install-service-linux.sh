#!/usr/bin/env bash
# What: set up the samvada core as a systemd service (user `samvada`, port 8000, own folder /opt/samvada).
# Why:  a server core that runs all the time, same layout as on the test containers. Needs the samvada package
#       (the .deb) installed first: the program /usr/bin/samvada.
# How:  run as root, safe to run again (it updates the unit and keeps token and data):
#         sudo /usr/share/samvada/install-service.sh [--listen ADDRESS] [--port N] [--ui-dir DIR]
#       --listen defaults to 127.0.0.1 (this computer only). Use 0.0.0.0 to reach the core from the network;
#       the token in /opt/samvada/samvada.env protects it.   Remove again: ... --uninstall [--purge]
set -euo pipefail

LISTEN="127.0.0.1"; PORT="8000"; UI_DIR=""; ACTION="install"; PURGE=0
while [ $# -gt 0 ]; do
  case "$1" in
    --listen) LISTEN="$2"; shift 2 ;;
    --port) PORT="$2"; shift 2 ;;
    --ui-dir) UI_DIR="$2"; shift 2 ;;
    --uninstall) ACTION="uninstall"; shift ;;
    --purge) PURGE=1; shift ;;
    -h|--help) sed -n 2,10p "$0"; exit 0 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
done

[ "$(id -u)" -eq 0 ] || { echo "Please run as root (sudo)." >&2; exit 1; }
command -v systemctl >/dev/null || { echo "systemd is required." >&2; exit 1; }
BASE=/opt/samvada
UNIT=/etc/systemd/system/samvada.service

if [ "$ACTION" = "uninstall" ]; then
  systemctl disable --now samvada 2>/dev/null || true
  rm -f "$UNIT"; systemctl daemon-reload
  if [ "$PURGE" -eq 1 ]; then rm -rf "$BASE"; userdel samvada 2>/dev/null || true; echo "Service, data and user removed."
  else echo "Service removed. Data and token stay in $BASE (add --purge to delete them)."; fi
  exit 0
fi

BIN="$(command -v samvada || true)"
[ -n "$BIN" ] || { echo "The program 'samvada' is not installed. Install the samvada package first." >&2; exit 1; }

# Service user: no login, home is the base folder.
id samvada >/dev/null 2>&1 || useradd --system --home-dir "$BASE" --shell /usr/sbin/nologin samvada

# Layout: code (the package) belongs to root; only data and the Reticulum folder belong to the service.
install -d -m 755 "$BASE" "$BASE/plugins" "$BASE/ui"
install -d -m 750 -o samvada -g samvada "$BASE/data" "$BASE/reticulum"

# Token: created once, never printed to a log; root only. systemd reads it, the core gets it as SAMVADA_TOKEN.
ENVFILE="$BASE/samvada.env"
if [ ! -f "$ENVFILE" ]; then
  # A subshell keeps the strict umask local: the service file written below must stay readable by everyone.
  ( umask 077
    printf 'SAMVADA_TOKEN=%s\n' "$(head -c 24 /dev/urandom | od -An -tx1 | tr -d ' \n')" > "$ENVFILE" )
fi
chmod 600 "$ENVFILE"; chown root:root "$ENVFILE"

# Optional web UI (a built samvada-web, e.g. unpacked into /opt/samvada/ui): served when the folder has an index.html.
[ -n "$UI_DIR" ] || { [ -f "$BASE/ui/index.html" ] && UI_DIR="$BASE/ui" || true; }
UI_ARG=""; [ -n "$UI_DIR" ] && UI_ARG=" --ui-dir $UI_DIR"

cat > "$UNIT" <<UNITEOF
[Unit]
Description=samvada core (Reticulum/LXMF client daemon)
After=network-online.target
Wants=network-online.target

[Service]
User=samvada
Group=samvada
EnvironmentFile=$ENVFILE
ExecStart=$BIN --host $LISTEN --port $PORT --storage-dir $BASE/data --reticulum-config-dir $BASE/reticulum --plugin-dir $BASE/plugins$UI_ARG
Restart=on-failure
RestartSec=5
# Right after the start the core computes its announce stamp (CPU busy); give it time to stop cleanly.
TimeoutStopSec=90
NoNewPrivileges=yes
PrivateTmp=yes
ProtectHome=yes
ProtectSystem=full

[Install]
WantedBy=multi-user.target
UNITEOF

chmod 644 "$UNIT"

# Serial devices (USB RNodes, /dev/ttyACM*, /dev/ttyUSB*) belong to the group dialout: let the service use them.
getent group dialout >/dev/null && usermod -aG dialout samvada || true

systemctl daemon-reload
systemctl enable samvada >/dev/null 2>&1
systemctl restart samvada

echo
echo "samvada core is running as a service."
echo "  Address: http://$([ "$LISTEN" = "0.0.0.0" ] && hostname -I 2>/dev/null | awk '{print $1}' || echo "$LISTEN"):$PORT"
echo "  Token:   sudo grep SAMVADA_TOKEN $ENVFILE"
echo "  Status:  systemctl status samvada      Log: journalctl -u samvada -f"
