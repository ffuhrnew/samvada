#!/usr/bin/env bash
# What: set up the samvada core as a background service on macOS (launchd), on port 8000, for the current user.
# Why:  a core that starts when you log in and keeps running, without a terminal. Needs the samvada package
#       (the .pkg from the .dmg) installed first: the program /usr/local/bin/samvada.
# How:  run as your normal user, NOT with sudo; safe to run again (it keeps token and data):
#         /usr/local/share/samvada/install-service.sh [--listen ADDRESS] [--port N] [--ui-dir DIR]
#       --listen defaults to 127.0.0.1 (this computer only). Data lives in ~/Library/Application Support/samvada-service.
#       Remove again: ... --uninstall [--purge]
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

[ "$(uname)" = "Darwin" ] || { echo "This script is for macOS." >&2; exit 1; }
[ "$(id -u)" -ne 0 ] || { echo "Run as your normal user, not with sudo (it is a per-user service)." >&2; exit 1; }
LABEL="io.github.ffuhrnew.samvada"
BASE="$HOME/Library/Application Support/samvada-service"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
DOMAIN="gui/$(id -u)"

if [ "$ACTION" = "uninstall" ]; then
  launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
  rm -f "$PLIST"
  if [ "$PURGE" -eq 1 ]; then rm -rf "$BASE"; echo "Service and data removed."
  else echo "Service removed. Data and token stay in $BASE (add --purge to delete them)."; fi
  exit 0
fi

BIN="$(command -v samvada || true)"
[ -n "$BIN" ] || { echo "The program 'samvada' is not installed. Install the samvada package first." >&2; exit 1; }

mkdir -p "$BASE/data" "$BASE/reticulum" "$BASE/plugins" "$HOME/Library/LaunchAgents"
chmod 700 "$BASE"

# Token: created once, readable only by you. The service reads it from the file, it is not written into the plist.
ENVFILE="$BASE/samvada.env"
if [ ! -f "$ENVFILE" ]; then
  umask 077
  printf 'SAMVADA_TOKEN=%s\n' "$(head -c 24 /dev/urandom | od -An -tx1 | tr -d ' \n')" > "$ENVFILE"
fi
chmod 600 "$ENVFILE"

UI_ARG=""; [ -n "$UI_DIR" ] && UI_ARG=" --ui-dir '$UI_DIR'"
# launchd cannot read env files itself, so a small shell starts the core with the token loaded.
RUN="set -a; . '$ENVFILE'; set +a; exec '$BIN' --host $LISTEN --port $PORT --storage-dir '$BASE/data' --reticulum-config-dir '$BASE/reticulum' --plugin-dir '$BASE/plugins'$UI_ARG"
RUN_XML="$(printf '%s' "$RUN" | sed -e 's/&/\&amp;/g' -e 's/</\&lt;/g' -e 's/>/\&gt;/g')"

cat > "$PLIST" <<PLISTEOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>/bin/sh</string>
    <string>-c</string>
    <string>$RUN_XML</string>
  </array>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ExitTimeOut</key><integer>90</integer>
  <key>StandardOutPath</key><string>$BASE/samvada.log</string>
  <key>StandardErrorPath</key><string>$BASE/samvada.log</string>
</dict>
</plist>
PLISTEOF

launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
launchctl bootstrap "$DOMAIN" "$PLIST"

echo
echo "samvada core is running as a background service (starts at login)."
echo "  Address: http://$LISTEN:$PORT"
echo "  Token:   grep SAMVADA_TOKEN '$ENVFILE'"
echo "  Log:     tail -f '$BASE/samvada.log'"
