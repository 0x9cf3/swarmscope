// Plus: Guard, Torrents, Automate and Settings tabs, privacy checks on Security, weekly challenges,
// and history. Loaded after the main script and uses its helpers ($, esc, fmtB, setView, openPeer…).
"use strict";
const PX = { guard: null, privacy: null, torrents: null, automate: null, insight: null, settings: null };
let pxTimer = null, gEdit = null, gBanQ = "", tOpen = new Set(), tPieces = {}, rssEdit = null;

async function pget(part, extra = "") {
  try { const r = await fetch(`/api/plus?part=${part}${extra}`, { cache: "no-store" }); return await r.json(); } catch (e) { return null; }
}
async function ppost(d) {
  try {
    const r = await fetch("/api/plus", { method: "POST", headers: { "Content-Type": "application/json", "X-SwarmScope": "1" }, body: JSON.stringify(d) });
    return await r.json();
  } catch (e) { return { error: "Seed the World didn't answer" }; }
}
function pnote(title, msg) { toast({ k: "note", t: Date.now() / 1000, title, msg }); }
const blank = (...ids) => ids.forEach((i) => { if ($(i)) $(i).value = ""; });      // what was typed has been used
const editing = (el) => { const a = document.activeElement; return a && el.contains(a) && /INPUT|TEXTAREA|SELECT/.test(a.tagName); };
const sw = (id, on, title, desc) => `<div class="toggle${on ? " on" : ""}" data-sw="${id}"><span class="sw"></span><span class="tx"><b>${title}</b>${desc ? `<div>${desc}</div>` : ""}</span></div>`;
const ago = (t) => { if (!t) return "—"; const d = Date.now() / 1000 - t; return d < 60 ? "just now" : d < 3600 ? Math.floor(d / 60) + " min ago" : d < 86400 ? Math.floor(d / 3600) + " h ago" : Math.floor(d / 86400) + " d ago"; };
const left = (t) => { const d = t - Date.now() / 1000; return d <= 0 ? "now" : d < 3600 ? Math.ceil(d / 60) + " min" : d < 86400 ? (d / 3600).toFixed(1) + " h" : (d / 86400).toFixed(1) + " d"; };
const ST = { pass: "✔ PASS", warn: "! WARN", fail: "✖ FAIL", info: "i INFO" };
const tsBadge = (s) => `<span class="tsb ${s >= 60 ? "hi" : s >= 30 ? "md" : "lo"}">${s}</span>`;
const DUR = [[0, "forever"], [3600, "1 hour"], [86400, "1 day"], [7 * 86400, "7 days"], [30 * 86400, "30 days"]];
const addrs = (n) => `${fmtN(n || 0)} address${n === 1 ? "" : "es"}`;
const durName = (s) => (DUR.find((d) => d[0] === s) || [0, s ? fmtDur(s) : "forever"])[1];

// ------------------------------------------------------------------ view routing and polling
function plusView(v) {
  clearInterval(pxTimer); pxTimer = null;
  const job = { 6: loadPriv, 7: loadChal, 8: loadIns, 9: loadGuard, 10: loadTor, 11: loadAuto, 12: loadSettings, 13: window.loadPass }[v];
  if (!job) return;
  job(); pxTimer = setInterval(job, v === 8 || v === 12 ? 8000 : 3000);
}

