**SEE the world you seed: a live globe, passport and security dashboard for qBittorrent.**

SwarmScope is now called **Seed the World**. Quit SwarmScope from its tray icon first, then start this one: your achievements, countries, bans, rules and settings carry over.

## New in 3.2.0
**Every page is in order of importance now**, like the settings on a phone: what needs you first, then what you use most, then the details.
- **Settings:** updates are at the top.
- **Security:** boot guard sits with the kill switch, and threats aren't at the bottom of a narrow window anymore.
- **Peers:** speeds and threat score are visible without scrolling sideways.
- **Automate:** four groups instead of one long list. **Stats:** what's happening now comes before the history.

**The biggest fixes**
- **RSS rules now work:** qBittorrent has RSS switched off by default and nothing told you. There's a button to turn it on.
- Honest peers aren't called fake seeds, watchers or reconnecting anymore because they just finished, or share several torrents with you.
- **Ban** also works on a peer that has just disconnected.
- A blocklist that can't be downloaded keeps its addresses and is tried again within minutes. Before, it stayed empty for a day.
- Watch folder: files that are still being written, or that arrive while qBittorrent is closed, aren't marked as failed.
- **Start with Windows** follows the exe when you move or replace it.

All of them are in **Full patch notes**.

Already on 3.0.0 or newer? Click **Update** in the app and it installs itself. On 2.3.x or older, download it below once. Everything else that changed since 2.3.1 is under **Full patch notes**.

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

## Full patch notes: everything since SwarmScope 2.3.1

### 3.2.0: Peer Guard and security
- A peer has to keep downloading for 30 seconds after saying it has everything before it counts as a fake seed.
- Reconnects and connections from one address are counted per torrent. "Never traded data" looks at every torrent you share.
- Blocklists: retried after 1, 2, 4 … minutes, a failed one keeps its addresses, flipping a switch doesn't download them all again, and a web page that isn't a list is refused. Auto-ban never touches your own network.
- The ban list searches, exports and unbans everything, not only the newest 500.
- Importing addresses tells you how many were new, already banned or didn't fit, and is much faster.
- Crawler networks learned from a ban you made by hand survive a restart, and rules keep their counters when you save.
- Trackers with two addresses on one torrent count once, and the Threats number counts every peer once.

### 3.2.0: automation
- RSS: a new rule can't replace an old one with the same name, and you're asked before saving a rule that downloads everything.
- Watch folder: every magnet link in a file is added, and a file that can't be renamed isn't added twice.
- Disk guard also stops magnet links that are still loading, and forgets what it stopped when you switch it off.
- A schedule from 00:00 to 00:00 means the whole day.
- The hit-and-run warning comes once a day, not every 10 minutes.
- Smart seeding doesn't list torrents that are stopped already.

### 3.2.0: pages
- Percentages in Stats are right when you hover a bar, and "no limit" no longer shows as -1.
- The weekly report counts real bans only, and today's countries survive a restart.
- The piece map of an open download keeps up.
- Peers: names sort A to Z, `ip:port` can be searched, and an empty list says why.
- Escape clears a search box. Number keys close an open window first.
- Clicking a pop-up opens the right page.
- A peer with a very long name or address can't push its BAN button out of the card anymore.
- Old bans show at once when you pick them in the search.
- Country names near the edge of the globe aren't cut off.
- "Geo lookup failed" is said once instead of every 30 seconds.

### 3.1.0
- **Auto-ban watchers:** a new switch in the Security tab, under Watchers. Peers that sit at 0% and never send or take data are banned for 7 days. It's off until you turn it on, and it's also a rule in the Guard tab, where you can change it.
- Peers aren't called watchers anymore while you have 0% of that torrent yourself: there's nothing they could take from you yet. Devices on your own network aren't either.
- The crawler list only learns hosting networks now. Before, banning a watcher on a home connection put its whole internet provider on the list.

### 3.0.1
- The Threats list in the Security tab had a bright white scrollbar, and text boxes had a white corner. Both are dark now.

