#!/bin/bash
# Once, with sudo, on the Pi: let Grand Pi's web page add, switch and forget Wi-Fi networks.
#
#   sudo bash ~/GrandPi/deploy/wifi-permissions.sh        (as the user the display runs as)
#
# The race display runs as an ordinary user with no desktop session, so NetworkManager asks
# polkit, which says no by default. This adds a rule that allows only that user, and only the
# NetworkManager actions the Wi-Fi page needs. Safe to run again. Undo:
#   sudo rm /etc/polkit-1/rules.d/50-grandpi-wifi.rules /etc/polkit-1/localauthority/50-local.d/50-grandpi-wifi.pkla
set -euo pipefail

if [ "$(id -u)" -ne 0 ]; then
  echo "Run this with sudo." >&2
  exit 1
fi

GP_USER="${1:-${SUDO_USER:-grandpi}}"
if ! id "$GP_USER" >/dev/null 2>&1; then
  echo "No user called $GP_USER. Pass the user the display runs as: sudo bash $0 <user>" >&2
  exit 1
fi

ACTIONS=(
  org.freedesktop.NetworkManager.settings.modify.system
  org.freedesktop.NetworkManager.network-control
  org.freedesktop.NetworkManager.wifi.scan
  org.freedesktop.NetworkManager.enable-disable-wifi
)

# polkit 0.106 and later (Raspberry Pi OS Bookworm and Trixie): JavaScript rules
mkdir -p /etc/polkit-1/rules.d
{
  echo "// Grand Pi: the Wi-Fi page manages Wi-Fi as $GP_USER (deploy/wifi-permissions.sh)"
  echo "polkit.addRule(function(action, subject) {"
  printf '  var ids = ['
  printf '"%s", ' "${ACTIONS[@]}" | sed 's/, $//'
  echo '];'
  echo "  if (subject.user == \"$GP_USER\" && ids.indexOf(action.id) >= 0) {"
  echo "    return polkit.Result.YES;"
  echo "  }"
  echo "});"
} > /etc/polkit-1/rules.d/50-grandpi-wifi.rules
chmod 644 /etc/polkit-1/rules.d/50-grandpi-wifi.rules

# older polkit (0.105, Bullseye) reads .pkla files instead
if [ -d /etc/polkit-1/localauthority ]; then
  mkdir -p /etc/polkit-1/localauthority/50-local.d
  cat > /etc/polkit-1/localauthority/50-local.d/50-grandpi-wifi.pkla <<EOF
[Grand Pi Wi-Fi page]
Identity=unix-user:$GP_USER
Action=$(IFS=';'; echo "${ACTIONS[*]}")
ResultAny=yes
ResultInactive=yes
ResultActive=yes
EOF
fi

systemctl restart polkit 2>/dev/null || systemctl restart polkitd 2>/dev/null || true
sleep 1

if sudo -u "$GP_USER" nmcli -t -f PERMISSION,VALUE general permissions \
     | grep -q '^org.freedesktop.NetworkManager.settings.modify.system:yes$'; then
  echo "Done: $GP_USER can now change Wi-Fi from the web page (http://$(hostname).local/settings)."
else
  echo "The rule is in place, but NetworkManager still says no for $GP_USER. Check: sudo -u $GP_USER nmcli general permissions" >&2
  exit 1
fi
