# Grand Pi

**You run the team, they do the driving.**

Think you can do better than the professionals on a Sunday afternoon? Grand Pi is a motor racing strategy game that
runs on a Raspberry Pi. You're the Team Principal: take on a mix of automated teams and your friends, choose your
tyres, watch the weather and decide when to pit. Then live with it.

The race plays out on your TV in pixel art, 22 cars at a time, with a live timing tower, commentary, team radio, crash
replays and the sound from the grandstand. Everyone runs their team from a phone or laptop. With no one at the pit
wall, the automated teams race each other and you can just watch.

![Hanami Hills: lights out, a fight for the lead through T9, and a stop for softs](docs/images/hanami-hills.gif)

![A race at Moneyco on the TV, with the timing tower and team radio](docs/images/race.png)

**Your pit wall.** Here it's raining and the Safety Car is out. One car is on the wrong tyres. Do you stop now?

![The pit wall page: tyres, planned stops and Pit now for both cars](docs/images/pit-wall.png)

| | |
|---|---|
| ![Rain and the Safety Car at Drizzleton](docs/images/race-rain.png) Rain and the Safety Car at Drizzleton | ![Hanami Hills, a figure of eight with a bridge](docs/images/race-hanami.png) Hanami Hills, a figure of eight with a bridge |
| ![Neon Strip at night](docs/images/race-neon.png) Neon Strip at night | ![Moon buggies at Moonaco](docs/images/race-moon.png) Moonaco, in low gravity |

- 10 circuits, 11 teams and 22 drivers, all invented
- Races are simulated live, not scripted: pace, tyres, weather, slipstream, mistakes and nerves decide them
- Starts at boot and needs no keyboard, desktop or internet connection once installed

## What you need

| Raspberry Pi | Status |
|---|---|
| **Zero 2 W** | **Tested.** This is what it was built for |
| 3A+, 3B, 3B+, 4B, 400, 5, 500 | Should work, as they are at least as fast and run the same 64-bit system. **Not tested yet**: reports welcome |
| Original Zero, Zero W, Pi 1, Pi 2 | **Won't do.** The original Zero has one slow core, where the race and its sound keep several busy, and it can't run the 64-bit system |

If your board just says "Zero", check which it is: only the **Zero 2 W** will do.

You also need:

- a microSD card (8 GB or more) and a good power supply
- an HDMI screen, 1080p for preference. It has only been tested at 1080p. The Zero 2 W needs a mini HDMI adapter; the Pi 4, 400, 5 and 500 use micro HDMI
- Wi-Fi or Ethernet for the installation

Sound comes out of the HDMI screen, so there is nothing to wire up.

Grand Pi runs on the Python 3 that comes with Raspberry Pi OS. Everything to install is below:

| What | Where it comes from |
|---|---|
| Raspberry Pi OS Lite (64-bit), which includes Python 3 | Raspberry Pi Imager, step 1 |
| `git`, `python3-venv`, `alsa-utils` and four graphics libraries | `apt`, step 2 |
| `pygame-ce` (draws the race), `numpy` (makes the sound), `segno` (QR codes) | `pip`, step 3 |

## Install

### 1. Write the SD card