### 3.0.0: new
- **New name, icon and exe:** SwarmScope is now Seed the World. Your data carries over, and the first start saves a copy of it.
- **Updates inside the app:** it tells you when there's a new version, then downloads, checks and installs it, with live %, speed and time left. If the new version doesn't start, the old one comes back.
- **Lock qBittorrent to your VPN** with one click, so torrents can't use any other connection.
- **Street View:** see a peer's city on the nearest road that has photos, or on the satellite map if there's nothing within 75 km.
- **Passport:** a stamp for every country, plus a place of the day.
- **Globe meter:** how much of the world's land you're sharing with right now.
- **Search:** `/` or `Ctrl+K` finds anything.
- **Customize:** colour, size and font of almost everything, with a preview and reset.
- **Achievements:** 68 with 342 tiers (62 with 290 before), and lists of your latest 10 and everything you've received.
- **Download progress** under the speeds when you select a torrent.
- **Bar at the top:** Terminal and Panel buttons next to the bell, on every tab.

### 3.0.0: VPN and kill switch
- **No more false "EXPOSED" alarm while the VPN is on.** The app looked up its own public IP, and if that check failed after the VPN connected, it kept the old home address. It now checks which network adapter qBittorrent's connections really use, and never relies on an old address.
- Torrents that really go around the VPN now trip the kill switch, IPv6 included.
- If qBittorrent misses the stop command, the kill switch keeps trying. Restarting torrents afterwards is retried too.
- Torrents that were added, started or being moved while the VPN was away are stopped too.
- The kill switch stopped watching after the PC's clock was set back.
- It couldn't be turned off once it had tripped.
- The leak test no longer freezes the dashboard, and its button shows when it's running.

### 3.0.0: torrents and automation
- Game mode, disk guard, watch folder and auto-move all stopped working while a program with letters like É or ü in its name was running.
- Small, fast downloads could miss "download complete" and auto-move, and a recheck could be called a finished download.
- Peer lists of different torrents could get mixed up.
- Watch folder: files qBittorrent refuses are reported, and other files in the folder no longer get in the way.
- Slow mode is switched back off after a restart or quit, but only if the app turned it on.
- RSS feeds inside folders are listed.
- Trackers that can't be reached are counted as failing on newer qBittorrent versions too.
- No more "-1 B" for magnet links, and duplicates are found in names of every alphabet.
- Weekly report: compares real calendar days, and switching to another qBittorrent no longer counts as uploading.

### 3.0.0: Peer Guard
- Blocklists in DAT format are read correctly, including addresses like 001.009.096.105 and entries marked as allowed.
- Banning no longer freezes the dashboard when qBittorrent is slow.
- A network with an apostrophe in its name broke the "add to crawler list" button.
- A peer whose provider names its address "localhost" was shown with your own PC's name.

### 3.0.0: dashboard
- Clicks, typed text, selections and scroll positions survive the page refresh. Before, clicks got lost and switches flipped back before you could save.
- Automate shows "not saved yet" and keeps your changes until you save. An empty number box keeps the old value.
- Peers: empty values sort last, and addresses sort in number order.
- Late answers for another torrent or peer are ignored.
- The connection form on the NO SIGNAL screen read the wrong boxes.
- No false NO SIGNAL when you remove a torrent.
- The globe has no more horizontal lines, and the header, tabs and windows fit any window or text size.

### 3.0.0: starting, saving and running for a long time
- A damaged save file could stop the app from opening. It's set aside now, with a copy kept.
- Saving survives crashes and power cuts, and a full disk or blocked folder is reported.
- Memory no longer keeps growing over weeks, and unique peers are no longer capped at 200,000.
- Quitting no longer hangs and blocks the next start. If an old copy is stuck, you get a clear message.
- Odd or broken answers from qBittorrent no longer break a page, and a wrong address or login gets a clear message.
- The demo takes the next free port instead of opening your real dashboard.

### 3.0.0: privacy
- Opening Street View asks Google for the nearest road with photos.
- If ip-api.com doesn't answer, the app asks Amazon or ipify for your public IP.
- The app asks GitHub for a newer version when it starts and every 6 hours. You can turn that off in Settings.

### 3.0.0: harder achievements
Tiers you no longer qualify for are locked again, but everything you've counted still counts. Weekly challenges are harder too, for example 100 countries instead of 30.

