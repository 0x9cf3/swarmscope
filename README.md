# SwarmScope

A live command center for **qBittorrent**. It shows who you're connected to on a 3D globe, scores every peer for threats, checks that your VPN isn't leaking, and can stop your torrents the moment the VPN drops.

It's a single Python file with **no dependencies**. It runs locally on `127.0.0.1` and opens in your browser.

![World view](docs/world.png)

## Features

**World**
- 3D globe, flat map, radar and swarm views of every connected peer, with traffic arcs and country labels
- Live terminal: connects, disconnects, pings, reverse DNS, bans and unlocks as they happen
- Click any peer for full details: client, OS guess, location, ISP and network type, latency against the light-speed limit, transfer stats

**Security and privacy**
- **Kill switch**: stops every torrent when the VPN adapter goes down or your public IP stops looking like a VPN, and can restart them once it's back
- **Leak test**: checks your public IP, whether qBittorrent is bound to the VPN adapter, the address the swarm sees, and IPv6
- Port check, tracker privacy audit (flags private passkeys sent over plain HTTP), and how much of your traffic is encrypted

**Peer Guard**
- A threat score from 0 to 100 for every peer: fake clients, fake seeds, datacenter "watchers", leech clients, blocklists
- Rules that auto-ban matching peers (permanently or for a set time), a searchable ban list with notes, export and import
- Blocklist subscriptions (P2P, DAT, CIDR, `.gz`) and a crawler list of networks you don't trust

**Torrents**
- A health grade from A to F for each torrent, based on how many full copies exist
- Stall doctor, "you're the last seed" warnings, rare-piece map, best seeders, duplicate finder

**Automate**
- Smart seeding (stop at a ratio unless the torrent is rare), private-tracker seed goals
- Speed schedule, game mode (slows down while a game runs), disk-space guard
- Auto-move finished files by type, watch folder for `.torrent` and magnet files, RSS rules

**Achievements and stats**
- 62 achievements with 290 tiers (some hidden), weekly challenges, ranks and a shareable seeder card
- Weekly report, history and lifetime stats

**Alerts**
- Optional phone alerts through ntfy, Discord or Telegram for kill switch trips, bans and unlocks

<p>
  <img src="docs/security.png" width="49%" alt="Security">
  <img src="docs/guard.png" width="49%" alt="Peer Guard">
</p>
<p>
  <img src="docs/torrents.png" width="49%" alt="Torrents">
  <img src="docs/achievements.png" width="49%" alt="Achievements">
</p>

## Requirements

- Windows 10 or 11
- Python 3.12 or newer, from [python.org](https://www.python.org/downloads/)
- qBittorrent with the Web UI turned on

## Setup

1. In qBittorrent, open **Tools → Options → Web UI**:
   - Tick **Web User Interface (Remote control)**
   - Set **IP address** to `127.0.0.1` so nothing else on your network can reach it
   - Either set a username and password, or tick **Bypass authentication for clients on localhost**
2. Download this repository (green **Code** button → **Download ZIP**) and unzip it.
3. Double-click **`SwarmScope.cmd`**. The dashboard opens in your browser.
   If qBittorrent needs a password, SwarmScope asks for it once and stores it encrypted with Windows DPAPI.

No qBittorrent? Double-click **`SwarmScope (demo).cmd`** to explore a simulated swarm.

### Command-line options

```
python swarmscope.py [--qb URL] [--user USER] [--password PASS] [--port 8765]
                     [--home "lat,lon,Name"] [--no-geo] [--no-ping]
                     [--demo] [--no-browser] [--quiet]
```

| Option | What it does |
|---|---|
| `--qb` | qBittorrent Web UI address (default `http://127.0.0.1:8080`) |
| `--home "52.37,4.90,Amsterdam"` | Your location, for distances and bearings (remembered) |
| `--no-geo` | Don't look up peer locations online |
| `--no-ping` | Don't ping peers |
| `--port` | Dashboard port (default 8765) |

Keys: `1`–`9` switch tabs, `G` `M` `R` `S` switch world views, `T` toggles the terminal, `Esc` closes panels.

## Privacy

- The dashboard listens on `127.0.0.1` only. Changes need a custom header and a same-origin request, so other websites can't trigger bans or switch off the kill switch.
- **Locations come from [ip-api.com](https://ip-api.com)**: peer IP addresses are sent there in batches and cached for 30 days. Your own public IP is checked there too (every 5 minutes, or every 20 seconds while the kill switch is armed), which is how SwarmScope knows the VPN is up. The free tier uses plain HTTP and is for non-commercial use. `--no-geo` turns all of it off.
- Phone alerts only go to the services you set up yourself.
- Settings, bans and achievements are stored in `%LOCALAPPDATA%\SwarmScope`. Alert tokens and your qBittorrent password are encrypted with Windows DPAPI.

## How it works

`swarmscope.py` polls the qBittorrent Web API once a second, enriches each peer (location, reverse DNS, ping, client fingerprint, threat score) and serves the dashboard from `web/`. The page is plain HTML, CSS and JavaScript with no build step.

The world map is built from [Natural Earth](https://www.naturalearthdata.com/) country data (public domain) by `tools/build_world.py`.

## License

[MIT](LICENSE)
