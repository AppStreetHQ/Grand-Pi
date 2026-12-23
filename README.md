# FormulaZero

A fictional single-seater motor racing season that plays itself out on your TV, from a Raspberry Pi.
You don't drive: you watch 22 cars race in pixel art over HDMI, with a live timing tower, commentary,
team radio, crash replays and the sound from the grandstand. Phones and laptops on the same Wi-Fi can
follow the timing, rename the teams, run a championship and call the pit stops from a web page.

![A race at Moneyco](docs/images/race.png)

- 8 circuits, 11 teams and 22 drivers, all invented
- Races are simulated live, not scripted: pace, tyres, slipstream, mistakes and nerves decide them
- Starts at boot and needs no keyboard, desktop or internet connection once installed

## What you need

| Raspberry Pi | Status |
|---|---|
| **Zero 2 W** | **Tested.** This is what it was built for |
| 3A+, 3B, 3B+, 4B, 400, 5, 500 | Should work, as they are at least as fast and run the same 64-bit system. **Not tested yet**: reports welcome |
| Original Zero, Zero W, Pi 1, Pi 2 | Not supported |

You also need:

- a microSD card (8 GB or more) and a good power supply
- an HDMI screen, 1080p for preference. It has only been tested at 1080p. The Zero 2 W needs a mini HDMI adapter; the Pi 4, 400, 5 and 500 use micro HDMI
- Wi-Fi or Ethernet for the installation

Sound comes out of the HDMI screen, so there is nothing to wire up.

## Install

### 1. Write the SD card