**New ones, with their top goal**
- **Seed The World:** Share with 90% of the globe at the same moment
- **Every Shore:** Keep sharing with all 6 inhabited continents for 30 days without a break
- **Hold The Globe:** Keep sharing with 25% of the globe for 30 days without a break
- **The Sun Never Sets:** Share across all 24 time zones at the same moment
- **Sightseer:** See 1,000 places you've shared with in Street View
- **Daily Traveller:** Visit the place of the day 365 days in a row

<details>
<summary><b>Every top goal, before and now</b></summary>

| Achievement | 2.3.1 | Now |
|---|---|---|
| Heavy Lifter | 50 | 250 |
| Mega Seed | 5 TiB | 25 TiB |
| Pillar Of The Swarm | 100 TiB | 1 PiB |
| Ratio Master | 100 | 500 |
| Benefactor | 100 | 1,000 |
| Marathon | 2 years | 3 years |
| Librarian | 500 | 2,500 |
| Long Haul | 250 | 500 |
| Lifeline | 250 | 1,000 |
| Last Seed Standing | 50 | 250 |
| Night Shift | 1 TiB | 10 TiB |
| Uplink | 100 MiB/s | 200 MiB/s |
| Firehose | 50 MiB/s | 100 MiB/s |
| Generous | 25 MiB/s | 100 MiB/s |
| Finish Line | 500 | 2,500 |
| Big Fish | 500 GiB | 1 TiB |
| Cartographer | 150 | 225 |
| World At Once | 75 | 150 |
| City Collector | 1,000 | 25,000 |
| Hometown Hero | 250 | 10,000 |
| Night Owl | 500 | 1,000,000 |
| Hive Mind | 100,000 | 5,000,000 |
| Crowd Surfer | 500 | 5,000 |
| ASN Collector | 1,000 | 20,000 |
| Polyglot | 30 | 100 |
| Version Hoarder | 400 | 2,500 |
| Exotic Client | 15 | 75 |
| Seedbox Hunter | 1,000 | 100,000 |
| Masked Strangers | 1,000 | 1,000,000 |
| On The Go | 250 | 500,000 |
| Next Generation | 1,000 | 500,000 |
| Open Door | 2,500 | 250,000 |
| Hash Table Hunter | 10,000 | 1,000,000 |
| Word Of Mouth | 10,000 | 1,000,000 |
| LAN Party | 25 | 50 |
| Old Friends | 3 days | 30 days |
| Cipher | 5,000 | 1,000,000 |
| Dark Channel | 200 | 1,000 |
| Tin Foil Hat | 150 | 500 |
| Ghost Protocol | 100 days | 1 year |
| Guardian | 100 days | 1 year |
| Watchtower | 100 days | 1 year |
| Exterminator | 1,000 | 100,000 |
| Challenger | 52 | 300 |

These measure something harder now:

| Achievement | 2.3.1 | Now |
|---|---|---|
| Continental | Peers from 6 inhabited continents | 50,000 peers from every inhabited continent |
| Antipodean | A peer 19,000 km away | 100,000 peers more than 15,000 km away |
| Neighbourhood Watch | A peer within 5 km of you | 25,000 peers within 100 km of you |
| Around The Clock | Peers in 30 different time zones | Be connected to all 24 time zones at the same moment |
| Next Door | Ping a peer in under 1 ms | Ping 25,000 peers in under 20 ms |
| Lag Monster | Ping a peer at 1,000 ms or more | Ping 50,000 peers at 500 ms or more |
| Speed Of Light | A ping within 90% of the light-speed limit (500+ km away) | 50,000 pings at half the speed of light or better (500+ km away) |
| Ghostbuster | Ban a watcher | Ban 5,000 watchers |
| Caught Red-Handed | Ban a peer that faked its client or its progress | Ban 25,000 peers that faked their client or progress |
| Leak Proof | Pass every step of the leak test | Pass every step of the leak test on 365 different days |

The six continent tours keep their top goal, every country there, with harder tiers below it. First Contact and Lawmaker are unchanged.

</details>
