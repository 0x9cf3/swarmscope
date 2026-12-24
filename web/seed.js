// Seed the World: the globe meter, Street View, the passport, the place of the day and the search box.
// Loaded last; uses the helpers of the main script and plus.js.
"use strict";
let PL = null, plBusy = false;      // passport stamps, places seen and today's place, from /api/plus?part=places
const CONT = ["Europe", "Asia", "Africa", "North America", "South America", "Oceania"];
const INK = { Europe: "#6fb4ff", Asia: "#ff8f8f", Africa: "#ffc65c", "North America": "#7fe0a3", "South America": "#d6a2ff", Oceania: "#5fe3e6" };
const inkOf = (ct, part) => lkInk(INK[ct] || "#a9c7d1", part);
const contOf = (c) => CONT.includes(c) ? c : "Islands and elsewhere";
const HOURS = (x) => { try { if (x.tz) return new Intl.DateTimeFormat("en-GB", { weekday: "long", hour: "2-digit", minute: "2-digit", timeZone: x.tz }).format(new Date()); } catch (e) {}
  if (x.tzo == null) return ""; const d = new Date(Date.now() + x.tzo * 1000); return pad(d.getUTCHours()) + ":" + pad(d.getUTCMinutes()); };
async function loadPlaces() { if (plBusy) return; plBusy = true; const d = await pget("places"); plBusy = false; if (d && !d.error) PL = d; }
const seenIt = (city, cc) => !!PL && !!city && PL.sights.includes(city + "|" + cc);
function openBox(html) { achOpen = null; $("modalBox").innerHTML = `<button class="x" onclick="closeModal()" aria-label="Close">✕</button>` + html; $("modalBox").scrollTop = 0; $("modal").classList.add("on"); }

// ------------------------------------------------------------------ the Street View icon
const svIcon = (w = 26) => `<img class="svic" src="/streetview.png" width="${w}" height="${w}" alt="" draggable="false">`;
const SEE = (kind, x, pod) => ` data-see="${kind}" data-lat="${x.lat}" data-lon="${x.lon}" data-city="${esc(x.city || "")}" data-cc="${esc(x.cc || "")}"${pod ? ' data-podday="1"' : ""}`;
let svNow = null;   // the click being handled, or the last one: the details panel redraws itself every second or two and must keep showing it
const svKey = (kind, lat, lon) => `${kind}|${+lat}|${+lon}`;
const svSays = (kind, x) => svNow && svNow.key === svKey(kind, x.lat, x.lon) && Date.now() < svNow.till ? svNow : null;
function svButtons(x, pod) {   // the two ways to look at a city
  const st = svSays("street", x), busy = svNow && svNow.busy ? " disabled" : "";
  return `<div class="svrow"><button class="svbtn"${busy}${SEE("street", x, pod)}${TT("Open in Street View", `Opens Google Street View on the nearest road to ${x.city} that has photos, in your browser. Google gets the coordinates when you click, nothing before that.`)}>${svIcon(30)}<span>OPEN IN STREET VIEW<small>${st ? esc(st.text) : esc(x.city) + (x.country || x.co ? ", " + esc(x.country || x.co) : "")}</small></span></button>
    <button class="btn"${busy}${SEE("map", x, pod)}${TT("From above", "Google's satellite map of the same area.")}>🛰 FROM ABOVE</button></div>`;
}
/** Street View block in a connection's advanced details */
function svPeer(p) {
  if (p.lat == null || p.approx || !p.city) return `<div class="sec2 svbox"><div class="svrow"><button class="svbtn" disabled>${svIcon(30)}<span>OPEN IN STREET VIEW<small>no city known for this one</small></span></button>
    ${p.lat != null && p.cc ? `<button class="btn"${SEE("country", { lat: p.lat, lon: p.lon, cc: p.cc })}>🛰 ${esc((p.co || p.cc).toUpperCase())} FROM ABOVE</button>` : ""}</div>
    <div class="svnote">Only the country is known for this address${p.lat == null ? ", or it hasn't been looked up yet" : ""}, so there's no street to show.</div></div>`;
  const srv = p.prx ? "This is a VPN or proxy address: you'll see the city its server is in, which may be far from the person." : p.dc ? "This address is in a datacenter: you'll see the city the server is in." : "";
  return `<div class="sec2 svbox">${svButtons(p)}<div class="svnote">${srv ? `<span class="l-y">${srv}</span> ` : ""}Shows the area, not their home: an IP address only points to a city, sometimes the wrong one. It opens on the nearest road with street photos.${seenIt(p.city, p.cc) ? ` <span class="l-g">✔ You've seen ${esc(p.city)}.</span>` : ""}</div></div>`;
}
document.addEventListener("click", async (e) => {
  const b = e.target.closest && e.target.closest("[data-see]"); if (!b || b.disabled) return;
  e.stopPropagation(); hideTip();
  if (svNow && svNow.busy) return;      // one click, one tab
  const d = b.dataset, key = svKey(d.see, d.lat, d.lon), was = (b.querySelector("small") || {}).textContent;
  const all = () => [...document.querySelectorAll("[data-see]")], say = (t) => all().forEach((x) => { const m = x.querySelector("small"); if (m && svKey(x.dataset.see, x.dataset.lat, x.dataset.lon) === key) m.textContent = t; });
  svNow = { key, busy: true, till: Date.now() + 60000, text: d.see === "street" ? "finding the nearest road…" : "opening in your browser…" };
  all().forEach((x) => { x.disabled = true; }); say(svNow.text);
  const r = await ppost({ action: "see", kind: d.see, lat: +d.lat, lon: +d.lon, city: d.city, cc: d.cc, pod: !!d.podday });
  svNow.busy = false; all().forEach((x) => { x.disabled = false; });
  if (r.error) { svNow = null; say(was); return pnote("STREET VIEW", r.error); }
  svNow.text = r.km >= 1 ? `opened · ${Math.round(r.km)} km from the city centre` : "opened in your browser"; svNow.till = Date.now() + 8000; say(svNow.text);
  if (r.note) pnote("STREET VIEW", r.note);
  if (!r.opened) window.open(r.url, "_blank", "noopener");
  await loadPlaces(); if (view === 13) renderPass();
  if ($("podBox")) podOpen();
}, true);