Install [Raspberry Pi Imager](https://www.raspberrypi.com/software/) on your computer, put the card in, and go
through its pages:

1. **Device:** Raspberry Pi Zero 2 W (or your model).
2. **OS:** **Raspberry Pi OS (other)**, then **Raspberry Pi OS Lite (64-bit)**. Lite matters: Grand Pi draws
   straight to the screen and would compete with a desktop for it. 64-bit matters too, because the graphics and
   sound libraries come ready-built for it.
3. **Storage:** your card. Everything on it will be erased.
4. **Customisation:** set a hostname, your city, a username and password, and your Wi-Fi. The hostname becomes
   the Pi's address on your network: call it `grandpi` and it answers at `grandpi.local`. Under remote access, turn on **SSH** with password login.
5. **Write**, and wait for it to finish checking the card.

Put the card in the Pi, connect the screen, then the power. The first start takes a few minutes. Then log in from
your computer, with the username you chose:

```sh
ssh <username>@grandpi.local
```

**`grandpi.local` in this guide means your Pi's hostname followed by `.local`.** If you chose a different hostname,
use that instead everywhere: a Pi called `racer` is at `racer.local`. If you've forgotten it, run `hostname` on the Pi.

Run everything below on the Pi, as that user.

### 2. Install the system packages

```sh
sudo apt update
sudo apt install -y git python3-venv alsa-utils libgbm1 libegl1 libgles2 libgl1-mesa-dri
```

The `lib...` packages are the graphics drivers' libraries, which the Lite system leaves out. Without them the
screen stays blank.

### 3. Get Grand Pi

```sh
git clone https://github.com/AppStreetHQ/Grand-Pi.git ~/GrandPi
cd ~/GrandPi
python3 -m venv .venv
.venv/bin/pip install pygame-ce numpy segno
```

### 4. Try it

```sh
SDL_VIDEODRIVER=kmsdrm .venv/bin/python -m grandpi display --fullscreen --loop
```

A race at the Neon Strip should appear on the screen. The first start at each circuit is the slowest, because the
Pi works out the racing line and speeds once and keeps them. Press Ctrl+C to stop.

### 5. Give the web page a plain address

This one-off step lets ordinary programs use port 80, so the web page is at `http://grandpi.local/`:

```sh
echo net.ipv4.ip_unprivileged_port_start=80 | sudo tee /etc/sysctl.d/99-grandpi.conf && sudo sysctl --system
```

Without it, the web page is at `http://grandpi.local:8080/` only.

### 6. Start it at boot

This fills in your username and folder in the service file, then starts it:

```sh
sed "s#/home/pi/GrandPi#$HOME/GrandPi#g; s#^User=pi#User=$USER#" deploy/grandpi.service \
  | sudo tee /etc/systemd/system/grandpi.service
sudo systemctl daemon-reload
sudo systemctl enable --now grandpi
```

It now shows one-off races at the Neon Strip, one after another, whenever the Pi is on. To start in the
championship instead, swap `--loop` for `--season`:

```sh
sudo sed -i 's/--loop/--season/' /etc/systemd/system/grandpi.service
sudo systemctl daemon-reload && sudo systemctl restart grandpi
```

To repeat a different circuit, add `--track` and its name after `--loop`: `neon-strip`, `grauwald-ring`, `harbour`,
`boulevard`, `airfield`, `hills`, `moon`, `park`, `oval` or `sleigh`.

## Using it

Everything is run from the web page. On a phone or laptop on the same network, open `http://grandpi.local/`,
with your own hostname if it isn't `grandpi` (`:8080` on the end works too).

| Page | What it's for |
|---|---|
| **Live timing** | The timing tower, lap chart and race control. **Start race**, pause, rewind 15 seconds, change the speed, restart, or skip to the result |
| **Race view** | The race itself in the browser, with a sound button |
| **Championship** | Standings, calendar, each round's results, and the button for the next round |
| **Start a race** | A one-off race at any circuit. It never counts for the championship. Paste a race code to watch the same race again |
| **Teams & drivers** | Put your name on a team, rename teams and drivers, choose next season's circuits, and restart the championship |
| **Pit wall** | Run one team: tyres, pit stops and, before round 1, its season boosts |
| **Settings** | Autorun, pit wall links and Wi-Fi |

**Your first race.** Open **Start a race**, pick a circuit and press **Start race**. The cars form up on the TV and
wait, so that everyone can choose tyres on the pit wall. Press **Start race** on **Live timing** when you're ready.
Championship rounds wait in the same way. To have races start by themselves, tick **Autorun** in Settings.

**A championship with friends.** This is the best way to play: each friend runs a team, and the automated teams fill
the rest of the grid. [Run a championship with friends](docs/CHAMPIONSHIP.md) takes you from picking teams to the
final standings.

**Tyres.** Softs are quickest but fade first, hards last longest, and mediums sit between. Some circuits can have
rain, when slicks have next to no grip: use inters on a damp track and wets in the rain.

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
sudo bash ~/GrandPi/deploy/wifi-permissions.sh
```

**A hotspot for race nights away from home.** With this, the Pi makes its own Wi-Fi network when it can't find
one it knows, and the TV shows how to join, with QR codes. Choose your own password (8 characters or more):

```sh
sudo nmcli connection add type wifi ifname wlan0 con-name GrandPi-Hotspot ssid GrandPi \
  802-11-wireless.mode ap ipv4.method shared connection.autoconnect yes connection.autoconnect-priority -100 \
  wifi-sec.key-mgmt wpa-psk wifi-sec.psk 'your-password'
mkdir -p ~/.local/share/grandpi
echo '{"password": "your-password"}' > ~/.local/share/grandpi/hotspot.json
```

The second file is what the TV shows, so the two passwords must match. Phones on the hotspot use
`http://10.42.0.1/`.

**Friends and family over the internet.** This puts the view-only pages on https at a name of your own
(say `race.example.com`, pointing at your home's address, e.g. with a dynamic DNS service). Caddy, a small
web server, handles https and renews the certificate by itself. Grand Pi serves outside visitors on a
separate port (8090) that only Caddy on the Pi can reach, and treats everyone arriving there as outside.

```sh
sudo apt install -y caddy
sed "s/race.example.com/your.name.here/" ~/GrandPi/deploy/Caddyfile | sudo tee /etc/caddy/Caddyfile
sudo systemctl restart caddy
```

Then on your router, forward **TCP port 443 only** to the Pi's address. Don't forward 80 or 8080. From a phone
on mobile data (Wi-Fi off), open `https://your.name.here/`: live timing should load, and the menu should
show only Live timing, Race view and Championship. The first visit can take a minute while the certificate
is fetched; `journalctl -u caddy` shows how that went. Send each friend their team's link from
Settings > Pit wall links, with the "Address friends use" box set to `https://your.name.here`.

## Updating

```sh
cd ~/GrandPi && git pull && .venv/bin/pip install -U pygame-ce numpy segno
sudo systemctl restart grandpi
```

Championship standings and team names are kept in `~/.local/share/grandpi`, so updates don't touch them.
A restart does abandon the race on screen.

## If something goes wrong

Start with the log: `journalctl -u grandpi -n 50`

| Problem | Try |
|---|---|
| The cars sit on the grid | They are waiting for **Start race** on the Live timing page. Tick **Autorun** in Settings to skip the wait |
| The web page only works with `:8080` | Do step 5, then restart the service |
| `pip` starts compiling, or can't find a version | You are probably on the 32-bit system: `uname -m` should say `aarch64`. If not, write the card again with the 64-bit one |
| Black screen | Check the packages from step 2 are installed, and that you are on the Lite system. The service must have `SDL_VIDEODRIVER=kmsdrm`. On a Pi with two HDMI sockets, use the one marked HDMI0 |
| It works by hand but not at boot, or the other way round | Only one copy can use the screen: `sudo systemctl stop grandpi` before running it by hand |
| No sound | The log says `sound: off` and why, if a package is missing. Otherwise the Pi may be playing through another output, such as the headphone socket on a Pi 3 or 4. Run `aplay -L`, find the `sysdefault:CARD=vc4hdmi...` line, and add `--sound-device` with that name to `ExecStart` |
| Jerky on a 4K screen | Not tested at 4K. Force 1080p by adding `video=HDMI-A-1:1920x1080@60` to the end of the single line in `/boot/firmware/cmdline.txt`, then reboot |
| `grandpi.local` isn't found | Check it's the hostname you gave the Pi: run `hostname` on it. If that's right, use the Pi's IP address (`hostname -I` on the Pi) |

After editing the service file, run `sudo systemctl daemon-reload && sudo systemctl restart grandpi`.

## More

- [Run a championship with friends](docs/CHAMPIONSHIP.md)
- [Running it on a Mac or Linux computer, command-line options, tuning and how the simulation works](docs/DEVELOPMENT.md)

## A note from the developer

Yes, this was 100% vibe coded! But a lot of human thought went into the concept, the realisation of the concept, and
the tuning of the gameplay.

Feedback, further ideas and contributions are welcome! [Open an issue](https://github.com/AppStreetHQ/Grand-Pi/issues)
or send a pull request. I'll want to keep it compatible with the Pi Zero 2 (maybe a 3 soon? 😉).

Nigel Street

## Licence

Copyright (C) 2026 Nigel Street. Grand Pi is free software under the [GNU General Public License, version 3](LICENSE):
you can use, change and share it, and if you distribute your own version, its source must be available under the
same licence. It comes with no warranty.

The fonts in `assets/fonts` (Inter, JetBrains Mono and Silkscreen) are under the SIL Open Font License, included beside them.

Grand Pi is an independent project with invented teams, drivers and circuits. It is not associated with
any real racing series, team or circuit, or with Raspberry Pi Ltd. Raspberry Pi is a trademark of Raspberry Pi Ltd.