// ------------------------------------------------------------------ GUARD
async function loadGuard() { const d = await pget("guard", "&q=" + encodeURIComponent(gBanQ)); await calm(); if (!d || d.error || view !== 9) return; PX.guard = d; if (editing($("v9")) || inUse($("v9"))) return; if (gEdit) readRule(); renderGuard(); }
const COND_TXT = (c, F) => { const t = F[c.f] || c.f; return ["score", "idle", "pg", "client", "isp", "country", "port"].includes(c.f) ? `${t} ${esc(c.v)}` : t; };
function renderGuard() {
  const d = PX.guard, el = $("v9"), F = d.fields;
  const TAGS = [["watcher", "WATCHERS", "Sits at 0% on a hosting network and never trades data."], ["blocklist", "BLOCKLISTED", "Inside a range from one of your blocklists."],
    ["fake", "FAKE CLIENTS", "Says it's one client, but its peer ID belongs to another. Monitoring tools and cheaters do this."],
    ["liar", "FAKE SEEDS", "Claims to have 100% (or its progress went backwards) while still downloading from you."],
    ["leech", "LEECH CLIENTS", "Offline-downloader clients that rarely upload."], ["crawler", "CRAWLER LIST", "Its network is on your crawler list."]];
  const rules = (gEdit ? d.rules.map((r) => r.id === gEdit.id ? Object.assign({}, r, gEdit) : r).concat(d.rules.some((r) => r.id === gEdit.id) ? [] : [gEdit]) : d.rules);
  const ruleRow = (r) => {
    if (gEdit && gEdit.id === r.id) return `<div class="rule edit"><div class="rrow"><input id="rName" value="${esc(gEdit.name)}" placeholder="Rule name">
        <select id="rDur">${DUR.map(([s, t]) => `<option value="${s}"${s === gEdit.dur ? " selected" : ""}>ban ${t}</option>`).join("")}</select></div>
      ${gEdit.all.map((c, i) => `<div class="rrow"><span class="l-d">${i ? "AND" : "IF"}</span><select data-ci="${i}" class="rF">${Object.entries(F).map(([k, t]) => `<option value="${k}"${k === c.f ? " selected" : ""}>${t}</option>`).join("")}</select>
        ${["score", "idle", "pg", "client", "isp", "country", "port"].includes(c.f) ? `<input data-ci="${i}" class="rV" value="${esc(c.v == null ? "" : c.v)}" placeholder="${{ score: "80", idle: "10", pg: "0", client: "Xunlei", isp: "Hosting", country: "CN, RU", port: "6881" }[c.f]}">` : ""}
        <button class="btn" data-rdel="${i}" title="Remove this condition">✕</button></div>`).join("")}
      <div class="rrow"><button class="btn" data-radd>+ condition</button><span style="margin-left:auto"></span><button class="btn" data-rcancel>CANCEL</button>
        ${d.rules.some((x) => x.id === gEdit.id) ? `<button class="btn red" data-rremove>DELETE RULE</button>` : ""}<button class="btn yel" data-rsave>SAVE</button></div></div>`;
    return `<div class="rule${r.on ? " on" : ""}"><div class="rrow">${sw("rule:" + r.id, r.on, esc(r.name), "")}
      <span class="l-d" style="margin-left:auto">${r.now ? `<b class="l-p">${r.now}</b> match now` : "0 match now"} · ${r.hits || 0} banned</span><button class="btn" data-redit="${esc(r.id)}">EDIT</button></div>
      <div class="rconds">${r.all.map((c) => `<span class="xrc">${COND_TXT(c, F)}</span>`).join('<span class="l-d">and</span>')}<span class="l-d">→ ban ${durName(r.dur)}</span></div>
      ${r.sample && r.sample.length ? `<div class="l-d" style="font-size:11px;margin-top:3px">e.g. ${r.sample.map((p) => `${esc(p.ip)} (${esc(p.cl)}, ${esc(p.cc)}, score ${p.s})`).join(" · ")}</div>` : ""}</div>`;
  };
  const q = gBanQ.toLowerCase();
  const bans = d.bans.filter((b) => !q.trim() || [b.ip, b.reason, b.cl, b.cc, b.isp, b.note, b.src].join(" ").toLowerCase().includes(q.trim())), nb = d.q === gBanQ ? d.nmatch : bans.length;
  put(el, `<h3 class="sect" style="margin-top:0">PEER GUARD // score, rule and ban</h3><p class="sd">Every connected peer gets a threat score from 0 to 100. Rules ban the ones you choose, automatically. Hover a number for what it counts.</p>
  <div class="gstrip">${["0–19", "20–39", "40–59", "60–79", "80–100"].map((t, i) => `<div class="gs s${i}${d.dist[i] ? "" : " zero"}"${TT("Threat score " + t, i ? "Peers in this score band right now." : "Peers with nothing suspicious about them.")}><b>${d.dist[i]}</b><span>SCORE ${t}</span></div>`).reverse().join("")}</div>
  <div class="gtags">${TAGS.map(([k, t, desc]) => `<div class="gt${d.tags[k] ? " hot" : ""}"${TT(t, desc)}><b>${d.tags[k] || 0}</b><span>${t}</span></div>`).join("")}</div>
  <div class="glay"><div>
  <div class="card"><h4>◆ RULES<span class="r"><button class="btn yel" data-rnew>+ NEW RULE</button></span></h4>
    <p class="sub">Checked every 5 seconds against every connected peer. A peer that matches all of a rule's conditions is banned in qBittorrent. Rules never touch peers on your local network.</p>
    ${rules.map(ruleRow).join("") || `<div class="l-d">No rules yet.</div>`}</div>
  <div class="card"><h4>◆ BAN LIST<span class="r"><span class="l-d">${d.nbans} banned</span></span></h4>
    <p class="sub">Everyone Seed the World banned, why, and until when. Temporary bans lift themselves. Notes are yours.</p>
    <div class="toolbar"><input id="gBanQ" placeholder="search ip, reason, client, note…" value="${esc(gBanQ)}"><button class="btn" data-gexport>⤓ EXPORT</button>
      ${bans.length ? `<button class="btn red" data-gunall>UNBAN ${q.trim() ? "THESE " : "ALL "}${fmtN(nb)}</button>` : ""}</div>
    <div class="twrap" style="max-height:420px"><table class="pt"><thead><tr><th>IP</th><th>WHEN</th><th>UNTIL</th><th>WHY</th><th>BY</th><th>CLIENT</th><th>NOTE</th><th></th></tr></thead><tbody>
    ${bans.map((b) => `<tr><td class="l-ip">${esc(b.ip)}</td><td class="l-d">${ago(b.t)}</td><td>${b.until ? `<span class="l-y">${left(b.until)}</span>` : "<span class='l-d'>forever</span>"}</td>
      <td>${esc(b.reason || "")}${b.score ? ` ${tsBadge(b.score)}` : ""}</td><td class="l-d">${esc(b.src || "")}</td><td>${esc(b.cl || "")} <span class="l-d">${esc(b.cc || "")}</span></td>
      <td><input class="bnote" data-ip="${esc(b.ip)}" value="${esc(b.note || "")}" placeholder="add a note"></td><td><button class="btn" data-gunban="${esc(b.ip)}">UNBAN</button></td></tr>`).join("") || `<tr><td colspan="8" class="l-d">${d.nbans ? "No ban matches that." : "Nobody banned yet."}</td></tr>`}${nb > bans.length ? `<tr><td colspan="8" class="l-d">… and ${fmtN(nb - bans.length)} older ones: search to find them. Export has them all.</td></tr>` : ""}
    </tbody></table></div>
    <details style="margin-top:10px"><summary class="l-c" style="cursor:pointer">Import addresses to ban</summary>
      <textarea id="gImport" data-keep rows="4" placeholder="One IP per line (or separated by commas)"></textarea><div class="toolbar" style="margin-top:6px"><input id="gImportNote" data-keep placeholder="note, e.g. 'from my old list'"><button class="btn red" data-gimport>BAN THESE</button></div></details></div>
  <div class="card"><h4>◆ BLOCKLISTS<span class="r l-d">${fmtN(d.bl_ranges)} ranges · ${d.bl_now} connected now</span></h4>
    <p class="sub">Lists of address ranges known for monitoring or abuse. Peers inside one get +50 on their threat score. Plain text, P2P, DAT or .gz lists work, refreshed daily.</p>
    ${d.bl.subs.map((s, i) => `<div class="blrow">${sw("bl:" + i, s.on, esc(s.name || s.url), `${s.n != null ? fmtN(s.n) + " ranges" : "not loaded yet"}${s.t ? " · updated " + ago(s.t) : ""}${s.err ? ` · <span class="l-p">${esc(s.err)}</span>` : ""}`)}<button class="btn" data-bldel="${i}">✕</button></div>`).join("") || `<div class="l-d" style="font-size:11.5px">No blocklists yet.</div>`}
    <div class="toolbar" style="margin-top:8px"><input id="blUrl" data-keep placeholder="https://… list address" style="flex:1;min-width:0"><input id="blName" data-keep placeholder="name" style="width:110px"><button class="btn yel" data-bladd>ADD</button></div>
    ${sw("blauto", d.bl.auto_ban, "Ban blocklisted peers automatically", "Otherwise they only get a higher threat score.")}</div>
  <div class="card"><h4>◆ CRAWLER LIST<span class="r l-d">${d.crawl.asns.length} networks</span></h4>
    <p class="sub">Networks (AS numbers) you don't trust. Peers on them get +30. With learning on, banning a watcher on a hosting network adds that network here. Remove anything that catches real seedboxes.</p>
    <div class="asns">${d.crawl.asns.map((a) => `<span class="xrc">${esc(a)} <button data-asdel="${esc(a)}" title="Remove">✕</button></span>`).join("") || `<span class="l-d" style="font-size:11.5px">Empty.</span>`}</div>
    <div class="toolbar" style="margin-top:8px"><input id="asIn" data-keep placeholder="AS12345" style="width:140px"><button class="btn" data-asadd>ADD</button></div>
    ${sw("aslearn", d.crawl.learn, "Learn from banned watchers", "")}</div>
  </div><div>
  <div class="card"><h4>◆ HIGHEST THREAT SCORES RIGHT NOW<span class="r l-d">${d.n} peers checked</span></h4>
    ${d.top.map((p) => `<div class="xthreat"><div>${tsBadge(p.ts)} <span class="l-ip" data-h="${esc(p.h)}" data-k="${esc(p.k)}">${esc(p.ip)}:${p.port}</span> <span class="l-w">${esc(p.cl)}</span> <span class="l-d">${esc(p.cc)} · ${esc(p.isp || "")}</span>
      <div style="font-size:11px">${p.why.map((w) => `<div class="l-y">• ${esc(w)}</div>`).join("")}</div></div><div><button class="btn red" data-gban="${esc(p.h)}|${esc(p.k)}">BAN</button></div></div>`).join("") || `<div class="l-g">✔ Nobody connected scores above 0.</div>`}</div>
  <div class="card"><h4>◆ GUARD ACTIVITY</h4>${(d.log || []).map((x) => `<div style="font-size:11.5px;margin:2px 0"><span class="l-t">${fmtT(x.t)}</span> ${esc(x.msg)}</div>`).join("") || `<div class="l-d" style="font-size:11.5px">Nothing yet.</div>`}</div>
  </div></div>`);
}
$("v9").addEventListener("click", async (e) => {
  const d = PX.guard; if (!d) return;
  const t = e.target, at = (a) => t.closest(`[${a}]`);
  const ip = t.closest(".l-ip[data-k]"); if (ip) return openPeer(ip.dataset.h, ip.dataset.k);
  const s = at("data-sw");
  if (s) {
    const id = s.dataset.sw;
    if (id.startsWith("rule:")) { const rules = d.rules.map((r) => r.id === id.slice(5) ? Object.assign({}, r, { on: !r.on }) : r); await saveRules(rules); }
    else if (id.startsWith("bl:")) { d.bl.subs = d.bl.subs.map((x, i) => i === +id.slice(3) ? Object.assign({}, x, { on: !x.on }) : x); await ppost({ action: "bl", subs: d.bl.subs, auto_ban: d.bl.auto_ban }); }
    else if (id === "blauto") { d.bl.auto_ban = !d.bl.auto_ban; await ppost({ action: "bl", subs: d.bl.subs, auto_ban: d.bl.auto_ban }); }
    else if (id === "aslearn") { d.crawl.learn = !d.crawl.learn; await ppost({ action: "crawl", asns: d.crawl.asns, learn: d.crawl.learn }); }
    return loadGuard();
  }
  if (at("data-rnew")) { gEdit = { id: "r" + Date.now().toString(36), name: "My rule", on: true, all: [{ f: "score", v: 70 }], dur: 86400 }; return renderGuard(); }
  const ed = at("data-redit"); if (ed) { const r = d.rules.find((x) => x.id === ed.dataset.redit); gEdit = JSON.parse(JSON.stringify(r)); return renderGuard(); }
  if (gEdit) {
    readRule();
    if (at("data-radd")) { gEdit.all.push({ f: "dc" }); return renderGuard(); }
    const rd = at("data-rdel"); if (rd) { gEdit.all.splice(+rd.dataset.rdel, 1); return renderGuard(); }
    if (at("data-rcancel")) { gEdit = null; return renderGuard(); }
    if (at("data-rremove")) { if (!confirm(`Delete the rule "${gEdit.name}"?`)) return; const rules = d.rules.filter((r) => r.id !== gEdit.id); gEdit = null; await saveRules(rules); return loadGuard(); }
    if (at("data-rsave")) {
      if (!gEdit.all.length) return pnote("RULE", "Add at least one condition.");
      const rules = d.rules.some((r) => r.id === gEdit.id) ? d.rules.map((r) => r.id === gEdit.id ? gEdit : r) : d.rules.concat([gEdit]);
      gEdit = null; await saveRules(rules); pnote("RULE SAVED", "It runs every 5 seconds while it's switched on."); return loadGuard();
    }
  }
  const gb = at("data-gban"); if (gb) { const [h, k] = gb.dataset.gban.split("|"); const r = await ppost({ action: "ban", peers: [[h, k]] }); pnote("PEER GUARD", r.banned ? "Banned." : r.error || "Couldn't ban that peer: qBittorrent didn't take it."); return loadGuard(); }
  const ub = at("data-gunban"); if (ub) { const r = await ppost({ action: "unban", ips: [ub.dataset.gunban] }); if (r.error) pnote("BAN LIST", r.error); return loadGuard(); }
  if (at("data-gunall")) { const q = gBanQ, f = await pget("bans", "&q=" + encodeURIComponent(q)), ips = f && f.bans ? f.bans.map((b) => b.ip) : []; if (!ips.length) return pnote("BAN LIST", "Seed the World didn't answer.");
    if (!confirm(`Unban ${addrs(ips.length)}? qBittorrent will accept connections from ${ips.length === 1 ? "it" : "them"} again.`)) return; const r = await ppost({ action: "unban", ips }); pnote("BAN LIST", r.error || `Unbanned ${addrs(r.n)}.`); return loadGuard(); }
  if (at("data-gexport")) { const f = await pget("bans"); if (!f || !f.bans) return pnote("BAN LIST", "Seed the World didn't answer."); const txt = f.bans.map((b) => `${b.ip}\t${b.reason || ""}\t${b.note || ""}`).join("\n"); const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([txt], { type: "text/plain" })); a.download = "seed-the-world-bans.txt"; a.click(); return; }
  if (at("data-gimport")) { const r = await ppost({ action: "import", text: $("gImport").value, note: $("gImportNote").value }); pnote("BAN LIST", r.error || (r.n ? `Banned ${addrs(r.n)}.` : r.had ? "They're all on the ban list already." : "No addresses found in there.") + (r.over ? ` ${fmtN(r.over)} more didn't fit: import those next, or put them in a blocklist.` : "")); if (!r.error && (r.n || r.had) && !r.over) blank("gImport", "gImportNote"); return loadGuard(); }
  const bd = at("data-bldel"); if (bd) { const subs = d.bl.subs.filter((x, i) => i !== +bd.dataset.bldel); await ppost({ action: "bl", subs, auto_ban: d.bl.auto_ban }); return loadGuard(); }
  if (at("data-bladd")) { const url = $("blUrl").value.trim(); if (!/^https?:\/\//i.test(url)) return pnote("BLOCKLIST", "Enter an http(s) address."); await ppost({ action: "bl", subs: d.bl.subs.concat([{ url, name: $("blName").value.trim(), on: true }]), auto_ban: d.bl.auto_ban }); blank("blUrl", "blName"); pnote("BLOCKLIST", "Downloading it in the background."); setTimeout(loadGuard, 2500); return loadGuard(); }
  const asd = at("data-asdel"); if (asd) { await ppost({ action: "crawl", asns: d.crawl.asns.filter((a) => a !== asd.dataset.asdel), learn: d.crawl.learn }); return loadGuard(); }
  if (at("data-asadd")) { const r = await ppost({ action: "crawl_add", asn: $("asIn").value }); if (r.error) pnote("CRAWLER LIST", "Use the AS number, like AS12345."); else blank("asIn"); return loadGuard(); }
});
$("v9").addEventListener("change", (e) => {
  if (e.target.classList.contains("rF")) { readRule(); const i = +e.target.dataset.ci; gEdit.all[i] = { f: e.target.value, v: { score: 70, idle: 10, pg: 0 }[e.target.value] }; renderGuard(); }
  if (e.target.classList.contains("bnote")) ppost({ action: "ban_note", ip: e.target.dataset.ip, note: e.target.value });
});
$("v9").addEventListener("input", (e) => { if (e.target.id === "gBanQ") { gBanQ = e.target.value; renderGuard(); clearTimeout(gBanT); gBanT = setTimeout(findBans, 250); } });
let gBanT = 0;
/** The page only has the newest bans: the app looks through all of them */
async function findBans() { const q = gBanQ, d = await pget("guard", "&q=" + encodeURIComponent(q)); await calm(); if (d && !d.error && view === 9 && q === gBanQ && !gEdit) { PX.guard = d; renderGuard(); } }
function readRule() {
  if (!gEdit || !$("rName")) return;
  gEdit.name = $("rName").value.trim() || "Rule"; gEdit.dur = +$("rDur").value;
  document.querySelectorAll("#v9 .rF").forEach((s) => { const i = +s.dataset.ci; gEdit.all[i] = gEdit.all[i] || {}; gEdit.all[i].f = s.value; });
  document.querySelectorAll("#v9 .rV").forEach((s) => { gEdit.all[+s.dataset.ci].v = s.value; });
}
async function saveRules(rules) { if (PX.guard) PX.guard.rules = rules; const r = await ppost({ action: "rules", rules }); if (r.error) pnote("RULES", r.error); }

// ------------------------------------------------------------------ peer drawer: Peer Guard section
function plusDrawer(d) {
  const th = d.threat || { s: 0, why: [] }, pf = d.profile, p = d.peer;
  return `<div class="sec2 pg"><h4>PEER GUARD ${tsBadge(th.s)}<span style="margin-left:auto"></span>${d.banned ? `<button class="btn" data-ip="${esc(p.ip)}" onclick="drawerUnban(this.dataset.ip)">UNBAN</button>` :
    `<select id="dBanDur" data-keep class="bsel">${DUR.map(([s, t]) => `<option value="${s}">${t}</option>`).join("")}</select><button class="btn red" onclick="drawerBan()">BAN</button>`}</h4>
    ${th.why.length ? th.why.map((w) => `<div class="l-y" style="font-size:11.5px">• ${esc(w)}</div>`).join("") : `<div class="l-g" style="font-size:11.5px">✔ Nothing suspicious about this peer.</div>`}
    ${pf ? `<div class="kv" style="margin-top:6px"><div>seen before</div><div>${pf.days > 1 || Date.now() / 1000 - pf.first > 3600 ? `on <b>${pf.days}</b> day${pf.days === 1 ? "" : "s"} since ${fmtDT(pf.first).slice(0, 10)}, in <b>${pf.torrents}</b> of your torrents` : "first time today"}</div>
      <div>traded with you</div><div>${fmtB(pf.bytes)} <span class="l-d">in closed connections</span></div></div>` : ""}
    ${p.asn ? `<div style="margin-top:6px"><button class="btn" data-asn="${esc(p.asn)}" onclick="drawerCrawl(this.dataset.asn)">+ add ${esc(p.asn.split(" ")[0])} to crawler list</button></div>` : ""}</div>`;
}
async function drawerBan() { if (!drawerKey) return; const r = await ppost({ action: "ban", peers: [[drawerKey.h, drawerKey.k]], dur: +($("dBanDur") || { value: 0 }).value }); pnote("PEER GUARD", r.banned ? "Banned." : r.error || "Couldn't ban that peer: qBittorrent didn't take it."); loadPeer(); }
async function drawerUnban(ip) { const r = await ppost({ action: "unban", ips: [ip] }); pnote("PEER GUARD", r.error || "Unbanned " + ip); loadPeer(); }
async function drawerCrawl(asn) { const r = await ppost({ action: "crawl_add", asn }); pnote("CRAWLER LIST", r.error || "Added. Peers on this network now score +30."); }

// ------------------------------------------------------------------ SECURITY: privacy checks
let leakBusy = false;
async function loadPriv() { const d = await pget("privacy"); await calm(); if (!d || d.error || view !== 6) return; PX.privacy = d; if (!inUse($("v6"))) renderPriv(); }
function leakHead(L) {
  const nf = L.steps.filter((x) => x.status === "fail").length, nw = L.steps.filter((x) => x.status === "warn").length;
  const txt = nf ? `✖ ${nf} PROBLEM${nf > 1 ? "S" : ""} FOUND` : nw ? `✔ NO LEAKS · ${nw} THING${nw > 1 ? "S" : ""} TO IMPROVE` : "✔ NO LEAKS FOUND";
  return `<div class="${nf ? "l-p" : nw ? "l-y" : "l-g"}" style="font-weight:800;margin-bottom:6px">${txt} <span class="l-d" style="font-weight:400">· ${ago(L.t)}</span></div>`;
}
function renderPriv() {
  const d = PX.privacy; if (!d) return;
  const L = d.leak, P = d.port, TR = d.trackers, PR = d;
  const isp = d.isp || [], mx = Math.max(1, ...isp.map((m) => m[1] + m[2] + m[3]));
  const tot = isp.reduce((a, m) => [a[0] + m[1], a[1] + m[2], a[2] + m[3]], [0, 0, 0]), all = tot[0] + tot[1] + tot[2];
  window.privHTML = `<h3 class="sect" id="sPriv">PRIVACY // leaks, trackers and ports</h3><div class="sg2">
  <div class="card"><h4>◆ LEAK TEST<span class="r"><button class="btn yel" data-leak${leakBusy ? " disabled" : ""}>${leakBusy ? "TESTING…" : L ? "RUN AGAIN" : "RUN LEAK TEST"}</button></span></h4>
    <p class="sub">Checks the address peers actually see against your VPN, whether qBittorrent is locked to the VPN adapter, IPv6 exposure and the kill switch.</p>
    ${L ? `${leakHead(L)}
      ${L.steps.map((s) => `<div class="chk"><div><span class="st ${s.status}">${ST[s.status]}</span></div><div><div class="t">${esc(s.name)}</div><div class="d">${esc(s.detail)}</div></div></div>`).join("")}` : `<div class="l-d" style="font-size:11.5px">Not run yet this session.</div>`}</div>
  <div class="card"><h4>◆ TRACKER PRIVACY<span class="r l-d">${TR.audited} / ${TR.torrents} torrents checked</span></h4>
    <p class="sub">${TR.vpn ? "Your VPN is on, so your ISP can't read tracker traffic. A private passkey over plain HTTP can still be read after it leaves the VPN." : "Unencrypted trackers let your ISP see what you download. A private passkey over plain HTTP can be stolen."}</p>
    ${TR.rows.map((r) => `<div class="chk"><div><span class="st ${r.risk}">${ST[r.risk]}</span></div><div><div class="t">${esc(r.host)} <span class="l-d">· ${r.torrents} torrent${r.torrents === 1 ? "" : "s"}${r.private ? " · private" : ""}${r.failing ? ` · <span class="l-p">${r.failing} failing</span>` : ""}</span></div><div class="d">${esc(r.why)}</div></div></div>`).join("") || `<div class="l-d" style="font-size:11.5px">Checking trackers, one torrent every few seconds…</div>`}</div>
  <div class="card"><h4>◆ ${PR.vpn ? "WHAT YOUR VPN EXIT SEES" : "WHAT YOUR ISP SEES"}<span class="r l-d">last ${isp.length} min</span></h4>
    <p class="sub">Bytes you traded with peers, by encryption. ${PR.vpn ? "Your ISP sees only the VPN tunnel. Past the VPN's exit, plaintext traffic is readable; encrypted traffic looks like noise." : "Your ISP can read what plaintext traffic is; encrypted traffic looks like noise."}</p>
    <div class="ispbar">${isp.map((m) => `<i style="height:${Math.round((m[1] + m[2] + m[3]) / mx * 100)}%" title="${fmtT(m[0])}: ${fmtB(m[1])} plaintext · ${fmtB(m[2] + m[3])} encrypted"><u style="height:${(m[2] + m[3]) / Math.max(1, m[1] + m[2] + m[3]) * 100}%"></u></i>`).join("")}</div>
    <div class="xlg"><span><i style="background:var(--pink)"></i>plaintext ${all ? Math.round(tot[0] / all * 100) : 0}% · ${fmtB(tot[0])}</span><span><i style="background:var(--g)"></i>encrypted ${all ? Math.round((tot[1] + tot[2]) / all * 100) : 0}% · ${fmtB(tot[1] + tot[2])}</span></div></div>
  <div class="card"><h4>◆ PORT CHECK<span class="r"><span class="st ${P.status}">${ST[P.status]}</span></span></h4>
    <p class="sub">${esc(P.msg)}</p><div class="kv"><div>listening port</div><div>${P.port || "?"}</div><div>UPnP</div><div>${P.upnp ? "on" : "off"}</div><div>qBittorrent says</div><div>${esc(P.qb_status || "?")}</div><div>connected to you</div><div>${P.incoming} peers</div></div>
    ${P.fixes.length ? `<div class="note">${P.fixes.map((f) => "→ " + esc(f)).join("<br>")}</div>` : ""}</div>
  </div>`;
  const box = $("privBox"); if (box) put(box, window.privHTML);
}
$("v6").addEventListener("click", async (e) => {
  if (e.target.closest("[data-leak]")) { if (leakBusy) return; leakBusy = true; renderPriv(); const r = await ppost({ action: "leak" }); leakBusy = false;
    if (r.error) pnote("LEAK TEST", r.error); else if (PX.privacy) PX.privacy.leak = r; renderPriv(); return; }
  if (e.target.closest('[data-act="bootg"]') && secData) { const r = await ppost({ action: "boot_guard", on: !secData.boot_guard }); if (r.error) pnote("BOOT GUARD", r.error); loadSec(); }
}, true);

// ------------------------------------------------------------------ TORRENTS
async function loadTor() { const d = await pget("torrents"); await calm(); if (!d || d.error || view !== 10) return; PX.torrents = d; if (!inUse($("v10"))) renderTor(); d.torrents.filter((t) => tOpen.has(t.h) && (!tPieces[t.h] || t.pg < 1 || tPieces[t.h].have < tPieces[t.h].n)).slice(0, 4).forEach((t) => loadPieces(t.h)); }
async function loadPieces(h) { const p = await pget("pieces", "&h=" + encodeURIComponent(h)); tPieces[h] = p && p.b ? p : tPieces[h] || { n: 0, have: 0, b: [] }; await calm(); if (view === 10 && !inUse($("v10"))) renderTor(); }
const GCOL = { A: "var(--g)", B: "color-mix(in srgb, var(--g) 55%, var(--yellow))", C: "var(--yellow)", D: "var(--orange)", F: "var(--pink)", "?": "#6f8790" }, GINK = { A: "var(--ong)", B: "var(--ong)", C: "var(--ony)", D: "var(--ono)", F: "var(--onp)", "?": "#031018" };
function renderTor() {
  const d = PX.torrents, el = $("v10"); if (!d) return; const T_ = d.torrents;
  const cnt = (g) => T_.filter((t) => t.grade === g).length, issues = T_.reduce((a, t) => a + t.issues.length, 0), lastN = T_.filter((t) => t.last).length;
  put(el, `<h3 class="sect" style="margin-top:0">TORRENTS // health, stall doctor and rarity</h3><p class="sd">Graded by how many full copies exist in the swarm. Click a torrent for its pieces and best seeders.</p>
  <div class="gstrip"><div class="gs"${TT("Problems", "Things the stall doctor found that slow or stop a download.")}><b style="color:${issues ? "var(--yellow)" : "var(--g)"}">${issues}</b><span>PROBLEMS</span></div>
    <div class="gs"${TT("Last seeder", "Torrents where you're the only complete copy while others are downloading. If you stop, they can't finish.")}><b style="color:${lastN ? "var(--pink)" : "var(--g)"}">${lastN}</b><span>YOU'RE THE LAST SEED</span></div>${cnt("?") ? `<div class="gs"${TT("Can't grade", "qBittorrent can't use these torrents' files right now (missing or error), so their swarm health doesn't matter until that's fixed.")}><b style="color:var(--pink)">${cnt("?")}</b><span>BROKEN</span></div>` : ""}
    ${["A", "B", "C", "D", "F"].map((g) => `<div class="gs"${TT("Grade " + g, { A: "50+ seeds.", B: "15–49 seeds.", C: "5–14 seeds.", D: "1–4 seeds, or you're the only copy.", F: "Nobody has the whole file." }[g])}><b style="color:${GCOL[g]}">${cnt(g)}</b><span>GRADE ${g}</span></div>`).join("")}</div>
  ${T_.map((t) => `<div class="tcard${tOpen.has(t.h) ? " open" : ""}" data-th="${esc(t.h)}">
    <div class="thead"><span class="xgrade" style="background:${GCOL[t.grade]};color:${GINK[t.grade]}"${TT("Grade " + t.grade, t.gwhy)}>${t.grade}</span>
      <div style="min-width:0;flex:1"><div class="tn">${esc(t.name)}${t.private ? ' <span class="xrc">PRIVATE</span>' : ""}${t.last ? ' <span class="xrc red">LAST SEED</span>' : t.rare ? ' <span class="xrc yel">RARE</span>' : ""}</div>
        <div class="xtm"><span class="mini"><i style="width:${t.pg * 100}%;background:${t.pg >= 1 ? "var(--yellow)" : "var(--cyan)"}"></i></span>${donePc(t.pg)}% ${t.size ? "of " + fmtB(t.size) : "· size not known yet"} · ${esc(t.state)} · ${t.seeds} seed${t.seeds === 1 ? "" : "s"} / ${t.leech} downloading in swarm${t.avail != null ? ` · ${(+t.avail).toFixed(2)} copies` : ""} · ratio ${t.ratio != null ? (+t.ratio).toFixed(2) : "—"}${t.seed_t ? ` · seeded ${fmtDur(t.seed_t)}` : ""}</div></div>
      <div class="r">${t.dl ? `<span class="dn">↓ ${fmtR(t.dl)}</span> ` : ""}${t.ul ? `<span class="up">↑ ${fmtR(t.ul)}</span>` : ""}</div></div>
    ${t.issues.map((i) => `<div class="chk"><div><span class="st ${i.sev}">${ST[i.sev]}</span></div><div><div class="t">${esc(i.msg)}</div><div class="d">→ ${esc(i.fix)}</div></div></div>`).join("")}
    ${t.pt ? `<div class="hr ${t.pt.met ? "ok" : ""}">${t.pt.met ? "✔" : "⏳"} Private tracker goal: seed ${t.pt.min_h} h <span class="l-d">(now ${t.pt.seed_h} h)</span> or ratio ${t.pt.min_ratio} <span class="l-d">(now ${(+t.pt.ratio || 0).toFixed(2)})</span>${t.pt.met ? " · met, safe to stop" : " · don't stop it yet"}</div>` : ""}
    ${tOpen.has(t.h) ? `<div class="tdet"><div class="l-d sl">YOUR PIECES ${tPieces[t.h] ? `· ${fmtN(tPieces[t.h].have)} / ${fmtN(tPieces[t.h].n)}` : ""}</div>
      <div class="pmap">${tPieces[t.h] ? tPieces[t.h].b.map((v) => `<i style="opacity:${0.12 + v * 0.88}"></i>`).join("") : "<span class='l-d'>loading…</span>"}</div>
      <div class="l-d sl" style="margin-top:8px">BEST SEEDERS FOR YOU</div>${t.best.map((p) => `<div style="font-size:11.5px"><span class="l-ip" data-h="${esc(p.h)}" data-k="${esc(p.k)}">${esc(p.ip)}</span> ${esc(p.cl)} <span class="l-d">${esc(p.city || "")} ${esc(p.cc)}</span> · sent you <b class="l-g">${fmtB(p.tdl)}</b>${p.dl ? ` · ${fmtR(p.dl)} now` : ""}</div>`).join("") || "<div class='l-d' style='font-size:11.5px'>Nobody has sent you data in this session yet.</div>"}
      <div class="kv" style="margin-top:8px"><div>saved in</div><div>${esc(t.path || "?")}</div><div>category</div><div>${esc(t.cat || "—")}</div><div>added</div><div>${fmtDT(t.added)}</div><div>peers connected</div><div>${t.peers}</div></div></div>` : ""}
  </div>`).join("")}
  <h3 class="sect">DUPLICATES</h3>${d.dupes.length ? d.dupes.map((x) => `<div class="card" style="margin-bottom:8px"><b class="l-y">Possible duplicate</b> <span class="l-d">(${esc(x.key)})</span>${x.names.map((n, i) => `<div style="font-size:11.5px">• ${esc(n)} <span class="l-d">${fmtB(x.sizes[i])}</span></div>`).join("")}</div>`).join("") : `<div class="l-g" style="font-size:12px">✔ No duplicate torrents found.</div>`}`);
}
$("v10").addEventListener("click", async (e) => {
  const ip = e.target.closest(".l-ip[data-k]"); if (ip) return openPeer(ip.dataset.h, ip.dataset.k);
  const c = e.target.closest(".thead"); if (!c) return;
  const h = c.parentElement.dataset.th;
  if (tOpen.has(h)) tOpen.delete(h); else { tOpen.add(h); loadPieces(h); }
  renderTor();
});

// ------------------------------------------------------------------ AUTOMATE
let aDraft = {};      // card -> what's changed on it but not saved yet: it must survive the refreshes
async function loadAuto() { const d = await pget("automate"); await calm(); if (!d || d.error || view !== 11) return; PX.automate = d; if (!editing($("v11")) && !inUse($("v11"))) renderAuto(); }
const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
function renderAuto() {
  const d = PX.automate, c = Object.assign({}, d.cfg, aDraft), el = $("v11"), alt = aDraft.alt || { dl: Math.round((d.alt.dl || 0) / 1024), ul: Math.round((d.alt.ul || 0) / 1024) };
  const save = (sec) => `<span class="r"><span class="l-y unsaved" data-un="${sec}"${aDraft[sec] ? "" : " hidden"}>not saved yet </span><button class="btn yel" data-save="${sec}">SAVE</button></span>`;
  const num = (sec, k, v, w = 70, step = "any") => `<input type="number" step="${step}" min="0" data-sec="${sec}" data-k="${k}" value="${esc(v)}" style="width:${w}px">`;
  const rssRules = Object.entries(d.rss || {});
  put(el, `<h3 class="sect" style="margin-top:0">AUTOMATE // set it and forget it</h3><p class="sd">Each card runs on its own once switched on. Changes apply after SAVE. Everything Seed the World does is listed in the log at the bottom.</p>
  <h3 class="sect" style="margin-top:12px">PROTECT</h3><div class="sg2">
  <div class="card" data-card="disk"><h4>◆ DISK GUARD${save("disk")}</h4>
    ${sw("disk.on", c.disk.on, "Stop downloads before the drive fills up", "Uses qBittorrent's free-space reading for its download folder.")}
    <div class="frow">stop when less than ${num("disk", "min_gb", c.disk.min_gb, 70)} GiB free · free now: <b>${fmtB(d.free)}</b></div>
    ${sw("disk.resume", c.disk.resume, "Restart them when there's room again", "")}</div>
  <div class="card" data-card="pt"><h4>◆ PRIVATE TRACKERS · HIT-AND-RUN GUARD${save("pt")}</h4>
    ${sw("pt.on", c.pt.on, "Protect my ratio on private trackers", "If a private torrent is stopped before its goal, Seed the World warns you and can start it again.")}
    <div class="frow">goal: seed ${num("pt", "min_h", c.pt.min_h, 60)} hours or reach ratio ${num("pt", "ratio", c.pt.ratio, 60)}</div>
    ${sw("pt.restart", c.pt.restart, "Restart it automatically", "Otherwise only a warning.")}</div>
  </div>
  <h3 class="sect">SPEED</h3><div class="sg2">
  <div class="card" data-card="sched"><h4>◆ SPEED SCHEDULER${save("sched")}</h4>
    ${sw("sched.on", c.sched.on, "Use qBittorrent's slow-mode limits during these hours", d.in_window ? "<span class='l-y'>In a slow window right now.</span>" : "")}
    ${c.sched.windows.map((w, i) => `<div class="frow win" data-wi="${i}">${DAYS.map((n, j) => `<label class="day"><input type="checkbox" data-day="${j}"${w.days.includes(j) ? " checked" : ""}>${n}</label>`).join("")}
      <input type="time" data-wf value="${esc(w.from)}"> to <input type="time" data-wt value="${esc(w.to)}"><button class="btn" data-wdel="${i}">✕</button></div>`).join("")}
    <button class="btn" data-wadd>+ time window</button>
    <div class="frow" style="margin-top:8px">slow-mode limits: ↓ <input type="number" min="0" id="altDl" value="${esc(alt.dl)}" style="width:80px"> KiB/s · ↑ <input type="number" min="0" id="altUl" value="${esc(alt.ul)}" style="width:80px"> KiB/s <button class="btn" data-altsave>SET</button> <span class="l-d">(0 = no limit) · slow mode is ${d.alt_on ? "<b class='l-y'>ON</b>" : "off"}</span></div></div>
  <div class="card" data-card="game"><h4>◆ GAME MODE${save("game")}</h4>
    ${sw("game.on", c.game.on, "Slow down while a game or call is running", "Checks the running programs every few seconds and switches on slow mode.")}
    <div class="l-d sl">PROGRAMS (one per line, as in Task Manager → Details)</div><textarea data-sec="game" data-k="procs" rows="4">${esc(c.game.procs.join("\n"))}</textarea>
    <div style="font-size:11.5px;margin-top:4px">${d.game_running.length ? `<span class="l-y">Running now: ${d.game_running.map(esc).join(", ")}</span>` : `<span class="l-d">None of them running now.</span>`}</div></div>
  </div>
  <h3 class="sect">WHEN A DOWNLOAD FINISHES</h3><div class="sg2">
  <div class="card" data-card="seed"><h4>◆ SMART SEEDING${save("seed")}</h4>
    ${sw("seed.on", c.seed.on, "Stop finished torrents once they've given back enough", "Except rare ones: those keep seeding. Private torrents follow the hit-and-run guard above.")}
    <div class="frow">stop at ratio ${num("seed", "ratio", c.seed.ratio)} · keep seeding if the swarm has ${num("seed", "rare", c.seed.rare, 60, 1)} seeds or fewer · and only after ${num("seed", "min_h", c.seed.min_h, 60)} h seeding</div>
    <div class="l-d sl" style="margin-top:8px">WITH THESE SETTINGS, RIGHT NOW</div>${d.would_stop.map((x) => `<div style="font-size:11.5px">${x.keep ? `<span class="l-g">keep</span>` : `<span class="l-y">stop</span>`} ${esc(x.name)} <span class="l-d">· ratio ${(+x.ratio).toFixed(2)} · ${x.seeds} seed${x.seeds === 1 ? "" : "s"}${x.keep ? " (rare: keeps seeding)" : ""}</span></div>`).join("") || `<div class="l-d" style="font-size:11.5px">Nothing would be stopped.</div>`}</div>
  <div class="card" data-card="move"><h4>◆ AUTO-MOVE FINISHED DOWNLOADS${save("move")}</h4>
    ${sw("move.on", c.move.on, "Move each finished torrent by the type of its biggest file", "qBittorrent moves the files and keeps seeding them from the new place.")}
    ${c.move.rules.map((r, i) => `<div class="frow mrule" data-mi="${i}">files ending in <input data-mext value="${esc(r.ext)}" style="width:130px" placeholder="mkv,mp4"> → <input data-mpath value="${esc(r.path)}" style="flex:1;min-width:0" placeholder="D:\\Movies"><button class="btn" data-mdel="${i}">✕</button></div>`).join("")}
    <button class="btn" data-madd>+ rule</button></div>
  </div>
  <h3 class="sect">ADD TORRENTS AUTOMATICALLY</h3><div class="sg2">
  <div class="card" data-card="watch"><h4>◆ WATCH FOLDER${save("watch")}</h4>
    ${sw("watch.on", c.watch.on, "Add every .torrent or .magnet file dropped into a folder", "Added files are renamed to .added (or .failed), never deleted.")}
    <div class="frow">folder <input data-sec="watch" data-k="path" value="${esc(c.watch.path)}" placeholder="C:\\Users\\you\\Downloads\\torrents" style="flex:1;min-width:0"> ${c.watch.path ? (d.watch_ok ? "<span class='l-g'>✔ found</span>" : "<span class='l-p'>✖ not found</span>") : ""}</div>
    <div class="l-d" style="font-size:11px">A .magnet file is a text file with the magnet link inside.</div></div>
  <div class="card" data-card="rss"><h4>◆ RSS AUTO-DOWNLOADER<span class="r"><button class="btn yel" data-rssnew>+ RULE</button></span></h4>
    <p class="sub">A friendlier front end for qBittorrent's own RSS downloader: new items that match a rule are downloaded automatically.</p>
    ${d.rss_off ? `<div class="note l-y" style="margin-bottom:8px">RSS is switched off in qBittorrent, so feeds aren't read and rules do nothing. <button class="btn yel" data-rsson>TURN IT ON</button></div>` : ""}
    <div class="l-d sl">FEEDS</div>${Object.entries(d.feeds || {}).map(([n, u]) => `<div style="font-size:11.5px">• ${esc(n)} <span class="l-d">${esc(u)}</span></div>`).join("") || `<div class="l-d" style="font-size:11.5px">No feeds.</div>`}
    <div class="toolbar" style="margin-top:6px"><input id="feedUrl" data-keep placeholder="https://… feed address" style="flex:1;min-width:0"><button class="btn" data-feedadd>ADD FEED</button></div>
    <div class="l-d sl">RULES</div>${rssRules.map(([n, r]) => `<div class="rule"><div class="rrow"><b class="l-w">${esc(n)}</b> ${r.enabled === false ? "<span class='l-d'>(off)</span>" : ""}<span style="margin-left:auto"></span><button class="btn" data-rssdel="${esc(n)}">✕</button></div>
      <div class="rconds">${r.mustContain ? `<span class="xrc">has: ${esc(r.mustContain)}</span>` : ""}${r.mustNotContain ? `<span class="xrc">not: ${esc(r.mustNotContain)}</span>` : ""}${r.episodeFilter ? `<span class="xrc">episodes: ${esc(r.episodeFilter)}</span>` : ""}${r.savePath ? `<span class="xrc">→ ${esc(r.savePath)}</span>` : ""}</div></div>`).join("") || `<div class="l-d" style="font-size:11.5px">No rules.</div>`}
    ${rssEdit ? `<div class="rule edit"><div class="frow">name <input id="rsN" data-keep value="${esc(rssEdit.name)}" style="flex:1"></div><div class="frow">must contain <input id="rsC" data-keep placeholder="1080p" style="flex:1"></div>
      <div class="frow">must not contain <input id="rsX" data-keep placeholder="cam | ts" style="flex:1"></div><div class="frow">episodes <input id="rsE" data-keep placeholder="1x01-; (TV shows)" style="flex:1"></div>
      <div class="frow">save to <input id="rsP" data-keep placeholder="default folder" style="flex:1"></div><div class="frow">feeds ${Object.entries(d.feeds || {}).map(([n, u], i) => `<label class="day"><input type="checkbox" id="rsF${i}" data-keep class="rsF" value="${esc(u)}" checked>${esc(n)}</label>`).join("")}</div>
      <div class="rrow"><span style="margin-left:auto"></span><button class="btn" data-rsscancel>CANCEL</button><button class="btn yel" data-rsssave>SAVE RULE</button></div></div>` : ""}</div>
  </div>
  <h3 class="sect">AUTOMATION LOG</h3><div class="card tl">${d.log.map((x) => `<div><span class="l-t">${fmtDT(x.t).slice(5)}</span> ${esc(x.msg)}</div>`).join("") || "<span class='l-d'>Nothing automated yet.</span>"}</div>`);
}
function readCard(sec) {
  const c = JSON.parse(JSON.stringify(aDraft[sec] || PX.automate.cfg[sec])), card = document.querySelector(`#v11 [data-card="${sec}"]`);
  card.querySelectorAll("[data-sw]").forEach((s) => { const [, k] = s.dataset.sw.split("."); c[k] = s.classList.contains("on"); });
  card.querySelectorAll("[data-k]").forEach((i) => { c[i.dataset.k] = i.tagName === "TEXTAREA" ? i.value.split(/\n+/).map((x) => x.trim()).filter(Boolean) : i.type === "number" ? i.value === "" ? null : +i.value : i.value; });
  if (sec === "sched") c.windows = [...card.querySelectorAll(".win")].map((w) => ({ days: [...w.querySelectorAll("[data-day]")].filter((x) => x.checked).map((x) => +x.dataset.day), from: w.querySelector("[data-wf]").value || "00:00", to: w.querySelector("[data-wt]").value || "00:00" }));
  if (sec === "move") c.rules = [...card.querySelectorAll(".mrule")].map((r) => ({ ext: r.querySelector("[data-mext]").value, path: r.querySelector("[data-mpath]").value }));
  return c;
}
$("v11").addEventListener("input", (e) => {      // half-finished changes are kept until SAVE
    const card = e.target.closest("[data-card]"), sec = card && card.dataset.card; if (!PX.automate || !sec) return;
    if (e.target.id === "altDl" || e.target.id === "altUl") { aDraft.alt = { dl: $("altDl").value, ul: $("altUl").value }; return; }
    if (!PX.automate.cfg[sec]) return;
    aDraft[sec] = readCard(sec); const n = card.querySelector("[data-un]"); if (n) n.hidden = false;
});
$("v11").addEventListener("click", async (e) => {
  const d = PX.automate; if (!d) return;
  const at = (a) => e.target.closest(`[${a}]`);
  const s = at("data-sw"); if (s) { s.classList.toggle("on"); const sec = s.closest("[data-card]").dataset.card; aDraft[sec] = readCard(sec); return renderAuto(); }
  const sv = at("data-save"); if (sv) { const sec = sv.dataset.save, cfg = aDraft[sec] = readCard(sec), r = await ppost({ action: "auto", sec, cfg }); pnote("AUTOMATE", r.error || "Saved."); if (!r.error && aDraft[sec] === cfg) delete aDraft[sec]; return loadAuto(); }
  if (at("data-wadd")) { const c = readCard("sched"); c.windows.push({ days: [0, 1, 2, 3, 4], from: "18:00", to: "23:00" }); aDraft.sched = c; return renderAuto(); }
  const wd = at("data-wdel"); if (wd) { const c = readCard("sched"); c.windows.splice(+wd.dataset.wdel, 1); aDraft.sched = c; return renderAuto(); }
  if (at("data-madd")) { const c = readCard("move"); c.rules.push({ ext: "", path: "" }); aDraft.move = c; return renderAuto(); }
  const md = at("data-mdel"); if (md) { const c = readCard("move"); c.rules.splice(+md.dataset.mdel, 1); aDraft.move = c; return renderAuto(); }
  if (at("data-altsave")) { const r = await ppost({ action: "alt_limits", dl: +$("altDl").value, ul: +$("altUl").value }); pnote("SLOW MODE", r.error || "Limits saved in qBittorrent."); if (!r.error) delete aDraft.alt; return loadAuto(); }
  if (at("data-feedadd")) { const r = await ppost({ action: "rss_feed", url: $("feedUrl").value.trim() }); pnote("RSS", r.error || "Feed added."); if (!r.error) blank("feedUrl"); return loadAuto(); }
  const rd = at("data-rssdel"); if (rd) { if (!confirm(`Delete the RSS rule "${rd.dataset.rssdel}"?`)) return; await ppost({ action: "rss_del", name: rd.dataset.rssdel }); return loadAuto(); }
  if (at("data-rssnew")) { let n = "New rule", i = 2; while (d.rss && d.rss[n]) n = "New rule " + i++; rssEdit = { name: n }; return renderAuto(); }
  if (at("data-rsson")) { const r = await ppost({ action: "rss_on" }); pnote("RSS", r.error || "On: qBittorrent reads your feeds and downloads what matches a rule."); return loadAuto(); }
  if (at("data-rsscancel")) { rssEdit = null; return renderAuto(); }
  if (at("data-rsssave")) {
    const rule = { enabled: true, mustContain: $("rsC").value, mustNotContain: $("rsX").value, episodeFilter: $("rsE").value, savePath: $("rsP").value, affectedFeeds: [...document.querySelectorAll("#v11 .rsF")].filter((x) => x.checked).map((x) => x.value) };
    if (!rule.affectedFeeds.length) return pnote("RSS", Object.keys(d.feeds || {}).length ? "Tick at least one feed for this rule." : "Add a feed first: a rule needs one to look in.");
    if (!rule.mustContain.trim() && !rule.episodeFilter.trim() && !confirm("Nothing under \"must contain\": this rule downloads everything new in the feeds you ticked.\n\nSave it anyway?")) return;
    const r = await ppost({ action: "rss_rule", name: $("rsN").value, rule }); pnote("RSS", r.error || "Rule saved in qBittorrent."); if (!r.error) rssEdit = null; return loadAuto();
  }
});

// ------------------------------------------------------------------ ACHIEVEMENTS: weekly challenges + seeder card
async function loadChal() { const d = await pget("insight"); await calm(); if (!d || d.error || view !== 7) return; PX.insight = d; const box = $("chalBox"); if (box) box.outerHTML = chalHTML(); }
function chalHTML() {
  const w = PX.insight && PX.insight.week;
  return `<div id="chalBox"><h3 class="sect">WEEKLY CHALLENGES <span class="l-d" style="letter-spacing:0;font-weight:400">· ${w ? esc(w.key) + " · new ones in " + fmtDur(w.ends_in) : "loading"} · +50 points each</span>
    <button class="btn yel" style="float:right;margin-top:-4px" onclick="seederCard()">⤓ SEEDER CARD</button></h3>
    <div class="chals">${w ? w.list.map((c) => `<div class="chal${c.done ? " done" : ""}"><div class="n">${c.done ? "✔ " : ""}${esc(c.text)}</div><div class="pbar"><i style="width:${(c.pct * 100).toFixed(1)}%;background:${c.done ? "var(--g)" : "var(--yellow)"}"></i></div><div class="pv"><span>${esc(c.value)}</span><span>${esc(c.goal)}</span></div></div>`).join("") : ""}</div></div>`;
}
function seederCard() {
  const a = achData, s = a && a.summary, r = s && s.rank, tr = (S && S.transfer) || {};
  if (!a) return;
  const c = document.createElement("canvas"); c.width = 1200; c.height = 630; const g = c.getContext("2d");
  const bg = g.createLinearGradient(0, 0, 1200, 630); bg.addColorStop(0, "#031018"); bg.addColorStop(1, "#0a0320"); g.fillStyle = bg; g.fillRect(0, 0, 1200, 630);
  g.strokeStyle = "rgba(61,255,158,.08)"; for (let x = 0; x < 1200; x += 40) { g.beginPath(); g.moveTo(x, 0); g.lineTo(x, 630); g.stroke(); } for (let y = 0; y < 630; y += 40) { g.beginPath(); g.moveTo(0, y); g.lineTo(1200, y); g.stroke(); }
  g.strokeStyle = "#3dff9e"; g.lineWidth = 3; g.strokeRect(24, 24, 1152, 582);
  const F = (w, px) => `${w} ${px}px ${getComputedStyle(document.body).getPropertyValue("--mono") || "monospace"}`;
  g.fillStyle = "#3dff9e"; g.font = F(800, 26); g.fillText("◆ SEED THE WORLD // SEEDER CARD", 60, 86);
  g.fillStyle = "#ffd23f"; g.font = F(900, 74); g.fillText(r.name.toUpperCase(), 60, 190);
  g.fillStyle = "#cfe8ef"; g.font = F(600, 26); g.fillText(`RANK ${r.level} / ${a.ranks.length} · ${fmtN(r.points)} POINTS`, 60, 236);
  const stats = [[s.unlocked + " / " + s.total, "TIERS UNLOCKED"], [s.regions + "", "COUNTRIES REACHED"], [fmtN(s.unique), "UNIQUE PEERS"], [fmtB(tr.sul || 0), "UPLOADED THIS SESSION"]];
  stats.forEach(([v, l], i) => { const x = 60 + i * 280; g.fillStyle = "#ffffff"; g.font = F(800, 40); g.fillText(v, x, 330); g.fillStyle = "#5d7f8e"; g.font = F(700, 16); g.fillText(l, x, 358); });
  const top = a.families.filter((f) => f.got).sort((x, y) => (y.tiers[y.got - 1].level - x.tiers[x.got - 1].level) || (y.got - x.got)).slice(0, 4);
  const COL = ["#c8743a", "#c3ced6", "#f2c230", "#93e6ff", "#b99cff"];
  g.fillStyle = "#3dff9e"; g.font = F(800, 18); g.fillText("TOP ACHIEVEMENTS", 60, 420);
  top.forEach((f, i) => { const t = f.tiers[f.got - 1], x = 60 + i * 280, y = 470; g.fillStyle = COL[t.level]; g.beginPath(); g.arc(x + 22, y + 10, 22, 0, 7); g.fill();
    g.fillStyle = "#001a0d"; g.font = F(900, 18); g.fillText(t.name[0], x + 15, y + 17); g.fillStyle = "#ffffff"; g.font = F(800, 20); let nm = f.name; while (nm.length > 3 && g.measureText(nm).width > 205) nm = nm.slice(0, -2) + "…"; if (nm !== f.name) nm = nm.replace(/…+$/, "…"); g.fillText(nm, x + 56, y + 6); g.fillStyle = COL[t.level]; g.font = F(700, 15); g.fillText(t.name.toUpperCase(), x + 56, y + 28); });
  g.fillStyle = "#5d7f8e"; g.font = F(600, 16); g.fillText("generated " + fmtDT(Date.now() / 1000).slice(0, 10) + (S && S.demo ? " · demo data" : ""), 60, 580);
  const link = document.createElement("a"); link.download = "seed-the-world-card.png"; link.href = c.toDataURL("image/png"); link.click();
  pnote("SEEDER CARD", "Saved seed-the-world-card.png to your downloads.");
}

// ------------------------------------------------------------------ STATS: history and weekly report
async function loadIns() { const d = await pget("insight"); if (!d || d.error || view !== 8) return; PX.insight = d; window.insHTML = buildIns(); await calm(); const b = $("insBox"); if (b) redraw(b, window.insHTML); }
function buildIns() {
  const R = PX.insight.report, days = R.days.slice(-30), mx = Math.max(1, ...days.map((x) => Math.max(x.ul || 0, x.dl || 0)));
  return `<h3 class="sect">HISTORY // every day, kept on this PC</h3>
  <div class="kpis"><div class="kpi"><b>${fmtB(R.ul7)}</b><span>UPLOADED · 7 DAYS</span></div><div class="kpi"><b>${fmtB(R.dl7)}</b><span>DOWNLOADED · 7 DAYS</span></div>
    <div class="kpi"><b>${R.best ? fmtB(R.best_ul) : "—"}</b><span>BEST DAY${R.best ? ` · <span style="white-space:nowrap">${esc(R.best)}</span>` : ""}</span></div><div class="kpi"><b>${fmtB(R.lifetime.ul)}</b><span>LIFETIME UPLOAD</span></div>
    <div class="kpi"><b>${esc(R.lifetime.ratio || "—")}</b><span>LIFETIME RATIO</span></div></div>
  <div class="card" style="margin-top:10px"><h4>◆ LAST 30 DAYS<span class="r xlg" style="margin:0"><span><i style="background:var(--orange)"></i>uploaded</span><span><i style="background:var(--cyan)"></i>downloaded</span></span></h4>
    <div class="xhist">${days.map((x) => `<div title="${esc(x.day)}: ↑ ${fmtB(x.ul)} · ↓ ${fmtB(x.dl)} · ${x.peers || 0} peers · ${x.cc || 0} countries · ${x.bans || 0} bans"><i class="u" style="height:${(x.ul || 0) / mx * 100}%"></i><i class="d" style="height:${(x.dl || 0) / mx * 100}%"></i></div>`).join("")}</div>
    <div class="pv"><span>${days.length ? esc(days[0].day) : ""}</span><span>${days.some((x) => x.demo) ? "demo history" : ""}</span><span>today</span></div></div>
  <div class="sg2" style="margin-top:10px"><div class="card"><h4>◆ WEEKLY REPORT<span class="r"><button class="btn" onclick="navigator.clipboard.writeText(PX.insight.report.text).then(() => pnote('REPORT', 'Copied to the clipboard.'), () => pnote('REPORT', 'Could not copy it. Select the text and press Ctrl+C.'))">COPY</button></span></h4>
    <pre class="rep">${esc(R.text)}</pre></div>
    <div class="card"><h4>◆ LIFETIME BY TORRENT</h4>${R.per_torrent.map((t) => `<div class="lt"><span>${esc(t.name)}</span><span class="up">↑ ${fmtB(t.ul)}</span><span>ratio ${(+t.ratio || 0).toFixed(2)}</span><span class="l-d">${t.seed_t ? fmtDur(t.seed_t) : "—"}</span></div>`).join("")}</div></div>`;
}

// ------------------------------------------------------------------ SETTINGS
const THEMES = [["netrunner", "Netrunner", "#3dff9e"], ["amber", "Amber CRT", "#ffb000"], ["ice", "Ice", "#5ad1ff"], ["synth", "Synthwave", "#ff5ecf"], ["mono", "Mono", "#e6e6e6"]];
function applyTheme() { document.documentElement.dataset.theme = localStorage.getItem("ss.theme") || "netrunner"; applyLook(); }
applyTheme();
async function loadSettings() { const d = await pget("settings"); await calm(); if (!d || d.error || view !== 12) return; PX.settings = d; if (!editing($("v12")) && !inUse($("v12"))) renderSettings(); }
function renderSettings() {
  const d = PX.settings, A = d.alerts, el = $("v12"), cur = localStorage.getItem("ss.theme") || "netrunner";
  const snd = localStorage.getItem("ss.sound") === "1", vol = +(localStorage.getItem("ss.vol") || 0.4);
  const wzOpen = !!el.querySelector("details.wzdet[open]");
  // what's typed under Phone alerts but not saved yet must survive a redraw
  const typed = PX.alertsTyped && $("aN") ? { v: ["aN", "aD", "aT", "aC"].map((i) => [i, $(i).value]), ev: [...el.querySelectorAll(".aev")].map((c) => [c.dataset.ev, c.checked]) } : null;
  const EV = [["ks", "Kill switch trips or the VPN drops"], ["leak", "Leak test fails"], ["threat", "A threat (score 60+) is banned"], ["done", "A download finishes or the disk is nearly full"], ["ach", "An achievement unlocks"], ["ban", "You ban someone by hand"]];
  const html = `<h3 class="sect" style="margin-top:0">SETTINGS</h3>
  <div class="card" id="updCard"></div>
  <div class="sg2 setg">
  <div class="card"><h4>◆ QBITTORRENT CONNECTION</h4>${d.demo ? `<p class="sub">This is the demo: it simulates qBittorrent. Start Seed the World without <span style="white-space:nowrap">--demo</span> to connect to yours.</p>` : `<div class="kv"><div>Web UI</div><div>${esc(d.qb.url || "?")}</div><div>user</div><div>${esc(d.qb.user || "none (localhost bypass)")}</div><div>remembered</div><div>${d.qb.saved ? "yes" : "no (from the command line)"}</div></div>`}
    ${sw("bootg2", d.boot_guard, "Boot guard: arm the kill switch at startup", "So torrents can't run unprotected after a reboot.")}
    ${d.demo ? "" : `<details class="wzdet" style="margin-top:8px"${wzOpen ? " open" : ""}><summary class="l-c" style="cursor:pointer">Set up qBittorrent again, or connect to a different one</summary><div class="wiz" style="margin-top:10px"></div></details>`}</div>
  <div class="card setalr"><h4>◆ PHONE ALERTS<span class="r"><button class="btn" data-atest>SEND TEST</button> <button class="btn yel" data-asave>SAVE</button></span></h4>
    <p class="sub">Get a notification on your phone. Fill in any of these. ${d.dpapi ? "They're stored encrypted with your Windows account." : "On this system they're kept in memory only."} Leave a box empty to keep what's saved; type a space to clear it.</p>
    <div class="frow">ntfy topic URL <input id="aN" placeholder="${A.set.ntfy ? "saved ✔" : "https://ntfy.sh/your-secret-topic"}" style="flex:1;min-width:0"></div>
    <div class="frow">Discord webhook <input id="aD" placeholder="${A.set.discord ? "saved ✔" : "https://discord.com/api/webhooks/…"}" style="flex:1;min-width:0"></div>
    <div class="frow">Telegram bot token <input id="aT" placeholder="${A.set.tg_token ? "saved ✔" : "123456:ABC…"}" style="flex:1;min-width:0"> chat id <input id="aC" value="${esc(A.tg_chat)}" style="width:110px"></div>
    <div class="l-d sl" style="margin-top:6px">SEND AN ALERT WHEN</div>${EV.map(([k, t]) => `<label class="day" style="display:block"><input type="checkbox" class="aev" data-ev="${k}"${A.ev[k] ? " checked" : ""}> ${t}</label>`).join("")}
    ${d.alert_log.length ? `<div class="l-d sl" style="margin-top:6px">RECENT</div>${d.alert_log.map((x) => `<div style="font-size:11px">${x.ok ? "<span class='l-g'>✔</span>" : "<span class='l-p'>✖</span>"} ${fmtT(x.t)} ${esc(x.to)} ${x.ok ? "" : "· " + esc(x.err)}</div>`).join("")}` : ""}</div>
  <div class="card"><h4>◆ SOUND</h4>${sw("sound", snd, "Play sounds", "A chime for achievements and challenges, a low tone for kill switch alerts and bans. The 🔔 bell under the speeds silences achievement sounds along with their pop-ups.")}
    <div class="frow">volume <input type="range" id="sVol" min="0" max="1" step="0.05" value="${vol}" style="width:160px"> <button class="btn" data-stest>TEST</button></div></div>
  <div class="card"><h4>◆ THEME</h4><div class="themes">${THEMES.map(([k, n, c]) => `<button class="xth${k === cur ? " on" : ""}" data-thm="${k}"><i style="background:${c}"></i>${n}</button>`).join("")}</div>
    <p class="sub" style="margin-top:8px">Changes the accent colours. Red still means danger and green still means safe in every theme. Colours you pick under Customize win over the theme.</p></div>
  </div>${lookHTML()}
  <div class="card" style="margin-top:12px"><h4>◆ COMING NEXT</h4><p class="sub">On the roadmap:</p>
    <div style="font-size:11.5px;line-height:1.7">• Transmission and Deluge, and several machines in one dashboard</div></div>
`, wiz = el.querySelector(".wiz"), again = el._html !== html;
  if (again) { put(el, html); if (wiz && el.querySelector(".wiz")) el.querySelector(".wiz").replaceWith(wiz); }
  if (window.updCard) redraw($("updCard"), updCard());
  if (!again) return;
  if (typed) { typed.v.forEach(([i, v]) => { $(i).value = v; }); typed.ev.forEach(([k, on]) => { const c = el.querySelector(`.aev[data-ev="${k}"]`); if (c) c.checked = on; }); }
  lkGlobe();
  if (wzOpen) wzDraw();
}
function setupForm(url) {
  return `<div class="setup"><div class="frow"><span>address</span><input class="suU" data-keep value="${esc(url || "http://127.0.0.1:8080")}" style="flex:1"></div>
    <div class="frow"><span>username</span><input class="suN" data-keep autocomplete="off" style="flex:1"></div><div class="frow"><span>password</span><input class="suP" data-keep type="password" autocomplete="off" style="flex:1"></div>
    <div class="frow"><button class="btn yel" data-setup>CONNECT</button><span class="suR l-d"></span></div>
    <div class="l-d" style="font-size:11px">Leave username and password empty if qBittorrent has "Bypass authentication for clients on localhost" ticked. The password is stored encrypted with your Windows account.</div></div>`;
}
document.addEventListener("click", async (e) => {
  const su = e.target.closest("[data-setup]"); if (!su) return;
  const f = su.closest(".setup"), g = (c) => f.querySelector("." + c);
  if (su.disabled) return; su.disabled = true; g("suR").textContent = "connecting…";
  const r = await ppost({ action: "setup", url: g("suU").value, user: g("suN").value, password: g("suP").value });
  su.disabled = false; g("suR").innerHTML = r.ok ? `<span class="l-g">✔ connected to qBittorrent ${esc(r.version)}</span>` : `<span class="l-p">✖ ${esc(r.error)}</span>`;
  g("suP").value = "";
});
document.addEventListener("keydown", (e) => { const f = e.key === "Enter" && e.target.closest && e.target.closest(".setup"); if (f && e.target.tagName === "INPUT") { e.preventDefault(); f.querySelector("[data-setup]").click(); } });
$("v12").addEventListener("click", async (e) => {
  const at = (a) => e.target.closest(`[${a}]`), d = PX.settings;
  const th = at("data-thm"); if (th) { localStorage.setItem("ss.theme", th.dataset.thm); applyTheme(); return renderSettings(); }
  const s = at("data-sw");
  if (s && s.dataset.sw === "sound") { localStorage.setItem("ss.sound", localStorage.getItem("ss.sound") === "1" ? "0" : "1"); return renderSettings(); }
  if (s && s.dataset.sw === "bootg2") { await ppost({ action: "boot_guard", on: !d.boot_guard }); return loadSettings(); }
  if (at("data-stest")) { ssSound({ k: "ach" }, true); setTimeout(() => ssSound({ k: "ks", level: "alert" }, true), 700); return; }
  if (at("data-asave") || at("data-atest")) {
    const body = { action: "alerts", tg_chat: $("aC").value, ev: {} };
    document.querySelectorAll("#v12 .aev").forEach((c) => { body.ev[c.dataset.ev] = c.checked; });
    [["aN", "ntfy"], ["aD", "discord"], ["aT", "tg_token"]].forEach(([id, k]) => { const v = $(id).value; if (v) body[k] = v.trim(); });
    const r = await ppost(body); if (r.error) return pnote("ALERTS", r.error);
    PX.alertsTyped = false; blank("aN", "aD", "aT");
    if (at("data-atest")) { const t = await ppost({ action: "alert_test" }); pnote("ALERTS", t.results.map((x) => `${x.to}: ${x.ok ? "sent" : x.err}`).join(" · ")); }
    else pnote("ALERTS", "Saved" + (r.saved_encrypted ? ", encrypted." : "."));
    return loadSettings();
  }
});
$("v12").addEventListener("input", (e) => { if (["aN", "aD", "aT", "aC"].includes(e.target.id) || e.target.classList.contains("aev")) PX.alertsTyped = true; if (e.target.id === "sVol") localStorage.setItem("ss.vol", e.target.value); });

// ------------------------------------------------------------------ sounds
let actx = null;
function ssSound(e, force) {
  if (!force && localStorage.getItem("ss.sound") !== "1") return;
  const good = ["ach", "chal", "region"].includes(e.k), bad = (e.k === "ks" && e.level === "alert") || e.k === "ban" || e.k === "err";
  if (!good && !bad) return;
  try {
    actx = actx || new (window.AudioContext || window.webkitAudioContext)();
    const vol = +(localStorage.getItem("ss.vol") || 0.4) * 0.25, t0 = actx.currentTime;
    const notes = good ? [[660, 0], [990, 0.11], [1320, 0.22]] : [[220, 0], [165, 0.18]];
    for (const [f, dt] of notes) {
      const o = actx.createOscillator(), g = actx.createGain(); o.type = good ? "triangle" : "sawtooth"; o.frequency.value = f;
      g.gain.setValueAtTime(0, t0 + dt); g.gain.linearRampToValueAtTime(vol, t0 + dt + 0.02); g.gain.exponentialRampToValueAtTime(0.0001, t0 + dt + (good ? 0.35 : 0.3));
      o.connect(g).connect(actx.destination); o.start(t0 + dt); o.stop(t0 + dt + 0.4);
    }
  } catch (x) {}
}

// ------------------------------------------------------------------ qBittorrent setup wizard (NO SIGNAL screen and Settings)
let WZ = null, wzT = 0, wzMan = false, wzRun = false, wzRepl = false;
async function wzPoll() {
  clearTimeout(wzT);
  if (![...document.querySelectorAll(".wiz")].some((b) => b.offsetParent)) return;
  const w = await pget("qbsetup");
  if (w && !w.error) {
    const j = w.job, run = !!(j && j.state === "running");
    if (wzRun && !run && j) pnote("SETUP", j.msg);
    wzRun = run; WZ = w; wzDraw();
  }
  wzT = setTimeout(wzPoll, WZ && WZ.job && WZ.job.state === "running" ? 1000 : 2500);
}
function wzDraw(force) {
  if (!WZ) return;
  const w = WZ, key = JSON.stringify([w.exe, w.version, w.running, w.webui, w.vpn, w.bound, w.picked, w.winget, wzMan, wzRepl,
    w.job && [w.job.state, w.job.msg, w.job.hint, w.job.log.length]]);
  document.querySelectorAll(".wiz").forEach((b) => {
    if (!force && b.dataset.k === key) return;
    if (b.contains(document.activeElement) && document.activeElement.tagName === "INPUT" && !force) return;
    b.dataset.k = key; put(b, wzHTML(w));
  });
}
function wzHTML(w) {
  if (w.demo) return `<p class="sub">This is the demo: it simulates qBittorrent. Start Seed the World without <span style="white-space:nowrap">--demo</span> to connect to yours.</p>`;
  if (!w.win) return `<p class="sub">Automatic setup is Windows-only. Connect by hand:</p>${setupForm(w.url)}`;
  const j = w.job, wu = w.webui || {};
  let h = `<div class="wzfound">${w.exe
    ? `<span class="l-g">✔</span> <b>qBittorrent ${esc(w.version || "")}</b>${w.portable ? " (portable)" : ""} · ${w.running ? "running" : "not running"} · Web UI ${wu.enabled ? "on, port " + wu.port : "off"}<br><span class="l-d">${esc(w.exe)}</span>`
    : `<span class="l-y">●</span> Seed the World can't find qBittorrent on this PC. Install it, or Browse if it's in a folder of its own.`}</div>`;
  if (j && j.state === "running") {
    return h + `<div class="wzrun"><div class="wzmsg"><span class="spin"></span>${esc(j.msg)}</div>${j.hint ? `<div class="wzhint">${esc(j.hint)}</div>` : ""}
      <div class="wzlog">${j.log.slice(0, -1).map((l) => `<div><span class="l-g">✔</span> ${esc(l[1])}</div>`).join("")}</div><button class="btn" data-wz="cancel">CANCEL</button></div>`;
  }
  if (j && j.state) h += `<div class="wzres ${j.state === "done" ? "ok" : "bad"}">${j.state === "done" ? "✔" : "✖"} ${esc(j.msg)}</div>`;
  const startIt = w.exe && !w.running && !w.connected;
  const rec = w.connected || (startIt && wu.enabled && wu.bypass) ? "" : !w.exe ? "install" : wu.enabled && wu.bypass ? "connect" : "configure";
  // What Set it up will do, so the card says it before anyone clicks
  const askPw = wu.login && !wu.bypass, kept = wu.enabled && wu.login && (wu.bypass || !wzRepl);
  const cfgText = !wu.enabled
    ? `Turns on qBittorrent's Web UI for this PC only. qBittorrent restarts once; your torrents stay as they are, and its settings are backed up first.${!wu.login ? " Seed the World makes a strong random password and keeps it encrypted." : wu.bypass ? " Your existing Web UI login stays as it is." : ""}`
    : kept ? `qBittorrent's Web UI is already on (${esc(wu.url)}). Seed the World uses it as it is: <b>no restart, and your login and password don't change.</b>`
      : `Replaces the Web UI password with a strong random one that Seed the World keeps encrypted. qBittorrent restarts once and its settings are backed up first. <span class="l-y">Any phone app that uses the Web UI will need the new password.</span>`;
  const pwBox = !askPw ? "" : `<div class="wzpw">${!(wu.enabled && wzRepl) ? `<input type="password" class="wzpwi" data-keep autocomplete="off" placeholder="${wu.enabled ? "qBittorrent Web UI password" : "current Web UI password (optional)"}"><div class="l-d">User <b>${esc(wu.user)}</b>. ${wu.enabled ? "Checked on this PC against qBittorrent's settings, then stored encrypted." : "Enter it to keep it. Leave it empty for a new random one."}</div>` : ""}${wu.enabled ? `<label class="wzchk"><input type="checkbox" class="wzrepl"${wzRepl ? " checked" : ""}><span>I don't know it: replace it with a new one</span></label>` : ""}</div>`;
  if (startIt) h += `<div class="wzstart"><span><b>qBittorrent isn't running.</b>${wu.enabled ? " Its Web UI is already on, so starting it is probably all it needs." : ""}</span><button class="btn yel" data-wz="start">START QBITTORRENT</button></div>`;
  const card = (k, title, body, btn) => `<div class="wzc${rec === k ? " rec" : ""}"><div class="wzt">${title}${rec === k ? `<span class="wzbadge">RECOMMENDED</span>` : ""}</div><div class="wzb">${body}</div>${btn}</div>`;
  const vpn = w.bound ? `<div class="l-g" style="margin-top:6px">✔ Already bound to ${esc(w.bound)}.</div>`
    : w.vpn ? `<label class="wzchk"><input type="checkbox" class="wzvpn" checked><span>Bind it to <b>${esc(w.vpn)}</b>, so torrents only run through your VPN</span></label>` : "";
  h += `<div class="wzgrid">` +
    card("install", "⬇ INSTALL IT FOR ME", w.exe ? `Already installed: qBittorrent ${esc(w.version || "")}.`
      : w.winget ? `Downloads the latest qBittorrent with Windows' own installer (winget), installs it and sets it up. Windows asks for permission once.`
        : `Opens qBittorrent's download page. As soon as it's installed, Seed the World sets it up by itself.`,
      `<button class="btn yel" data-wz="install"${w.exe ? " disabled" : ""}>INSTALL</button>`) +
    card("configure", "⚙ SET IT UP FOR ME", `${cfgText}${pwBox}${vpn}`,
      `<button class="btn yel" data-wz="configure"${w.exe ? "" : " disabled"}>SET IT UP</button>`) +
    card("browse", "📂 BROWSE…", `qBittorrent in a different folder, or a portable copy? Pick its <b>qbittorrent.exe</b> and Seed the World uses that one.${w.picked && w.exe ? `<div class="l-d" style="margin-top:6px">Picked: ${esc(w.exe)}</div>` : ""}`,
      `<button class="btn" data-wz="browse">BROWSE…</button>`) +
    card("connect", "🔌 IT'S ALREADY SET UP", wu.enabled && wu.bypass ? `qBittorrent lets this PC in without a password, so Seed the World can connect straight away.` : `Already use qBittorrent's Web UI? Enter its address and login.`,
      wu.enabled && wu.bypass ? `<button class="btn" data-wz="detected">CONNECT</button>` : `<button class="btn" data-wz="manual">${wzMan ? "HIDE LOGIN" : "ENTER LOGIN"}</button>`) + `</div>`;
  if (wzMan) h += `<div class="wzman">${setupForm(w.url && !/:8080$/.test(w.url) ? w.url : "http://127.0.0.1:" + (wu.port || 8080))}</div>`;
  return h;
}
document.addEventListener("click", async (e) => {
  const b = e.target.closest("[data-wz]"); if (!b || b.disabled) return;
  const a = b.dataset.wz;
  if (a === "manual") { wzMan = !wzMan; return wzDraw(true); }
  if (a === "repl") return;
  if (a === "cancel") { await ppost({ action: "qb_cancel" }); return wzPoll(); }
  if (a === "browse") {
    b.disabled = true; b.textContent = "PICK THE FILE…";
    const r = await ppost({ action: "qb_browse" });
    if (r.error) pnote("SETUP", r.error); else if (r.ok) pnote("SETUP", `Using qBittorrent ${r.version} from ${r.exe}`);
    return wzPoll().then(() => wzDraw(true));
  }
  if (a === "detected") { const r = await ppost({ action: "qb_detected" }); pnote("SETUP", r.ok ? `Connected to qBittorrent ${r.version}.` : r.error); return wzPoll(); }
  if (a === "install" || a === "configure" || a === "start") {
    const box = b.closest(".wiz"), v = box.querySelector(".wzvpn"), p = box.querySelector(".wzpwi");
    const wu = (WZ && WZ.webui) || {};
    if (a === "configure" && wu.enabled && wu.login && !wu.bypass && !wzRepl && !(p && p.value)) {
      pnote("SETUP", "Enter qBittorrent's Web UI password, or tick \"I don't know it\"."); if (p) p.focus(); return;
    }
    b.disabled = true;
    const r = await ppost({ action: "qb_" + a, vpn: v ? v.checked : false, password: p ? p.value : "", replace: a === "configure" && wzRepl });
    if (p) p.value = "";
    if (r.error) pnote("SETUP", r.error);
    if (!r.error) wzRun = true;
    return wzPoll();
  }
});
document.addEventListener("change", (e) => { if (e.target.classList && e.target.classList.contains("wzrepl")) { wzRepl = e.target.checked; wzDraw(true); } });
document.addEventListener("keydown", (e) => { if (e.key === "Enter" && e.target.classList && e.target.classList.contains("wzpwi")) { e.preventDefault(); const b = e.target.closest(".wiz").querySelector('[data-wz="configure"]'); if (b) b.click(); } });
document.addEventListener("toggle", (e) => { if (e.target.classList && e.target.classList.contains("wzdet") && e.target.open) wzPoll(); }, true);
function plusErr(s) {
  const box = $("err").querySelector("div");
  const want = !s.ok && !s.demo && /reach|login|rejected|refused|asked for a login/i.test(s.error || "");
  const has = box.querySelector(".wiz");
  if (want && !has) { box.classList.add("wide"); box.insertAdjacentHTML("beforeend", `<div class="wzhead">SET UP QBITTORRENT</div><div class="wiz"></div>`); setTimeout(wzPoll, 50); }
  if (!want && has) { box.classList.remove("wide"); box.querySelector(".wzhead").remove(); has.remove(); }
}

// the main script chose the starting view before this file loaded: start its feed now
plusView(view);