// ------------------------------------------------------------------ how much of the globe you're sharing with, live
function renderMeter(s) {
  const g = s.globe, el = $("gmeter"); if (!g || held) return;
  const best = Math.max(g.best || 0, g.pct), nx = g.next, pl = (n, a, b) => `${n} ${n === 1 ? a : b}`;
  const html = `<span class="gm1"><b>${g.pct.toFixed(1)}%</b> OF THE GLOBE</span><span class="gmbar"><i style="width:${Math.min(100, g.pct)}%"></i>${best ? `<u style="left:${Math.min(99.5, best)}%"></u>` : ""}${nx ? `<em style="left:${nx}%"></em>` : ""}</span>
    <span class="gm2">${g.cc.length ? `${pl(g.cc.length, "country", "countries")} on ${pl(g.ct, "continent", "continents")}` : "nothing moving right now"}</span>
    <span class="gm2">record ${best.toFixed(1)}%${nx ? ` · next goal ${nx}%` : " · every goal reached"}</span>`;
  if (el._html !== html) { el._html = html; el.innerHTML = html; }
}
$("gmeter").setAttribute("data-tip", "Your share of the globe\u001fThe land area of every country you uploaded to or downloaded from in the last minute, as a share of all land on Earth without Antarctica. Those countries glow. The yellow line is your record.\n\nClick for the achievement.");
$("gmeter").onclick = () => openAch("seed_the_world");
let podDay = "";
function seedPoll(s) {
  renderMeter(s);
  const p = s.pod;
  if (p && p.day + p.city !== podDay) { podDay = p.day + p.city; loadPlaces();
    if (!p.seen && localStorage.getItem("ss.podday") !== p.day) { localStorage.setItem("ss.podday", p.day); toast({ k: "pod", t: Date.now() / 1000, city: p.city, country: p.country }); } }
}
function seedEvents(evs, first) { if (!first && evs.some((e) => e.k === "region" || e.k === "ach")) loadPlaces().then(() => { if (view === 13) renderPass(); }); }

