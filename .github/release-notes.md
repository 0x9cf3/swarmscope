**SwarmScope: a live security and swarm dashboard for qBittorrent.**

### Download
**`SwarmScope.exe`** below: one file, nothing to install. Double-click it and the dashboard opens in its own window, with a globe icon in the system tray.

Windows may say **"Windows protected your PC"** because the exe isn't code-signed. Click **More info → Run anyway**. This file was built automatically by GitHub Actions from the source in this repository.

No setup needed: if SwarmScope can't reach qBittorrent, it offers to install it, turn on its Web UI with a random password, or find a portable copy. See the [README](https://github.com/0x9cf3/swarmscope#setup) for details. Run `SwarmScope.exe --demo` to try it without qBittorrent.

### What's in it
- **Setup wizard:** installs qBittorrent with winget, turns on its Web UI for this PC only, binds it to your VPN, or uses a qbittorrent.exe you pick
- **World:** every peer on a 3D globe, map, radar and swarm view, a live terminal and full peer details
- **Security:** VPN kill switch, boot guard, leak test, A–F security grade, port check and tracker privacy audit
- **Peer Guard:** 0–100 threat scores, auto-ban rules, blocklists, a crawler list and a ban list with notes
- **Torrents:** health grades, stall doctor, last-seed warnings, piece map and duplicate finder
- **Automate:** smart seeding, private tracker goals, speed schedule, game mode, disk guard, auto-move, watch folder and RSS
- **Achievements:** 62 achievements with 290 tiers, weekly challenges, ranks and a seeder card
- **Desktop:** its own app window, tray icon, start with Windows, kill switch notifications and phone alerts (ntfy, Discord, Telegram)
