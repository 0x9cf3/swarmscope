<div align="center">

<img src="web/icon.png" width="96" alt="Seed the World icon">

# Seed the World

A live globe and security dashboard for qBittorrent.

See who you share with on a 3D globe, visit their city in Street View, collect a stamp from every country,
and stop your torrents the moment your VPN drops.

**Windows** · **one 16 MB exe, nothing to install** · **runs 100% on your PC** · **MIT licensed**

[Prerequisites](#prerequisites) · [Download](#download) · [Features](#features) · [Setup](#setup) · [Privacy](#privacy-and-security) · [FAQ](#faq)

</div>

![Seed the World globe view](docs/world.png)

## Why Seed the World

qBittorrent is an excellent downloader, but it shows your peers as a plain table and leaves security up to you. Seed the World sits beside it and adds what it's missing:

- **It protects you.** A kill switch stops every torrent within seconds if your VPN drops. A leak test proves your real IP isn't exposed. Peer Guard spots fake clients, peers lying about their progress, and the datacenter "watchers" that copyright-monitoring firms use, and bans them automatically if you want.
- **It shows you what's actually happening.** Every peer on a live globe: who they are, where they are, what network they're on, how fast the connection is against the speed of light, and how much you're trading.
- **It runs your torrents for you.** Health grades, a stall doctor, smart seeding, speed schedules, game mode, a disk-space guard and auto-sorting.
- **It connects you with the world.** Watch how much of the globe you're sharing with right now, collect a passport stamp for every country, and go and see where people are in Street View.
- **It's fun to leave open.** 68 achievements with 342 tiers, weekly challenges and ranks, unlocked by the real swarm you connect to. Diamond takes months or years.

Everything happens on your own PC. There's no account, no cloud, no telemetry, and nothing to install.

## Prerequisites

| You need | Notes |
|---|---|
| **Windows 10 or 11** (64-bit) | The kill switch, tray icon, encrypted password storage and Start with Windows use Windows features. |
| **qBittorrent, latest version** | Don't have it? Seed the World can install it for you, or get it from [qbittorrent.org](https://www.qbittorrent.org/download). Keep it up to date: Seed the World talks to qBittorrent's Web UI, and it's tested on qBittorrent 5.2 and 5.3. |
| **qBittorrent's Web UI turned on** | Seed the World turns it on for you. See [Setup](#setup). |
| **Microsoft Edge, Chrome or Brave** | For the dashboard's own window. Edge comes with Windows, so you already have it. |

**You don't need Python.** `SeedTheWorld.exe` has everything built in. Python 3.12 or newer is only needed if you want to [run or build it from source](#build-from-source).

**Optional:**
- **A VPN** for the kill switch and leak test. Seed the World works with any VPN app (NordVPN, Mullvad, ProtonVPN and others) and doesn't need a login or an API key from it.
- **An internet connection** for peer locations (looked up through ip-api.com). Run with `--no-geo` to turn that off.

## Download

1. Download **`SeedTheWorld.exe`** from the [latest release](../../releases/latest).
2. Double-click it.

That's it: no installer and no Python needed. See [Setup](#setup) for the one setting qBittorrent needs.

> **"Windows protected your PC"?** The exe isn't code-signed (signing costs hundreds of dollars a year), so Windows warns about it. Click **More info → Run anyway**. Some antivirus programs also wrongly flag apps packaged with PyInstaller. The full source is here, and you can [build the exe yourself](#build-from-source).

## Features

### 🌍 World: your swarm, live

- **Four views:** a 3D globe, a flat map, a radar and a swarm graph, with traffic arcs showing who's sending and who's receiving.
- **Live terminal:** connects, disconnects, pings, reverse DNS names, bans and unlocks as they happen. Click an achievement to see its details, or a new country to fly there on the globe.
- **Peer details:** click any peer for everything Seed the World knows:
  - **Identity:** client and version decoded from its peer ID, and a best guess at its operating system from its network fingerprint
  - **Location:** city, country, time zone, distance and bearing from you
  - **Network:** ISP, ASN, and whether it's a home, mobile, VPN or datacenter connection
  - **Physics:** ping, hop count, and how close the connection gets to the speed-of-light limit
  - **Transfer:** speeds, totals, their progress and how many of their pieces you need
- **Open in Street View:** the button in a peer's details opens Google Street View in their city, in your browser. It goes to the nearest road Google has photographed, or the nearest 360° photo someone uploaded where Google's cars haven't been. If there's nothing within 75 km, you get the satellite map (also under **From above**). An IP address only points to a city, never to a home.
- **Download progress:** pick a torrent at the top and its progress shows under the download and upload speed.
- **Globe meter:** the share of the world's land you're sharing with right now. A country counts, and glows, while data moves there and for a minute after.
- **Focus:** hover or click any country, client or network to highlight just those peers in every view.

### 🛂 Passport and place of the day

<img src="docs/passport.png" alt="Passport view">

- **Passport:** a stamp for every country you've connected with, with who stamped it, when, and a button to go and see the place. Search it, or list the countries still missing.
- **Place of the day:** one city you've shared with, picked every day. Go and see it before midnight to keep your days in a row going.

### 🔎 Search and customize

- **Search anything:** press `/` or `Ctrl+K` and type "ban list", "rules", an achievement, a country, a setting, an IP address or a torrent. Enter takes you there.
- **Customize:** change the colours, size and font of almost everything under **Settings → Customize**, with a live preview. Text is kept readable whatever you choose, and `Ctrl+Shift+0` always brings the original look back.

### 🛡️ Security: kill switch and leak test

<img src="docs/security.png" alt="Security view">

- **Kill switch:** watches your VPN adapter and the network adapter qBittorrent's connections really use. If the VPN drops, or torrents go around it (split tunneling, a missing binding, IPv6), it stops every torrent within seconds. When the VPN has been healthy again for 15 seconds, it can restart them. It also sends a Windows notification either way.
- **Boot guard:** arms the kill switch automatically every time Seed the World starts.
- **Lock qBittorrent to your VPN** with one click, so torrents can't use any other connection.
- **Leak test:** checks which way your torrents go, your public IP, whether qBittorrent is locked to the VPN adapter, the address the swarm actually sees, and IPv6 exposure. It tells you exactly what to fix.
- **Security grade (A–F):** a posture score covering encryption, binding, Web UI exposure and more, with a "fix these first" list.
- **Port check:** tells you whether peers can reach you, and why not if they can't.
- **Tracker privacy audit:** flags trackers that announce in plain text, and private-tracker passkeys sent over plain HTTP, where anyone in between could steal them.
- **Encryption view:** how much of your traffic is encrypted, and how much your ISP (or VPN exit) could read.

### 🚫 Peer Guard: threat scores and auto-ban

<img src="docs/guard.png" alt="Peer Guard view">

Every connected peer gets a **threat score from 0 to 100**, and each point has a reason you can read:

| Signal | Score |
|---|---|
| Known leech client (takes and never gives back) | +60 |
| On one of your blocklists | +50 |
| Fake client: claims to be one program, but its peer ID says another | +45 |
| Fake seed: claims 100% but keeps downloading from you | +40 |
| Datacenter IP sitting at 0% without trading a byte (a "watcher") | +35 |
| Its network is on your crawler list | +30 |
| Its progress went backwards | +30 |
| Idle at 0% with no data either way | +20 |
| Seen across your torrents and never traded data | +20 |
| Many connections from one IP, or constant reconnecting | +15 each |

On top of the scores:

- **Rules:** ban peers that match conditions you choose, permanently or for an hour, a day, a week or a month. You can combine 16 conditions: threat score, fake client, fake seed, watcher, leech, blocklist, crawler list, datacenter, VPN, plaintext, idle time, progress, client name, network name, country and port. Rules never touch your local network.
- **Auto-ban watchers:** one switch in the Security tab (also a rule here) bans every peer that sits at 0% and never sends or takes data, for 7 days. Off until you turn it on.
- **Blocklists:** subscribe to P2P, DAT, CIDR or `.gz` lists, refreshed daily, with IPv4 and IPv6.
- **Crawler list:** networks you don't trust. With learning on, banning a watcher on a hosting network adds that network automatically.
- **Ban list:** searchable, with reasons, notes, expiry times, export and import. Temporary bans lift themselves.
- **One click from anywhere:** ban a peer from its details panel or from the Security view's live threats column.

### 📦 Torrents: health and stall doctor

<img src="docs/torrents.png" alt="Torrents view">

- **Health grade (A–F)** for every torrent, based on how many full copies exist in the swarm.
- **Stall doctor:** explains why a download is stuck (no seeds, missing pieces, missing files, errors) and what to do about it.
- **"You're the last seed" warnings:** when others can only finish through you.
- **Rare and dead torrents**, a **piece map**, the **best seeders** for each torrent, and a **duplicate finder**.

### ⚙️ Automate

- **Smart seeding:** stop at a ratio you choose, but never stop a rare torrent.
- **Private tracker goals:** keep seeding until a minimum time (72 hours by default) or ratio is reached.
- **Speed schedule:** switch to slow mode during the hours you choose.
- **Game mode:** slows torrents down while a game or call is running (CS2, Valorant, Fortnite, Apex, Zoom and Teams by default; add your own).
- **Disk guard:** pauses downloads when free space runs low and resumes them when it's back.
- **Auto-move:** sorts finished files by type (videos to one folder, disk images to another).
- **Watch folder:** drop `.torrent` or magnet files in and they're added automatically.
- **RSS rules:** manage qBittorrent's RSS feeds and download rules from Seed the World. If RSS is switched off in qBittorrent, one button turns it on.
- **Safety first:** nothing in Automate can start a torrent while the kill switch is tripped.

### 🏆 Achievements, challenges and stats

<img src="docs/achievements.png" alt="Achievements view">

- **68 achievements with 342 tiers** (Bronze to Diamond) across network, seeding, speed, downloads, world, security and physics, plus some hidden ones. They're made to last: Diamond is a million peers behind a VPN, a year behind the kill switch, or being connected to all 24 time zones at the same moment.
- **Weekly challenges** worth bonus points, and **8 ranks** from *Script Kiddie* to *Legend*.
- **Seed The World:** share with 10%, 20%, 30% … up to 90% of the globe at the same moment.
- **Latest 10** and **everything you've received**, numbered in order and searchable by name, city, torrent or date.
- **Seeder card:** a shareable image of your rank and stats.
- **Stats:** a weekly report, history charts, lifetime totals and a detailed "stats for nerds" view.

### 🔔 Alerts and comfort

- **Phone alerts** through ntfy, Discord or Telegram for kill switch trips, finished downloads, failed leak tests, high-threat peers, bans and unlocks. You choose which.
- **Setup wizard:** installs qBittorrent, turns on its Web UI with a random password, binds it to your VPN, or finds a portable copy. No settings to hunt for.
- **Updates itself:** when a new version is out, it says so. One click downloads it inside the app with a progress bar, speed and time left, checks it, and restarts into it. No browser needed.
- **Its own app window**, a **tray icon**, an optional **start with Windows** setting, and Windows notifications.
- **5 themes:** Netrunner, Amber CRT, Ice, Synthwave and Mono. Optional sounds, and a bell that silences unlock pop-ups.
- **Keyboard shortcuts:** `/` searches, `1`–`9` switch tabs, `V` opens the passport, `G` `M` `R` `S` switch world views, `T` toggles the terminal, `Esc` closes panels.

## Setup

**Start `SeedTheWorld.exe`.** If it can't reach qBittorrent, it shows a setup screen that does the work for you:

| Choice | What it does |
|---|---|
| **⬇ Install it for me** | Installs the latest qBittorrent with Windows' own installer (winget), then sets it up. Windows asks for permission once. Without winget, it opens qBittorrent's download page and carries on when the install is done. |
| **⚙ Set it up for me** | If the Web UI is already on, Seed the World just uses it: no restart, and your login stays as it is (if it needs a password, type it once; it's checked on your PC and stored encrypted). If the Web UI is off, it turns it on for this PC only (`127.0.0.1`), keeps any login you already have or makes a strong random password, backs up qBittorrent's settings first and restarts qBittorrent once. Forgot your password? Tick **I don't know it** to replace it. It can also bind qBittorrent to your VPN adapter. Your torrents aren't touched. |
| **📂 Browse…** | For qBittorrent in a folder of its own or a portable copy: pick its `qbittorrent.exe` and Seed the World uses that one. |
| **🔌 It's already set up** | Connect with the Web UI address and login you already use. |

If qBittorrent is set up but closed, the screen shows a **Start qBittorrent** button instead. The same screen is in **Settings → qBittorrent connection** whenever you want to run it again.

The first time qBittorrent starts, it shows its legal notice. Read it and click **I Agree**: Seed the World never clicks it for you.

A globe icon sits in the system tray (Windows 11 may hide it under the **^** arrow). Right-click it to **open the dashboard**, turn **Start with Windows** on or off, or **quit**. Closing the dashboard window doesn't stop Seed the World; the kill switch and Guard keep running in the tray.

**Recommended:** turn on the kill switch in **Security**, then run the leak test. It confirms qBittorrent only talks through your VPN.

**Just want to look around?** Run `SeedTheWorld.exe --demo` for a simulated swarm. No qBittorrent needed.

<details>
<summary><b>Prefer to set up qBittorrent by hand?</b></summary>

1. In qBittorrent, open **Tools → Options → Web UI**.
2. Tick **Web User Interface (Remote control)**.
3. Set **IP address** to `127.0.0.1`, so nothing else on your network can reach it.
4. Set a username and password. qBittorrent 5 won't start its Web UI without them. If you also tick **Bypass authentication for clients on localhost**, Seed the World won't need them.
5. In Seed the World, choose **It's already set up** and enter the address (`http://127.0.0.1:8080` by default) and the login.
6. Optional: bind qBittorrent to your VPN under **Options → Advanced → Network interface** (NordLynx for NordVPN).

</details>

### Options

| Option | What it does |
|---|---|
| `--demo` | Simulated swarm with fake addresses, for trying it out |
| `--qb URL` | qBittorrent Web UI address (default `http://127.0.0.1:8080`) |
| `--home "52.37,4.90,Amsterdam"` | Your location, for distances and bearings (remembered) |
| `--no-geo` | Don't look up locations online (see [Privacy](#privacy-and-security)) |
| `--no-ping` | Don't ping peers |
| `--port 8765` | Dashboard port |
| `--qb-profile DIR` | qBittorrent's profile folder, if you start qBittorrent with `--profile` |
| `--browser` | Open in a normal browser tab instead of its own window |
| `--no-browser` | Don't open the dashboard at startup |

### Coming from SwarmScope?

Seed the World is the new name of SwarmScope. Quit SwarmScope from its tray icon, then start Seed the World: your achievements, countries, bans, rules and settings are all still there. The first start saves a copy of them in `backup-before-3.0`. The achievements are much harder now, so some tiers lock again. Everything you've counted so far still counts towards them.

## Privacy and security

Seed the World is a security tool, so here is exactly what it does with your data:

- **The dashboard only listens on your own PC** (`127.0.0.1`). Every action that changes something needs a special header and a same-site request, so a website open in your browser can't ban peers or switch off your kill switch.
- **Locations come from [ip-api.com](https://ip-api.com).** Peer IP addresses are sent there in batches and cached for 30 days. Your own public IP is checked there too: every 5 minutes, or every 20 seconds while the kill switch is armed. If ip-api.com doesn't answer, `checkip.amazonaws.com` or `api.ipify.org` is asked instead. Whether your torrents use the VPN is read from Windows' own connection list, on your PC. The free service uses plain HTTP and is for non-commercial use. `--no-geo` turns all of this off, at the cost of city, ISP and VPN detection.
- **Street View and satellite maps** open Google Maps in your browser. Google gets that city's coordinates only when you click, never the peer's IP address. For Street View, the app first asks Google Maps for the nearest road with photos.
- **Phone alerts** go only to the services you set up yourself.
- **Updates come from this repository's [releases](../../releases).** The app asks GitHub for the newest version when it starts and every 6 hours (**Settings → Updates** turns that off). It only downloads one when you click update, only over HTTPS from GitHub, and only installs it if its SHA-256 checksum matches. If the new version doesn't start, the old one stays.
- **Your data stays local** in `%LOCALAPPDATA%\SwarmScope` (the app's old name, kept so nothing gets lost). Alert tokens and your qBittorrent password are encrypted with Windows DPAPI, so they're useless on another PC.
- **Pings and names:** Seed the World pings the peers you're already connected to (`--no-ping` turns that off) and looks up their reverse DNS names through your normal DNS server.
- **The setup screen** only goes online when you click **Install it for me**: winget downloads qBittorrent's official installer and checks its hash. **Set it up for me** edits qBittorrent's settings file on your PC, after saving a backup next to it (`qBittorrent.ini.before-seedtheworld-….bak`).
- **No telemetry, no accounts, no update checks.**

## FAQ

**Does Seed the World download anything?**
No. It's a dashboard. qBittorrent does the downloading; Seed the World watches, protects and automates it.

**Does it work with Transmission, Deluge or other clients?**
Not yet. It's built so that other clients can be added; Transmission is planned next.

**Will it slow down my downloads?**
No. It asks qBittorrent for updates once a second, which is the same thing qBittorrent's own Web UI does.

**What happens if I close the window?**
Seed the World keeps running in the tray, with the kill switch and Guard active. Quit from the tray icon to stop it.

**Is the threat score always right?**
No. It's a set of heuristics. A stalled seedbox can look like a watcher, for example. That's why every score shows its reasons and rules are off until you turn them on.

**Is torrenting legal?**
BitTorrent is a legal technology used for Linux ISOs, games, open movies and more. What you download is your responsibility.

## Build from source

You need Python 3.12 or newer. The app itself uses only Python's standard library.

```powershell
# run from source (no packages needed)
python seedtheworld.py
python seedtheworld.py --demo

# build SeedTheWorld.exe (sets up its own build environment the first time)
.\build_exe.cmd
```

`build_exe.cmd` creates `.buildenv` with PyInstaller, pystray and Pillow, draws the icon with `tools/make_icon.py`, and writes `dist\SeedTheWorld.exe`.

**How it's built:** `seedtheworld.py` polls qBittorrent's Web API once a second, enriches every peer (location, reverse DNS, ping, client fingerprint, threat score) and serves the dashboard from `web/`: plain HTML, CSS and JavaScript with no frameworks and no build step. The world map comes from [Natural Earth](https://www.naturalearthdata.com/) (public domain) through `tools/build_world.py`.

## Roadmap

- Support for Transmission, then Deluge and rTorrent
- Offline location database, so peer IPs never leave your PC
- Suspicious-file warnings (an `.exe` inside a "movie")
- French translation
- Read-only phone view on your home network

## Support

Seed the World is free and always will be. If it's useful to you, you can buy me a coffee:

[![Support me on Ko-fi](https://ko-fi.com/img/githubbutton_sm.svg)](https://ko-fi.com/petevegas)

## License

[MIT](LICENSE). Seed the World isn't affiliated with qBittorrent or Google. Google Street View and its icon belong to Google.