In [Raspberry Pi Imager](https://www.raspberrypi.com/software/), choose your Pi, then
**Raspberry Pi OS (other) > Raspberry Pi OS Lite (64-bit)**. Lite matters: FormulaZero draws straight to
the screen and would compete with a desktop for it. 64-bit matters too, because the graphics and sound
libraries are ready-built for it.

In Imager's settings, set a hostname (this guide uses `formulazero`), a username and password, your Wi-Fi,
and turn on SSH. Start the Pi with the screen connected, then log in from your computer:

```sh
ssh <username>@formulazero.local
```

Run everything below on the Pi, as that user.

### 2. Install the system packages

```sh
sudo apt update
sudo apt install -y git python3-venv alsa-utils libgbm1 libegl1 libgles2 libgl1-mesa-dri
```

The `lib...` packages are the graphics drivers' libraries, which the Lite system leaves out. Without them the
screen stays blank.

### 3. Get FormulaZero

```sh
git clone https://github.com/AppStreetHQ/FormulaZero.git ~/FormulaZero
cd ~/FormulaZero
python3 -m venv .venv
.venv/bin/pip install pygame-ce numpy segno
```

`pygame-ce` draws the race, `numpy` makes the sound and `segno` makes the QR codes for the optional hotspot.

### 4. Try it

```sh
SDL_VIDEODRIVER=kmsdrm .venv/bin/python -m formulazero display --fullscreen --loop
```

The race should appear on the screen. The first start at each circuit is the slowest, because the Pi works
out the racing line and speeds once and keeps them. Press Ctrl+C to stop.

### 5. Start it at boot

This fills in your username and folder in the service file, then starts it:

```sh
sed "s#/home/pi/FormulaZero#$HOME/FormulaZero#g; s#^User=pi#User=$USER#" deploy/formulazero.service \
  | sudo tee /etc/systemd/system/formulazero.service
sudo systemctl daemon-reload
sudo systemctl enable --now formulazero
```

So the web page has a plain address (`http://formulazero.local/`, port 80), allow ordinary programs to use
port 80. This is a one-off step, and it works for the service and for running it by hand:

```sh
echo net.ipv4.ip_unprivileged_port_start=80 | sudo tee /etc/sysctl.d/99-formulazero.conf && sudo sysctl --system
```

Without it, the web page is on port 8080 only.

This shows one-off races, one after another, at the Neon Strip circuit. To run the championship instead,
round after round, swap `--loop` for `--season`:

```sh
sudo sed -i 's/--loop/--season/' /etc/systemd/system/formulazero.service
sudo systemctl daemon-reload && sudo systemctl restart formulazero
```

For one-off races at another circuit, add `--track` and one of `neon-strip`, `grauwald-ring`, `harbour`,
`boulevard`, `airfield`, `hills`, `park` or `moon` after `--loop`, or start one from the web page.

## The web page

Open `http://formulazero.local/` (use your own hostname; `http://formulazero.local:8080/` works too) on a phone or laptop on the same network:
live timing, a view of the race, championship standings, a one-off race at any circuit, names for teams and
drivers, and a pit wall for each team.

**There is no login at home.** Anyone on your home network can use every page, so never open ports 80 or
8080 to the internet. Visitors from outside (see "Friends and family over the internet" below) can only
watch: live timing, the race view with sound, standings, lap charts and results. The one thing they can do
is run their own team on the pit wall, with that team's private link from Settings > Pit wall links.
Add `--no-web` to the service's `ExecStart` line to turn the pages off.

## Optional extras

**Steadier Wi-Fi.** Wi-Fi power saving can make a Zero 2 W drop off the network for a moment. To turn it off:

```sh
printf "[connection]\nwifi.powersave = 2\n" | sudo tee /etc/NetworkManager/conf.d/99-wifi-powersave-off.conf
sudo systemctl restart NetworkManager
```

**Change Wi-Fi from the web page.** This lets the Settings page add, switch and forget networks. It also lets
anyone who can open that page do so:

```sh
sudo bash ~/FormulaZero/deploy/wifi-permissions.sh
```

**A hotspot for race nights away from home.** With this, the Pi makes its own Wi-Fi network when it can't find
one it knows, and the TV shows how to join, with QR codes. Choose your own password (8 characters or more):

```sh
sudo nmcli connection add type wifi ifname wlan0 con-name FormulaZero-Hotspot ssid FormulaZero \
  802-11-wireless.mode ap ipv4.method shared connection.autoconnect yes connection.autoconnect-priority -100 \
  wifi-sec.key-mgmt wpa-psk wifi-sec.psk 'your-password'
mkdir -p ~/.local/share/formulazero
echo '{"password": "your-password"}' > ~/.local/share/formulazero/hotspot.json
```

The second file is what the TV shows, so the two passwords must match. Phones on the hotspot use
`http://10.42.0.1/`.

**Friends and family over the internet.** This puts the view-only pages on https at a name of your own
(say `race.example.com`, pointing at your home's address, e.g. with a dynamic DNS service). Caddy, a small
web server, handles https and renews the certificate by itself. FormulaZero serves outside visitors on a
separate port (8090) that only Caddy on the Pi can reach, and treats everyone arriving there as outside.

```sh
sudo apt install -y caddy
sed "s/race.example.com/your.name.here/" ~/FormulaZero/deploy/Caddyfile | sudo tee /etc/caddy/Caddyfile
sudo systemctl restart caddy
```

Then on your router, forward **TCP port 443 only** to the Pi's address. Don't forward 80 or 8080. From a phone
on mobile data (Wi-Fi off), open `https://your.name.here/`: live timing should load, and the menu should
show only Live timing, Race view and Championship. The first visit can take a minute while the certificate
is fetched; `journalctl -u caddy` shows how that went. Send each friend their team's link from
Settings > Pit wall links, with the "Address friends use" box set to `https://your.name.here`.

## Updating

```sh
cd ~/FormulaZero && git pull && sudo systemctl restart formulazero
```

Championship standings and team names are kept in `~/.local/share/formulazero`, so updates don't touch them.
A restart does abandon the race on screen.

## If something goes wrong

Start with the log: `journalctl -u formulazero -n 50`

| Problem | Try |
|---|---|
| Black screen | Check the packages from step 2 are installed, and that you are on the Lite system. The service must have `SDL_VIDEODRIVER=kmsdrm`. On a Pi with two HDMI sockets, use the one marked HDMI0 |
| It works from step 4 but not at boot, or the other way round | Only one copy can use the screen: `sudo systemctl stop formulazero` before running it by hand |
| No sound | The log says `sound: off` and why, if a package is missing. Otherwise the Pi may be playing through another output, such as the headphone socket on a Pi 3 or 4. Run `aplay -L`, find the `sysdefault:CARD=vc4hdmi...` line, and add `--sound-device` with that name to `ExecStart` |
| Jerky on a 4K screen | Not tested at 4K. Force 1080p by adding `video=HDMI-A-1:1920x1080@60` to the end of the single line in `/boot/firmware/cmdline.txt`, then reboot |
| `formulazero.local` isn't found | Use the Pi's IP address (`hostname -I` on the Pi) |

After editing the service file, run `sudo systemctl daemon-reload && sudo systemctl restart formulazero`.

## More

- [Running it on a Mac or Linux computer, command-line options, tuning and how the simulation works](docs/DEVELOPMENT.md)

## Licence

Copyright (C) 2026 Nigel Street. FormulaZero is free software under the [GNU General Public License, version 3](LICENSE):
you can use, change and share it, and if you distribute your own version, its source must be available under the
same licence. It comes with no warranty.

The fonts in `assets/fonts` (Inter, JetBrains Mono and Silkscreen) are under the SIL Open Font License, included beside them.

FormulaZero is an independent project with invented teams, drivers and circuits. It is not associated with
any real racing series, team or circuit.