// ------------------------------------------------------------------ place of the day
function podCard() {
  const p = S && S.pod, t = PL && PL.today;
  if (!p) return `<div class="rc"><div class="rh">PLACE OF THE DAY</div><div class="l-d" style="font-size:11px">Somewhere you've shared with shows up here once a city is known.</div></div>`;
  return `<div class="rc podc" data-pod><div class="rh">PLACE OF THE DAY<span>${p.streak ? `${p.streak} day${p.streak === 1 ? "" : "s"} in a row` : "open ›"}</span></div>
    <div class="podr">${svIcon(26)}<div><b>${esc(p.city)}</b><div class="l-d">${esc(p.country)}</div></div>${t && t.city === p.city && !p.seen ? `<button class="btn yel"${SEE("street", t, true)}>GO SEE IT</button>` : p.seen ? `<span class="l-g">✔ seen</span>` : ""}</div></div>`;
}
function podOpen() {
  const p = PL && PL.today; if (!p) return loadPlaces().then(() => PL && PL.today ? podOpen() : pnote("PLACE OF THE DAY", "Nothing to show yet. It needs one city you've shared with."));
  const time = HOURS(p), row = (k, v) => v ? `<div>${k}</div><div>${v}</div>` : "";
  openBox(`<div id="podBox"><div class="mhead">${svIcon(58)}<div><div class="l-d" style="font-size:10.5px;letter-spacing:2px">PLACE OF THE DAY · ${esc(p.day)}</div><div class="rank-n" style="font-size:26px">${esc(p.city)}</div><div class="l-c">${esc([p.region !== p.city ? p.region : "", p.country].filter(Boolean).join(", "))}</div></div></div>
    <div class="kv" style="margin-bottom:14px">${row("there right now", time && `<b>${esc(time)}</b>`)}${row("from you", p.dist != null ? km(p.dist) : "")}${row("you know it from", p.shared ? "sharing data with someone there" : "a connection with someone there")}${row("connected now", p.now ? `${p.now} peer${p.now === 1 ? "" : "s"} in this city` : "")}</div>
    ${svButtons(p, true)}<div class="svrow"><button class="btn" data-fly="${p.lat},${p.lon}">◎ SHOW ON THE GLOBE</button></div>
    <div class="note">${p.seen ? `<span class="l-g">✔ You went to look today.</span> ` : ""}${PL.streak ? `${PL.streak} day${PL.streak === 1 ? "" : "s"} in a row, best ${PL.best}. ` : ""}A new place every day, picked from the cities you've shared with. Go before midnight to keep the days in a row going.</div>
    ${PL.history.length ? `<h3 class="sect">EARLIER PLACES</h3><div class="podh">${PL.history.map((h) => `<button class="btn${h.seen ? " ok" : ""}"${SEE("street", h)}${TT(h.city + ", " + h.country, `${h.day} · ${h.seen ? "seen" : "missed: it still counts as a new place if you look now"}\n\nClick to open it in Street View.`)}>${h.seen ? "✔" : "○"} ${esc(h.city)}<small>${esc(h.day.slice(5))}</small></button>`).join("")}</div>` : ""}</div>`);
}
document.addEventListener("click", (e) => { if (e.target.closest && e.target.closest("[data-pod]") && !e.target.closest("[data-see]")) podOpen(); });

