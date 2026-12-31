#!/bin/bash
# One-off, for a Pi that was running this under its old name, FormulaZero: move it to Grand Pi.
# Saved seasons, names, settings and pit wall links come along; the old data folder stays as a backup.
# Run as the user the display runs as, not with sudo (it asks for sudo itself), once the code is updated:
#
#   bash ~/FormulaZero/deploy/move-to-grandpi.sh                         the app, its folder, service and data
#   bash ~/GrandPi/deploy/move-to-grandpi.sh --hostname grandpi          also the Pi's address: http://grandpi.local/
#   bash ~/GrandPi/deploy/move-to-grandpi.sh --hotspot <new password>    also the hotspot: Wi-Fi name GrandPi
#
# Safe to run again. Delete this file once no Pi needs it.
set -euo pipefail

[ "$(id -u)" -ne 0 ] || { echo "Run this as the user the display runs as, not with sudo." >&2; exit 1; }
NEW_HOST="" NEW_PSK=""
while [ $# -gt 0 ]; do
  case "$1" in
    --hostname) NEW_HOST="${2:?--hostname needs a name}"; shift 2 ;;
    --hotspot) NEW_PSK="${2:?--hotspot needs a password}"; shift 2 ;;
    *) echo "Unknown option: $1" >&2; exit 1 ;;
  esac
done
if [ -n "$NEW_PSK" ] && { [ ${#NEW_PSK} -lt 8 ] || [ ${#NEW_PSK} -gt 63 ]; }; then
  echo "A Wi-Fi password is 8 to 63 characters." >&2; exit 1
fi

HERE="$(cd "$(dirname "$0")/.." && pwd -P)"
FOLDER="$HOME/GrandPi"
SHARE="${XDG_DATA_HOME:-$HOME/.local/share}"; CACHES="${XDG_CACHE_HOME:-$HOME/.cache}"
UNITS="${UNITS:-/etc/systemd/system}"
[ -f "$HERE/grandpi/__main__.py" ] || { echo "$HERE doesn't have the Grand Pi code yet: update it first." >&2; exit 1; }
if [ "$HERE" != "$FOLDER" ] && [ -e "$FOLDER" ]; then
  echo "$FOLDER already exists, and this is running from $HERE. Nothing changed." >&2; exit 1
fi
sudo true                                                # ask for the password before anything stops

# --- the service stops first, so nothing is being saved while the data is copied
OLD_UNIT="$UNITS/formulazero.service"
if [ -f "$OLD_UNIT" ]; then sudo systemctl stop formulazero; fi

# --- saved seasons, names, settings, pit wall links: copied, checked, the originals kept
if [ -d "$SHARE/formulazero" ] && [ ! -e "$SHARE/grandpi" ]; then
  rm -rf "$SHARE/grandpi.part"
  cp -a "$SHARE/formulazero" "$SHARE/grandpi.part"
  diff -r "$SHARE/formulazero" "$SHARE/grandpi.part"
  # the TV shows the hotspot's name and password from here: keep the ones the Pi really uses
  python3 - "$SHARE/grandpi.part/hotspot.json" <<'PY'
import json, sys
d = dict(ssid="FormulaZero", password="formulazero", connection="FormulaZero-Hotspot")
try:
    d.update(json.load(open(sys.argv[1])))
except FileNotFoundError:
    pass
json.dump(d, open(sys.argv[1], "w"))
PY
  mv "$SHARE/grandpi.part" "$SHARE/grandpi"
  echo "Data: copied to $SHARE/grandpi (the old folder stays as a backup)"
fi
if [ -d "$CACHES/formulazero" ] && [ ! -e "$CACHES/grandpi" ]; then mv "$CACHES/formulazero" "$CACHES/grandpi"; fi

# --- the folder, with a link at the old path so old commands still work
if [ "$HERE" != "$FOLDER" ]; then
  cd "$HOME"
  mv "$HERE" "$FOLDER"
  ln -s "$FOLDER" "$HERE"
  { grep -rlIF "$HERE/.venv" "$FOLDER/.venv/bin" "$FOLDER/.venv/pyvenv.cfg" 2>/dev/null || true; } \
    | xargs -r sed -i "s#$HERE/.venv#$FOLDER/.venv#g"
  echo "Folder: $FOLDER (a link stays at $HERE)"
fi
if [ -d "$FOLDER/formulazero" ]; then                    # what an update leaves of the old package
  find "$FOLDER/formulazero" -name __pycache__ -prune -exec rm -rf {} +
  find "$FOLDER/formulazero" -type d -empty -delete
fi

# --- the service, keeping its own options (--season, --track, --sound-device...)
if [ -f "$OLD_UNIT" ]; then
  RENAME="s#$HERE\b#$FOLDER#g; s#/FormulaZero\b#/GrandPi#g; s#-m formulazero\b#-m grandpi#g; s#\bFZ_#GP_#g; s#FormulaZero#Grand Pi#g"
  sed -E "$RENAME" "$OLD_UNIT" | sudo tee "$UNITS/grandpi.service" >/dev/null
  if [ -d "$OLD_UNIT.d" ]; then
    sudo mkdir -p "$UNITS/grandpi.service.d"
    for f in "$OLD_UNIT.d"/*; do sed -E "$RENAME" "$f" | sudo tee "$UNITS/grandpi.service.d/$(basename "$f")" >/dev/null; done
    sudo mv "$OLD_UNIT.d" "$OLD_UNIT.d.old"
  fi
  sudo systemctl disable formulazero
  sudo mv "$OLD_UNIT" "$OLD_UNIT.old"
  sudo systemctl daemon-reload
  sudo systemctl enable grandpi
  echo "Service: grandpi"
fi

# --- only if asked for: the hotspot, then the Pi's address
if [ -n "$NEW_PSK" ]; then
  if nmcli -t -f NAME connection show | grep -qx FormulaZero-Hotspot; then CON=FormulaZero-Hotspot; else CON=GrandPi-Hotspot; fi
  sudo nmcli connection modify "$CON" connection.id GrandPi-Hotspot 802-11-wireless.ssid GrandPi wifi-sec.psk "$NEW_PSK"
  mkdir -p "$SHARE/grandpi"
  python3 -c 'import json, sys; json.dump(dict(password=sys.argv[2]), open(sys.argv[1], "w"))' "$SHARE/grandpi/hotspot.json" "$NEW_PSK"
  echo "Hotspot: GrandPi"
fi
if [ -n "$NEW_HOST" ] && [ "$(hostname)" != "$NEW_HOST" ]; then
  if command -v raspi-config >/dev/null; then sudo raspi-config nonint do_hostname "$NEW_HOST"; else sudo hostnamectl set-hostname "$NEW_HOST"; fi
  echo "Address: http://$NEW_HOST.local/ after a restart (sudo reboot)"
fi

if [ -f "$UNITS/grandpi.service" ]; then
  sudo systemctl restart grandpi
  sleep 8
  systemctl is-active --quiet grandpi && echo "Grand Pi is running." \
    || { echo "Grand Pi didn't start. See: journalctl -u grandpi -n 50" >&2; exit 1; }
fi
