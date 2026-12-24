**SEE the world you seed: a live globe, passport and security dashboard for qBittorrent.**

SwarmScope is now called **Seed the World**. Quit SwarmScope from its tray icon first, then start this one: your achievements, countries, bans, rules and settings carry over.

### New in 3.1.0
- **Auto-ban watchers:** a new switch in the Security tab, under Watchers. Peers that sit at 0% and never send or take data are banned for 7 days. It's off until you turn it on, and it's also a rule in the Guard tab, where you can change it.
- Peers aren't called watchers anymore while you have 0% of that torrent yourself: there's nothing they could take from you yet. Devices on your own network aren't either.
- The crawler list only learns hosting networks now. Before, banning a watcher on a home connection put its whole internet provider on the list.

Already on 3.0.0 or newer? Click **Update** in the app and it installs itself. On 2.3.x or older, download it below once.

### Download
**`SeedTheWorld.exe`** below: one file, nothing to install. Double-click it and the dashboard opens in its own window, with a globe icon in the system tray.

Windows may say **"Windows protected your PC"** because the exe isn't code-signed. Click **More info → Run anyway**. This file was built automatically by GitHub Actions from the source in this repository.

No setup needed: if Seed the World can't reach qBittorrent, it offers to install it, turn on its Web UI with a random password, or find a portable copy. See the [README](https://github.com/0x9cf3/swarmscope#setup) for details. Run `SeedTheWorld.exe --demo` to try it without qBittorrent.

### What's in it
- **Setup wizard:** installs qBittorrent with winget, turns on its Web UI for this PC only, binds it to your VPN, or uses a qbittorrent.exe you pick
- **World:** every peer on a 3D globe, map, radar and swarm view, a live terminal, full peer details and a button to see their city in Street View, on the nearest road that has photos
- **Globe meter, passport and place of the day:** how much of the world you're sharing with right now, a stamp for every country, and one new place to go and see each day
- **Search and customize:** find anything with `/`, and change the colours, size and font of almost everything
- **Security:** VPN kill switch that checks which way your torrents really go (fixes "exposed" alarms while the VPN was on), one-click lock to your VPN, boot guard, leak test, A–F security grade, port check and tracker privacy audit
- **Peer Guard:** 0–100 threat scores, auto-ban rules, blocklists, a crawler list and a ban list with notes
- **Torrents:** health grades, stall doctor, last-seed warnings, piece map and duplicate finder
- **Automate:** smart seeding, private tracker goals, speed schedule, game mode, disk guard, auto-move, watch folder and RSS
- **Achievements:** 68 achievements with 342 tiers that take months or years to max out, weekly challenges, ranks and a seeder card. Coming from SwarmScope, some tiers lock again because the goals are harder; everything you've counted still counts
- **Updates:** a new version downloads and installs itself from inside the app with one click, from 3.0.0 on
- **Desktop:** its own app window, tray icon, start with Windows, kill switch notifications and phone alerts (ntfy, Discord, Telegram)