// ------------------------------------------------------------------ passport
let ppQ = "", ppShow = "all", ppSort = "cont";
async function loadPass() { await loadPlaces(); if (view === 13) renderPass(); }
function renderPass() {
  if (!PL) return;
  const live = new Set((S && S.globe && S.globe.cc) || []), by = Object.fromEntries(PL.stamps.map((s) => [s.cc, s])), q = ppQ.trim().toLowerCase();
  const all = PL.countries.map((c) => Object.assign({}, c, { ct: contOf(c.ct), s: by[c.cc] || null })), kmAll = all.reduce((a, c) => a + c.km2, 0) || 1;
  const hit = (c) => !q || [c.n, c.cc, c.ct, c.s && c.s.city, c.s && c.s.region, c.s && c.s.client, c.s && c.s.isp, c.s && c.s.torrent, c.s && c.s.ip].join(" ").toLowerCase().includes(q);
  const seen = (c) => c.s && seenIt(c.s.city, c.cc);
  const F = { all: () => true, got: (c) => c.s, miss: (c) => !c.s, now: (c) => live.has(c.cc), unseen: (c) => c.s && c.s.city && !seen(c) };
  const list = all.filter((c) => hit(c) && F[ppShow](c)), got = all.filter((c) => c.s), conts = new Set(got.map((c) => c.ct).filter((c) => CONT.includes(c)));
  const stamp = (c) => { const h = hash01(c.cc + "stamp"), s = c.s;
    return `<button class="stamp k${Math.floor(h * 3)}${live.has(c.cc) ? " now" : ""}" data-stamp="${c.cc}" style="--ink:${inkOf(c.ct, "stamps")};--rot:${((hash01(c.cc) - .5) * 4).toFixed(1)}deg"><span class="cc">${c.cc}</span><b>${esc(c.n)}</b><span class="ci">${esc(s.city || "somewhere")}</span><span class="dt">${fmtDT(s.t).slice(0, 10)} · #${s.n}</span>${seen(c) ? `<span class="sn" title="You've seen it in Street View">${svIcon(15)}</span>` : ""}</button>`; };
  const miss = (cs) => cs.sort((a, b) => a.n.localeCompare(b.n)).length ? `<div class="ppmiss"><span class="l-d">still to reach (${cs.length}):</span>${cs.map((c) => `<button data-stamp="${c.cc}">${esc(c.n)}</button>`).join("")}</div>` : "";
  let body;
  if (!list.length) body = `<p class="l-d" style="margin-top:18px">${q ? `Nothing in your passport matches "${esc(ppQ)}".` : ppShow === "now" ? "No data is moving right now." : ppShow === "unseen" ? "You've seen every stamped city in Street View." : ppShow === "miss" ? "Nothing left to reach. You've shared with the whole world." : "No stamps yet. You get one the first time you connect with someone in a new country."}</p>`;
  else if (ppSort === "new") { const st = list.filter((c) => c.s).sort((a, b) => b.s.n - a.s.n); body = `<div class="stamps" style="margin-top:14px">${st.map(stamp).join("")}</div>${miss(list.filter((c) => !c.s))}`; }
  else body = CONT.concat("Islands and elsewhere").map((ct) => { const cs = list.filter((c) => c.ct === ct), of = all.filter((c) => c.ct === ct), n = of.filter((c) => c.s).length; if (!cs.length) return "";
    return `<h3 class="sect">${ct.toUpperCase()} <span class="l-d" style="letter-spacing:0;font-weight:400">· ${n} of ${of.length} countries · ${(of.filter((c) => c.s).reduce((a, c) => a + c.km2, 0) / (of.reduce((a, c) => a + c.km2, 0) || 1) * 100).toFixed(0)}% of its land</span></h3><div class="stamps">${cs.filter((c) => c.s).sort((a, b) => a.n.localeCompare(b.n)).map(stamp).join("")}</div>${miss(cs.filter((c) => !c.s))}`; }).join("");
  const chip = (k, t, cur, a) => `<button class="chip${k === cur ? " on" : ""}" data-${a}="${k}">${t}</button>`;
  redraw($("v13"), `<div class="ppcover"><div class="ppem">${svIcon(44)}</div><div class="ppt"><div class="l-d">SEED THE WORLD</div><b>PASSPORT</b><div class="l-d">a stamp for every country you've connected with</div></div>
      <div class="pps"><div><b>${got.length}</b><span>OF ${all.length} COUNTRIES</span></div><div><b>${conts.size}</b><span>OF 6 CONTINENTS</span></div><div><b>${(got.reduce((a, c) => a + c.km2, 0) / kmAll * 100).toFixed(1)}%</b><span>OF ALL LAND, SO FAR</span></div><div><b>${PL.sights.length}</b><span>PLACE${PL.sights.length === 1 ? "" : "S"} SEEN</span></div></div></div>
    <div class="toolbar" style="margin-top:12px"><input id="ppQ" placeholder="search country, city, client, torrent…" value="${esc(ppQ)}" aria-label="Search your passport">${chip("all", "ALL", ppShow, "pps")}${chip("got", "STAMPED", ppShow, "pps")}${chip("miss", "MISSING", ppShow, "pps")}${chip("now", "SHARING NOW", ppShow, "pps")}${chip("unseen", "NOT SEEN YET", ppShow, "pps")}
      <span style="margin-left:auto"></span>${chip("cont", "BY CONTINENT", ppSort, "ppo")}${chip("new", "NEWEST FIRST", ppSort, "ppo")}</div>
    <div class="l-d" style="font-size:11px">Click a stamp to see who stamped it and what the place looks like.</div>${body}`);
}
$("v13").addEventListener("input", (e) => { if (e.target.id === "ppQ") { ppQ = e.target.value; renderPass(); } });
$("v13").addEventListener("click", (e) => {
  const a = e.target.closest("[data-pps]"); if (a) { ppShow = a.dataset.pps; return setTimeout(renderPass); }
  const o = e.target.closest("[data-ppo]"); if (o) { ppSort = o.dataset.ppo; return setTimeout(renderPass); }
});
document.addEventListener("click", (e) => { const s = e.target.closest && e.target.closest("[data-stamp]"); if (s) stampOpen(s.dataset.stamp); });
function stampOpen(cc) {
  if (!PL) return loadPlaces().then(() => PL && stampOpen(cc));
  const c = PL.countries.find((x) => x.cc === cc), s = PL.stamps.find((x) => x.cc === cc); if (!c) return;
  const here = ((S && S.peers) || []).filter((p) => p.cc === cc), now = ((S && S.globe && S.globe.cc) || []).includes(cc), row = (k, v) => v ? `<div>${k}</div><div>${v}</div>` : "";
  openBox(`<div class="mhead"><div class="ppcc" style="--ink:${inkOf(contOf(c.ct), "win")}">${cc}</div><div><div class="l-d" style="font-size:10.5px;letter-spacing:2px">${esc(contOf(c.ct).toUpperCase())} · ${s ? "PASSPORT STAMP #" + s.n : "NOT IN YOUR PASSPORT YET"}</div><div class="rank-n" style="font-size:24px">${esc(c.n)}</div>
      <div class="l-d">${now ? `<span class="l-g">◉ sharing right now</span> · ` : ""}${here.length ? `${here.length} peer${here.length === 1 ? "" : "s"} connected` : "nobody connected right now"}</div></div></div>
    ${s ? `<div class="kv" style="margin-bottom:12px">${row("stamped", fmtDT(s.t))}${row("first connection", `<span class="l-ip" data-conn-ip="${esc(s.ip)}">${esc(s.ip)}</span>`)}${row("in", esc([s.city, s.region !== s.city ? s.region : ""].filter(Boolean).join(", ")))}${row("distance", s.dist != null ? km(s.dist) : "")}${row("client", esc(s.client || ""))}${row("network", esc(s.isp || ""))}${row("torrent", esc(s.torrent || ""))}</div>`
      : `<p class="l-d">You get this stamp the first time you connect with someone in ${esc(c.n)}.</p>`}
    ${s && s.city && s.lat != null ? `${svButtons(Object.assign({ country: c.n }, s))}<div class="svnote">Shows the area, not anyone's home: an IP address only points to a city.${seenIt(s.city, cc) ? ` <span class="l-g">✔ You've seen ${esc(s.city)}.</span>` : ""}</div>` : ""}
    <div class="svrow"><button class="btn" data-flycc="${cc}">◎ SHOW ON THE GLOBE</button><button class="btn"${SEE("country", { lat: c.lat, lon: c.lon, cc })}>🛰 THE WHOLE COUNTRY FROM ABOVE</button></div>
    ${here.length ? `<h3 class="sect">CONNECTED NOW</h3>${here.slice(0, 10).map((p) => `<div style="font-size:12px;margin:3px 0"><span class="l-ip" data-peer="${esc(p.h)}|${esc(p.k)}">${esc(p.ip)}</span> ${esc(p.city || "")} <span class="l-d">${esc(p.cl)} · ${esc(p.isp || "")}</span> ${p.dl ? `<span class="dn">↓ ${fmtR(p.dl)}</span>` : ""} ${p.ul ? `<span class="up">↑ ${fmtR(p.ul)}</span>` : ""}</div>`).join("")}` : ""}`);
}
document.addEventListener("click", (e) => { const p = e.target.closest && e.target.closest("[data-peer]"); if (p) { const i = p.dataset.peer.indexOf("|"); closeModal(); openPeer(p.dataset.peer.slice(0, i), p.dataset.peer.slice(i + 1)); } });

// ------------------------------------------------------------------ search: everything in the app from one box ( / or Ctrl+K )
const TABS = [["World", 0, "globe map radar swarm home"], ["Peers", 5, "connections list ip"], ["Security", 6, "privacy safe"], ["Guard", 9, "peer guard threat"], ["Torrents", 10, "health stall downloads"], ["Automate", 11, "automation"],
  ["Achievements", 7, "rank trophies"], ["Stats", 8, "nerds numbers statistics"], ["Settings", 12, "options preferences configuration"], ["Passport", 13, "countries regions stamps unlocked"]];
// section name, view, heading text to jump to, extra words people might type
const SECTIONS = [["Rules", 9, "RULES", "auto ban rule new"], ["Ban list", 9, "BAN LIST", "banned unban ip blocked import export"], ["Highest threat scores", 9, "HIGHEST THREAT", "suspicious dangerous"], ["Blocklists", 9, "BLOCKLISTS", "ipfilter ranges"], ["Crawler list", 9, "CRAWLER LIST", "asn networks monitoring"], ["Guard activity", 9, "GUARD ACTIVITY", "log"],
  ["Kill switch", 6, "KILL SWITCH", "arm vpn drop stop"], ["Public IP and leaks", 6, "PUBLIC IP", "vpn address exposed"], ["Leak test", 6, "LEAK TEST", "vpn dns ipv6 check"], ["Port check", 6, "PORT CHECK", "firewall listening open"], ["Tracker privacy", 6, "TRACKER PRIVACY", "passkey http"], ["Who can see you", 6, "WHO CAN SEE YOU", "exposure visible"],
  ["Encryption", 6, "ENCRYPTION", "plaintext rc4"], ["Security checkup", 6, "CHECKUP", "audit score grade posture"], ["Security timeline", 6, "TIMELINE", "events history"], ["Watchers", 6, "WATCHERS", "monitoring spies"], ["Leech clients", 6, "LEECH CLIENTS", "xunlei flagged autoban"], ["Ban history", 6, "BAN HISTORY", "banned"],
  ["Duplicate torrents", 10, "DUPLICATES", "same twice"], ["Smart seeding", 11, "SMART SEEDING", "ratio stop rare"], ["Private trackers", 11, "PRIVATE TRACKERS", "hit and run ratio"], ["Speed scheduler", 11, "SPEED SCHEDULER", "slow mode limits hours"], ["Game mode", 11, "GAME MODE", "slow down programs"], ["Disk guard", 11, "DISK GUARD", "free space full"],
  ["Auto-move", 11, "AUTO-MOVE", "finished folder"], ["Watch folder", 11, "WATCH FOLDER", "magnet add"], ["RSS downloader", 11, "RSS AUTO", "feeds"], ["Automation log", 11, "AUTOMATION LOG", "history"],
  ["Weekly challenges", 7, "WEEKLY CHALLENGES", "quests points", "all"], ["Seeder card", 7, "WEEKLY CHALLENGES", "share image picture", "all"], ["All achievements", 7, "", "trophies tiers progress next", "all"], ["Latest 10 achievements", 7, "", "recent new last", "latest"], ["Received achievements", 7, "", "unlocked earned history list order all got", "got"],
  ["History", 8, "HISTORY", "days daily upload"], ["Weekly report", 8, "WEEKLY REPORT", "summary"], ["Lifetime by torrent", 8, "LIFETIME BY TORRENT", "ratio total"], ["Connection mix", 8, "CONNECTION MIX", "tcp utp ipv6"], ["Clients", 8, "CLIENTS", "programs versions"], ["Networks", 8, "NETWORKS", "isp asn provider"], ["Operating systems", 8, "OS FINGERPRINT", "windows linux mac"],
  ["Ping distribution", 8, "PING DISTRIBUTION", "latency"], ["Distance from you", 8, "DISTANCE FROM YOU", "far km"], ["Throughput", 8, "THROUGHPUT", "speed traffic chart"], ["qBittorrent internals", 8, "qBITTORRENT", "version dht cache"],
  ["Updates", 12, "UPDATES", "new version upgrade check download release"], ["Boot guard", 6, "KILL SWITCH", "arm at startup reboot automatic"], ["Theme", 12, "THEME", "amber ice synthwave mono netrunner colour color dark"], ["Sound", 12, "SOUND", "volume mute chime"], ["Phone alerts", 12, "PHONE ALERTS", "ntfy discord telegram notification"], ["qBittorrent connection", 12, "QBITTORRENT CONNECTION", "setup wizard login password web ui"], ["Customize", 12, "CUSTOMIZE", "colour color font size look appearance style"]];
const VNAME = Object.fromEntries(TABS.map(([n, v]) => [v, n]));
/** Open a view and scroll to a section by its heading. It may still be loading, so keep trying for a few seconds. */
function jump(v, head, tries = 0) {
  if (!tries) { closeModal(); closeDrawer(); setView(v || wmode); }
  if (!head) return;
  if (view !== v || tries > 50) return;
  const h = [...$("v" + v).querySelectorAll("h3, h4")].find((x) => x.textContent.replace(/^[◆\s]+/, "").toUpperCase().startsWith(head.toUpperCase()));
  if (!h) return setTimeout(() => jump(v, head, tries + 1), 100);
  const box = h.closest(".card, .np") || h, go = () => { box.scrollIntoView({ block: h === box || box.offsetHeight > innerHeight * .7 ? "start" : "center" }); };
  go(); box.classList.add("found");
  if (tries >= 0) setTimeout(() => { const again = view === v && !box.isConnected; if (again) jump(v, head, -100); else if (view === v) go(); }, 700);   // late cards above it can push it down
}
let gsList = [], gsAt = 0, gsT = 0;
const gsBan = (q) => { gBanQ = q; jump(9, "BAN LIST"); renderGuard(); findBans(); };
async function gsLoad() {   // things the dashboard hasn't fetched yet
  if (Date.now() - gsT < 15000) return; gsT = Date.now();
  const [g, all] = await Promise.all([pget("guard"), pget("bans"), PL ? 0 : loadPlaces(), (async () => { if (!achData) try { achData = await (await fetch("/api/achievements", { cache: "no-store" })).json(); } catch (e) {} })()]);
  if (all && all.bans) PX.bans = all.bans;
  if (g && !g.error) PX.guard = PX.guard && view === 9 ? PX.guard : g; if ($("gs").classList.contains("on")) gsDraw();
}
function gsFind(q) {
  const words = q.toLowerCase().split(/\s+/).filter(Boolean), groups = [];
  const score = (t, more) => { const a = t.toLowerCase(), b = a + " " + String(more || "").toLowerCase(); if (!words.every((w) => b.includes(w))) return 0;
    const f = words.join(" "); return a === f ? 100 : a.startsWith(f) ? 80 : a.includes(" " + f) ? 60 : a.includes(f) ? 40 : words.every((w) => a.includes(w)) ? 30 : words.some((w) => (" " + b).includes(" " + w)) ? 12 : 6; };
  const group = (name, items, max, all) => { const r = items.map((x) => Object.assign(x, { s: score(x.t, x.k) + (x.up || 0) })).filter((x) => x.s > (x.up || 0)).sort((a, b) => b.s - a.s); if (!r.length) return;
    groups.push({ name, top: r[0].s, items: r.slice(0, max).concat(r.length > max && all ? [{ t: `see all ${r.length}`, d: "", go: () => all(q), more: 1 }] : []) }); };
  group("GO TO", TABS.map(([n, v, k]) => ({ t: n, d: "tab", k, up: 3, go: () => jump(v) }))
    .concat(SECTIONS.map(([n, v, h, k, tab]) => ({ t: n, d: VNAME[v], k: k + " " + VNAME[v], go: () => { if (tab) { achTab = tab; achQ = ""; } jump(v, h); if (tab && achData) renderAch(); } }))), 7);
  group("CUSTOMIZE", [["all", "Everything", "accent text background"], ["globe", "Globe", "ocean land borders arcs scanlines lines grid stars"]].concat(LK_PARTS.filter((p) => !p.hidden).map((p) => [p.id, p.n, ""]))
    .map(([id, n, k]) => ({ t: "Look of: " + n, d: "Settings", k: k + " customize colour color size font look", go: () => { lkSel = id; jump(12, "CUSTOMIZE"); lkDraw(); } })), 4);
  if (achData) group("ACHIEVEMENTS", achData.families.map((f) => ({ t: f.name, d: f.got ? `${f.tiers[f.got - 1].name} · ${f.got} / ${f.tiers.length}` : "not yet", k: f.cat + " " + f.how + " " + f.tiers.map((t) => t.desc).join(" ") + " achievement", go: () => openAch(f.id) })), 5, (x) => { achTab = "all"; achQ = x; achCat = "ALL"; achShow = "all"; jump(7); if (achData) renderAch(); });
  if (PL) { const st = Object.fromEntries(PL.stamps.map((s) => [s.cc, s])); group("COUNTRIES", PL.countries.map((c) => ({ t: c.n, d: (aggAll[c.cc] ? aggAll[c.cc] + " connected · " : "") + (st[c.cc] ? "stamp #" + st[c.cc].n : "no stamp yet"), k: c.cc + " " + (c.ct || "") + " " + ((st[c.cc] || {}).city || "") + " country", go: () => stampOpen(c.cc) })), 5, (x) => { ppQ = x; ppShow = "all"; jump(13); renderPass(); }); }
  if (S) { group("PEERS", S.peers.map((p) => ({ t: `${p.ip}:${p.port}`, d: [p.city, p.co || p.cc].filter(Boolean).join(", ") + " · " + p.cl, k: [p.host, p.city, p.co, p.cc, p.isp, p.asn, p.cl, "peer"].join(" "), go: () => openPeer(p.h, p.k) })), 5, (x) => { jump(5); pSearch = x.toLowerCase(); $("pSearch").value = x; renderPeersView(); });
    group("TORRENTS", S.torrents.map((t) => ({ t: t.name, d: `${donePc(t.pg)}% · ${t.peers} peers`, k: "torrent " + (t.state || ""), go: () => { tOpen.add(t.h); jump(10); const w = (n) => { const c = document.querySelector(`#v10 [data-th="${CSS.escape(t.h)}"]`); if (c) { c.scrollIntoView({ block: "center" }); c.classList.add("found"); if (!tPieces[t.h]) loadPieces(t.h); } else if (n) setTimeout(() => w(n - 1), 100); }; w(40); } })), 5); }
  if (PX.guard) { group("BANNED", (PX.bans || PX.guard.bans).map((b) => ({ t: b.ip, d: b.reason || "", k: [b.cl, b.cc, b.isp, b.note, b.src, "ban banned"].join(" "), go: () => gsBan(b.ip) })), 4, gsBan);
    group("YOUR RULES", PX.guard.rules.map((r) => ({ t: r.name, d: r.on ? "on" : "off", k: "rule guard ban", go: () => jump(9, "RULES") })), 4); }
  group("DO", [["Place of the day", "see today's place street view", podOpen], ["Show or hide the terminal", "log live wire", toggleTerm], ["Show or hide the side panel", "rail world", toggleRail],
    [achMute ? "Turn achievement pop-ups on" : "Turn achievement pop-ups off", "bell mute sound notifications", () => $("bellBtn").click()], ["Reset the whole look", "customize colours font size original default", () => { if (confirm("Put every colour, size, font and the theme back to the original?")) lkReset(); }], ["Show every peer again", "clear focus filter", () => dropFX()], ["Look for a new version", "update updates upgrade check version download release", () => { jump(12, "UPDATES"); updDo("check"); }]]
    .map(([t, k, go]) => ({ t, k, d: "", go })), 3);
  return groups.sort((a, b) => b.top - a.top);
}
function gsDraw() {
  const q = $("gsIn").value.trim(), box = $("gsRes");
  let g = q ? gsFind(q) : [{ name: "JUMP TO", items: ["Kill switch", "Leak test", "Rules", "Ban list", "Updates", "Passport", "Latest 10 achievements", "Customize"].map((n) => gsFind(n)[0].items[0]) }];
  gsList = g.flatMap((x) => x.items); gsAt = Math.min(gsAt, Math.max(0, gsList.length - 1));
  let i = -1;
  box.innerHTML = gsList.length ? g.map((x) => `<div class="gsg">${x.name}</div>${x.items.map((it) => { i++; return `<div class="gsi${i === gsAt ? " on" : ""}${it.more ? " more" : ""}" role="option" aria-selected="${i === gsAt}" data-gi="${i}"><b>${esc(it.t)}</b><span>${esc(it.d || "")}</span></div>`; }).join("")}`).join("")
    : `<div class="gsn">Nothing found for "${esc(q)}". Try a section, an achievement, a country, an IP address or a torrent.</div>`;
  box.insertAdjacentHTML("beforeend", `<div class="gsf">↑ ↓ to move · Enter to open · Esc to close</div>`);
  box.classList.add("on"); $("gs").classList.add("on"); dropAt(box, $("gs"));
}
function gsClose() { $("gsRes").classList.remove("on"); $("gs").classList.remove("on"); $("gsIn").value = ""; gsAt = 0; $("gsIn").blur(); }
function gsGo(i) { const it = gsList[i]; if (!it) return; gsClose(); it.go(); }
$("gsIn").addEventListener("focus", () => { gsAt = 0; gsDraw(); gsLoad(); });
$("gsIn").addEventListener("input", () => { gsAt = 0; gsDraw(); });
$("gsIn").addEventListener("keydown", (e) => {
  if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); if (gsList.length) gsAt = (gsAt + (e.key === "ArrowDown" ? 1 : gsList.length - 1)) % gsList.length; gsDraw(); const o = document.querySelector(".gsi.on"); if (o) o.scrollIntoView({ block: "nearest" }); }
  else if (e.key === "Enter") { e.preventDefault(); gsGo(gsAt); } else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); gsClose(); }
});
$("gsRes").addEventListener("mousedown", (e) => { e.preventDefault(); const it = e.target.closest("[data-gi]"); if (it) gsGo(+it.dataset.gi); });
document.addEventListener("mousedown", (e) => { if ($("gs").classList.contains("on") && !e.target.closest("#gs, #gsRes")) gsClose(); });
document.addEventListener("keydown", (e) => {
  const typing = /INPUT|SELECT|TEXTAREA/.test(e.target.tagName);
  if (e.key === "/" && !typing && !e.ctrlKey && !e.altKey && !e.metaKey || (e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && e.key.toLowerCase() === "k") { e.preventDefault(); $("gsIn").focus(); $("gsIn").select(); }
});

loadPlaces().then(() => { if (view === 13) renderPass(); }); setInterval(loadPlaces, 60000);
if (view === 13) plusView(13);   // the view was chosen before this file loaded

// ------------------------------------------------------------------ keep everything in reach, at any window and text size
/** Put a drop-down under its button, inside the window */
function dropAt(box, btn) {
  const z = box.currentCSSZoom || 1, put = (x, y) => { box.style.left = x + "px"; box.style.top = y + "px"; };
  put(0, 0); box.style.maxHeight = "";
  const o = box.getBoundingClientRect(), b = btn.getBoundingClientRect(), x = Math.max(8, Math.min(b.left, innerWidth - o.width - 8)), y = b.bottom + 4;
  put((x - o.left) / z, (y - o.top) / z); box.style.maxHeight = Math.max(120, innerHeight - y - 12) / z + "px";
}
/** Add the classes one by one until it fits */
function fitSteps(el, cls, over) { el.classList.remove(...cls); for (const c of cls) { if (!over()) return; el.classList.add(c); } }
function fitAll() {
  const hd = document.querySelector("header"), nav = $("tabs"), wm = $("wmodes"), lg = $("legend");
  fitSteps(hd, ["h1", "h2", "h3", "h4", "h5", "h6"], () => $("ksPill").getBoundingClientRect().right > hd.getBoundingClientRect().right - 8);
  const hint = $("keyHint");      // a few letters of it help nobody: all or most of the text, or none
  fitSteps(nav, ["t1", "t2", "t3", "t4"], () => nav.scrollWidth > nav.clientWidth + 1 || $("railBtn").getBoundingClientRect().right > nav.getBoundingClientRect().right + 1
    || hint.offsetParent && hint.clientWidth < Math.min(240, hint.scrollWidth));
  if (view > 4) return;
  fitSteps(wm, ["m1"], () => wm.offsetHeight > wm.firstElementChild.getBoundingClientRect().height * 1.9);
  const v = $("view").getBoundingClientRect(), gm = $("gmeter"), right = $("rail").offsetWidth ? $("rail").getBoundingClientRect().left : v.right;
  gm.style.maxWidth = Math.max(120, right - v.left - 40) / (gm.currentCSSZoom || 1) + "px";
  const m = gm.getBoundingClientRect(), room = right - Math.max(m.right, v.left) - 28;
  lg.style.maxWidth = Math.max(0, room) + "px";
  fitSteps(lg, ["l1", "l2"], () => room < 200 || lg.offsetHeight > 66 * (GS.label || 1));
}
let fitQ = 0;
function fitSoon() { if (!fitQ) fitQ = requestAnimationFrame(() => { fitQ = 0; fitAll(); }); }
window.fitSoon = fitSoon;
{ const ro = new ResizeObserver(fitSoon); for (const e of [$("top"), $("view"), $("rail"), $("gmeter"), $("ksPill"), $("pill"), document.querySelector(".hstats"), document.querySelector(".brand")]) ro.observe(e); }
$("tabs").addEventListener("wheel", (e) => { const n = $("tabs"); if (n.scrollWidth > n.clientWidth && !e.deltaX) n.scrollLeft += e.deltaY; }, { passive: true });
fitSoon();
