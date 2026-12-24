// Customize: colours, sizes and fonts for the whole app, part by part. Loaded before the page draws, so your look is
// there from the first frame. Saved on this PC only (localStorage "ss.look").
// Every colour goes through inks(): text that would be hard to read on its background is nudged until it isn't.
"use strict";
const LK_KEY = "ss.look";
const THEME_BASE = { netrunner: {}, amber: { g: "#ffb000", g2: "#d18f00", cyan: "#ffd27a" }, ice: { g: "#5ad1ff", g2: "#2fa6d6", cyan: "#9be7ff" },
  synth: { g: "#ff5ecf", g2: "#c93fa1", cyan: "#8f7bff" }, mono: { g: "#e6e6e6", g2: "#a8a8a8", cyan: "#c8c8c8", orange: "#bdbdbd", yellow: "#f2f2f2" } };
const LK_BASE = { g: "#3dff9e", g2: "#00d27a", cyan: "#2ee6ff", yellow: "#ffd23f", pink: "#ff2e6a", blue: "#4fb4ff", orange: "#ff8a1f", purple: "#b48cff",
  text: "#cfe8ef", white: "#f2fbff", soft: "#a9c7d1", dim: "#5d7f8e", faint: "#4d7383", tsoft: "#c8b98a", bg: "#02060b", card: "#06121b", line: "#15525a" };
// EVERYTHING: key, label, what it's for
const LK_COLORS = [["g", "Accent", "active tabs, headings, switches"], ["cyan", "Second accent", "bars, host names"], ["yellow", "Highlight", "unlocks, filters"],
  ["pink", "Danger", "alerts, bans, plaintext"], ["white", "Bright text", "names and numbers"], ["text", "Text", "normal text"], ["dim", "Muted text", "labels and hints"],
  ["blue", "Download", "↓ speeds"], ["orange", "Upload", "↑ speeds"], ["bg", "Background", "behind everything"], ["card", "Cards", "boxes and panels"], ["line", "Lines", "borders"]];
// GLOBE: colours the canvas draws with
const GC_BASE = { ocean: "#1a6fe0", land: "#14407a", been: "#1c6e84", conn: "#28a08c", share: "#50ffb4", border: "#46ebff", arc: "#ff8c28", in: "#50dcff", out: "#ff8c1e", peer: "#ff4fd8", seed: "#ffd23f", you: null, label: "#d8ffec" };
const LK_GLOBE = [["ocean", "Ocean"], ["land", "Land"], ["been", "Countries in your passport"], ["conn", "Connected countries"], ["share", "Sharing right now"], ["border", "Borders"],
  ["arc", "Connection arcs"], ["in", "Data coming in"], ["out", "Data going out"], ["peer", "Peers"], ["seed", "Seeds"], ["you", "You"], ["label", "Country labels"]];
const LK_SHOW = [["glow", "Glow on countries you're sharing with", true], ["labels", "Country labels", true], ["stars", "Stars", true], ["night", "Day and night line", true], ["ring", "Compass ring", true],
  ["spin", "Turn slowly when idle", true], ["grid", "Latitude and longitude lines", false], ["scan", "Old-screen scanlines (whole app)", false]];
// PARTS: id, name, CSS selector. surf = the background it brings along; floats = it sits on whatever is behind it.
// Rules are written in this order, so parts inside other parts come later.
const CARD_SEL = ".card, .np, .rc, .kpi, .gs, .gt, .tcard, .chal, .stile, .asum > div, .wzc, .rule, #wmodes, .ppcover";
const lkIn = (sel) => [[sel, "page"], [`:is(${CARD_SEL}) :is(${sel})`, "cards"], [`.rc :is(${sel})`, "rail"], [`#term :is(${sel})`, "term"], [`#top :is(${sel})`, "top"], [`#drawer :is(${sel})`, "drawer"], [`#modalBox :is(${sel})`, "win"]];
const LK_PARTS = [
  { id: "brand", n: "Name", sel: ".brand", on: "head", zoom: ".brand" },
  { id: "top", n: "Top bar", sel: "#top", surf: "head", size: "header, .fbar" },
  { id: "tabs", n: "Tabs", sel: "nav#tabs", surf: "chrome", size: "nav#tabs" },
  { id: "search", n: "Search", sel: "#gs, #gsRes", surf: "pop", zoom: "#gs, #gsRes" },
  { id: "term", n: "Terminal", sel: "#term", surf: "chrome", size: "#log, .th" },
  { id: "page", n: "Pages", sel: ".hview", surf: "page", size: ".hview" },
  { id: "cards", n: "Cards and boxes", sel: CARD_SEL, surf: "card", zoom: ".card, .np, .kpi, .gs, .gt, .tcard, .chal, .stile, .asum > div" },
  { id: "rail", n: "World side panel", sel: ".rc", surf: "card", size: "#rail > *" },
  { id: "meter", n: "Globe meter", sel: "#gmeter", surf: "pop", size: "#gmeter" },
  { id: "drawer", n: "Connection details", sel: "#drawer", surf: "pop", size: "#drawer" },
  { id: "win", n: "Windows", sel: "#modalBox", surf: "pop", size: "#modalBox" },
  { id: "tip", n: "Hover tips", sel: "#tip", surf: "pop", size: "#tip > *" },
  { id: "pop", n: "Pop-ups", sel: ".toast, .toast.red, .toast.green, .toast.cyan", surf: "toast", acc: ["yellow", "cyan", "g"], size: ".toast", more: ".toast.red .d, .toast.green .d, .toast.cyan .d{color:var(--tsoft)}" },
  { id: "ach", n: "Achievements", sel: ".ach, .lach, .rcv", surf: "card", zoom: ".ach, .lach, .rcv" },
  { id: "stamps", n: "Passport stamps", sel: ".stamp", surf: "card", zoom: ".stamp" },
  { id: "heads", n: "Headings", sel: "h3.sect, .card h4, .np h4, .sec2 h4, .rh", floats: [["h3.sect", "page"], ["#drawer h3.sect, .sec2 h4", "drawer"], ["#modalBox h3.sect", "win"], [".card h4, .np h4", "cards"], [".rh", "rail"]], zoom: "h3.sect, .card h4, .np h4, .sec2 h4, .rh", tcol: "g" },
  { id: "tables", n: "Tables", sel: "table.pt", floats: lkIn("table.pt"), zoom: "table.pt" },
  { id: "btns", n: "Buttons", sel: ".btn, .chip, .dbtn", floats: lkIn(".btn, .chip, .dbtn"), zoom: ".btn, .chip, .dbtn" },
  { id: "labels", n: "Globe labels", canvas: 1 },
  { id: "menu", hidden: 1, sel: "#torMenu", surf: "pop" }, { id: "err", hidden: 1, sel: "#err > div", surf: "err" },
];
const LK_PART = Object.fromEntries(LK_PARTS.map((p) => [p.id, p]));
const LK_FONTS = ["Cascadia Mono", "Consolas", "Courier New", "Lucida Console", "Segoe UI", "Bahnschrift", "Arial", "Verdana", "Tahoma", "Trebuchet MS", "Georgia", "Times New Roman", "Comic Sans MS", "Ink Free"];
const SZ_MIN = 80, SZ_MAX = 160;

// ------------------------------------------------------------------ colour maths
const lkHex = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
const lkStr = (c) => "#" + c.map((v) => Math.max(0, Math.min(255, Math.round(v))).toString(16).padStart(2, "0")).join("");
const lkMix = (a, b, t) => { const x = lkHex(a), y = lkHex(b); return lkStr(x.map((v, i) => v + (y[i] - v) * t)); };
const lkLum = (h) => { const [r, g, b] = lkHex(h).map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
const lkCon = (a, b) => { const x = lkLum(a), y = lkLum(b); return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); };
const lkDark = (bg) => lkCon("#ffffff", bg) >= lkCon("#000000", bg);   // does white text read better here?
/** The closest version of fg that has at least `min` contrast on bg. */
function lkReadable(fg, bg, min) {
  if (lkCon(fg, bg) >= min) return fg;
  const to = lkCon("#ffffff", bg) >= lkCon("#000000", bg) ? "#ffffff" : "#000000";
  for (let t = 0.05; t < 1; t += 0.05) { const c = lkMix(fg, to, t); if (lkCon(c, bg) >= min) return c; }
  return to;
}
const LK_MIN = { text: 4.5, white: 4.5, soft: 4.5, tsoft: 4.5, dim: 3.7, faint: 2.9, g: 3.5, g2: 3.3, cyan: 3.5, yellow: 3.5, pink: 3.6, blue: 3.5, orange: 3.5, purple: 3.5 };

// ------------------------------------------------------------------ what's saved
const lkNew = () => ({ c: {}, globe: {}, show: {}, parts: {}, font: "", size: 100 });
const lkFont = (f) => String(f || "").replace(/[^\p{L}\p{N} _-]/gu, "").trim().slice(0, 48);
function lkClean(d) {
  const o = lkNew(), hex = (v) => typeof v === "string" && /^#[0-9a-f]{6}$/i.test(v), sz = (v) => Math.max(SZ_MIN, Math.min(SZ_MAX, Math.round(+v) || 100));
  if (!d || typeof d !== "object") return o;
  for (const [k] of LK_COLORS) if (hex((d.c || {})[k])) o.c[k] = d.c[k];
  for (const [k] of LK_GLOBE) if (hex((d.globe || {})[k])) o.globe[k] = d.globe[k];
  for (const [k] of LK_SHOW) if (typeof (d.show || {})[k] === "boolean") o.show[k] = d.show[k];
  for (const p of LK_PARTS) { const x = !p.hidden && (d.parts || {})[p.id]; if (!x) continue; const y = {};
    for (const k of ["a", "t", "b"]) if (hex(x[k])) y[k] = x[k];
    if (x.s && sz(x.s) !== 100) y.s = sz(x.s); if (lkFont(x.f)) y.f = lkFont(x.f); if (Object.keys(y).length) o.parts[p.id] = y; }
  o.font = lkFont(d.font); o.size = sz(d.size);
  return o;
}
let LOOK = (() => { try { return lkClean(JSON.parse(localStorage.getItem(LK_KEY))); } catch (e) { return lkNew(); } })();
const LOOK_FONT = (id) => { const f = (LOOK.parts[id] || {}).f; return f ? `"${f}", monospace` : ""; };
const lkTheme = () => THEME_BASE[localStorage.getItem("ss.theme")] || {};

// ------------------------------------------------------------------ canvas side
const GS = { glow: true, labels: true, stars: true, night: true, ring: true, spin: true, grid: false, label: 1 };
let gcRGB = {};
/** Globe colour as rgba(): k = key in LK_GLOBE, a = opacity, m = brightness */
function gc(k, a = 1, m = 1) {
  const c = gcRGB[k] || (gcRGB[k] = lkHex(LOOK.globe[k] || GC_BASE[k] || LOOK.c.g || lkTheme().g || LK_BASE.g));
  return `rgba(${Math.round(c[0] * m)},${Math.round(c[1] * m)},${Math.round(c[2] * m)},${a})`;
}
const OCEAN = () => LOOK.globe.ocean ? [1, .6, .3, .12].map((m) => gc("ocean", 1, m)) : ["#1a6fe0", "#0b3f97", "#04194a", "#020a20"];

// ------------------------------------------------------------------ CSS side
let lkFix = {};   // part id -> [[label, asked, used]] for the note under the controls
function lkSurf(name) {   // the background a part sits on, after your own background and card colours
  const c = LOOK.c, P = LOOK.parts, own = (id) => (P[id] || {}).b, bg = c.bg || LK_BASE.bg, dark = lkDark(bg), lift = (t) => lkMix(bg, dark ? "#ffffff" : "#000000", t);
  if (name === "bg") return bg;
  if (name === "page") return own("page") || bg;
  if (name === "card") return own("cards") || c.card || (c.bg ? lift(.06) : LK_BASE.card);
  if (name === "head") return own("top") || (c.bg ? lift(.09) : "#0a1a2b");
  if (name === "chrome") return own("tabs") || (c.bg ? lift(.03) : "#040b14");
  if (name === "toast") return "#141000";
  if (name === "err") return "#12040a";
  return c.bg ? lift(.04) : "#030b12";   // pop
}
/** A decorative colour, readable on the part it is used in */
const lkBg = (id) => (LOOK.parts[id] || {}).b || lkSurf(LK_PART[id].surf || "card"), lkInk = (c, id) => lkReadable(c, lkBg(id), 3.7);
/** Every text colour for one background, each one readable on it */
function lkInks(col, bg, moved, note, id) {
  const v = {};
  for (const k in LK_MIN) { v["--" + k] = lkReadable(col[k], bg, LK_MIN[k]); if (note && note[k] && v["--" + k] !== col[k]) (lkFix[id] = lkFix[id] || []).push([note[k], col[k], v["--" + k]]); }
  for (const [on, k, dk] of [["--ong", "--g", "#001a0d"], ["--ony", "--yellow", "#1a1400"], ["--ono", "--orange", "#1a0c00"], ["--onp", "--pink", "#1a0006"]]) v[on] = lkCon(dk, v[k]) > lkCon("#ffffff", v[k]) * (k === "--pink" ? 1.6 : 1) ? dk : "#ffffff";
  if (moved) { const dark = lkDark(bg);
    v["--field"] = lkMix(bg, dark ? "#000000" : "#ffffff", .55); v["--track"] = lkMix(bg, v["--text"], .16);
    v["--shade"] = dark ? "rgba(0,0,0,.25)" : "rgba(0,0,0,.05)";
    v["--line2"] = col.lined ? col.line : lkMix(bg, v["--g"], .34); v["--line"] = lkMix(v["--line2"], bg, .4); }
  return v;
}
const lkDecl = (v) => Object.entries(v).map(([k, x]) => `${k}:${x}`).join(";");
function applyLook() {
  const L = LOOK, root = document.documentElement, css = []; lkFix = {}; gcRGB = {};
  const base = Object.assign({}, LK_BASE, lkTheme(), L.c);
  if (L.c.g) base.g2 = lkMix(L.c.g, "#000000", .2);
  if (L.c.text) base.soft = lkMix(L.c.text, lkSurf("bg"), .15);
  base.lined = !!L.c.line;
  const any = Object.keys(L.c).length > 0 || LK_PARTS.some((p) => { const x = L.parts[p.id]; return x && (x.a || x.t || x.b); });
  const k = L.size / 100, zs = (id) => ((L.parts[id] || {}).s || 100) / 100, zc = (z) => Math.max(SZ_MIN / 100, Math.min(1.8, z));
  if (any) {
    const names = Object.fromEntries(LK_COLORS.map(([a, b]) => [a, L.c[a] ? b : ""])), v = lkInks(base, lkSurf("bg"), !!(L.c.bg || L.c.line), names, "all");
    if (L.c.bg) Object.assign(v, { "--bg": L.c.bg, "--page": L.c.bg, "--head": lkSurf("head"), "--chrome": lkSurf("chrome"), "--pop": lkSurf("pop"), "--panel": lkSurf("pop"), "--sky1": lkMix(L.c.bg, "#0b2a45", .08), "--sky2": L.c.bg });
    if (L.c.bg || L.c.card) v["--card"] = lkSurf("card");
    css.push(`html:root[data-theme]{${lkDecl(v)}}`);
  }
  if (L.font) css.push(`:root{--mono:"${L.font}", "Cascadia Mono", Consolas, monospace}`);
  const at = (sel) => sel.split(",").map((x) => "html " + x.trim()).join(",");
  for (const p of LK_PARTS) {
    if (p.canvas) continue;
    const x = L.parts[p.id] || {}, own = x.a || x.t || x.b, pv = p.hidden ? "" : ",html .pv-" + p.id;
    const inks = (bg, id) => {   // this part's colours, readable on bg
      const col = Object.assign({}, base), A = p.acc || ["g"], d = [];
      if (x.t) { col.text = col.white = x.t; col.soft = col.tsoft = lkMix(x.t, bg, .15); col.dim = lkMix(x.t, bg, .38); col.faint = lkMix(x.t, bg, .5); if (p.tcol) col[p.tcol] = x.t; }
      if (x.a) { for (const a of A) col[a] = x.a; col.g2 = lkMix(x.a, "#000000", .2); }
      const moved = !!(x.b || L.c.bg || L.c.card || L.c.line), v = lkInks(col, bg, moved, p.tcol ? { [p.tcol]: x.t ? "Text" : "" } : { text: x.t ? "Text" : "", [A[0]]: x.a ? "Accent" : "" }, id);
      if (x.b) Object.assign(v, { "--card": x.b, "--page": x.b, "--pop": x.b, "--head": x.b, "--chrome": x.b }); else if (moved && p.surf) v["--page"] = v["--pop"] = bg;
      d.push(lkDecl(v), `color:var(--${p.tcol || "text"})`); if (x.b) d.push(`background:${x.b}`);
      return d.join(";");
    };
    if (any && p.surf) { css.push(`${at(p.sel)}${pv}{${inks(x.b || lkSurf(p.surf), p.id)}}`); if (x.b && p.more) css.push(at(p.more.split("{")[0]) + "{" + p.more.split("{")[1]); }
    else if (own && p.floats && !x.b) for (const [sel, on] of p.floats) css.push(`${/:is/.test(sel) ? "html " + sel : at(sel)}{${inks(lkBg(on), on === "cards" ? p.id : "")}}`);
    else if (own) css.push(`${at(p.sel)}${pv}{${inks(x.b || lkSurf(p.on || "card"), p.id)}}`);
    if (x.f) css.push(`${at(p.sel)}${pv}{font-family:"${x.f}", "Cascadia Mono", Consolas, monospace}`);
    if (p.zoom && zs(p.id) !== 1) css.push(`${at(p.zoom)}{zoom:${zs(p.id)}}`);
    if (p.size) { const z = zc(k * zs(p.id)); if (z !== 1) css.push(`${p.size}{zoom:${z}}`); if (z !== 1 && p.id === "win") css.push(`#modal #modalBox{max-width:calc(96vw / ${z});max-height:calc(90vh / ${z})}`); if (z !== 1 && p.id === "drawer") css.push(`#drawer{max-width:calc(100% / ${z})}`); if (zs(p.id) !== 1) css.push(`html .pv-${p.id}{zoom:${zs(p.id)}}`); }
  }
  if (k !== 1) css.push(`#legend > *, #wmodes > *{zoom:${zc(k)}}`);   // the box itself is placed next to the side panel, so only what's inside grows
  const rw = Math.round(262 * zc(k * zs("rail"))); if (rw !== 262) css.push(`:root{--railw:${rw}px}`);
  let st = document.getElementById("lookCss"); if (!st) { st = document.createElement("style"); st.id = "lookCss"; }
  st.textContent = css.join("\n"); document.head.appendChild(st);   // last in <head>, so it wins over the stylesheets
  for (const [id, , def] of LK_SHOW) if (id !== "scan") GS[id] = L.show[id] == null ? def : L.show[id];
  GS.label = zc(k * zs("labels"));
  root.classList.toggle("scan", !!L.show.scan);
  if (typeof monoF !== "undefined") monoF = null;
  if (typeof renderLegend === "function" && document.getElementById("legend")) renderLegend();
  if (window.fitSoon) fitSoon();
}
function lkSave() { try { localStorage.setItem(LK_KEY, JSON.stringify(LOOK)); } catch (e) {} }
function lkReset() {
  LOOK = lkNew(); lkOther = {}; lkSave(); localStorage.removeItem("ss.theme"); document.documentElement.dataset.theme = "netrunner"; applyLook(); lkDraw();
  document.querySelectorAll("#v12 [data-thm]").forEach((b) => b.classList.toggle("on", b.dataset.thm === "netrunner"));
}
document.documentElement.dataset.theme = localStorage.getItem("ss.theme") || "netrunner";
applyLook();
// always works, whatever the colours: Ctrl+Shift+0 goes back to the original look
addEventListener("keydown", (e) => { if (e.ctrlKey && e.shiftKey && e.code === "Digit0") { e.preventDefault(); lkReset(); } }, true);

// ------------------------------------------------------------------ Settings → Customize
let lkSel = "all", lkOther = {};
const lkChanged = (id) => id === "all" ? Object.keys(LOOK.c).length || LOOK.font || LOOK.size !== 100 : id === "globe" ? Object.keys(LOOK.globe).length || Object.keys(LOOK.show).length : !!LOOK.parts[id];
function lkInstalled(f) {
  const x = document.createElement("canvas").getContext("2d"), w = (s) => { x.font = "40px " + s; return x.measureText("mmwwiill10Qg@").width; };
  return ["monospace", "serif"].some((b) => w(`"${f}", ${b}`) !== w(b));
}
function lkRow(path, label, val, def, hint) {
  return `<div class="lkr"><input type="color" data-lk="${path}" value="${val || def}" aria-label="${esc(label)}"><div><b>${esc(label)}</b>${hint ? `<small>${esc(hint)}</small>` : ""}</div>
    <code data-lkhex="${path}">${val || def}</code><button class="lkx" data-lkdel="${path}" title="Back to the original"${val ? "" : " hidden"}>↺</button></div>`;
}
function lkSize(path, v) { return `<div class="lkr lks"><span>Size</span><input type="range" min="${SZ_MIN}" max="${SZ_MAX}" step="5" data-lk="${path}" value="${v || 100}" aria-label="Size"><code data-lkhex="${path}">${v || 100}%</code></div>`; }
function lkFontRow(path, f) {
  const other = lkOther[path] || (f && !LK_FONTS.includes(f));
  return `<div class="lkr lks"><span>Font</span><select data-lk="${path}" aria-label="Font"><option value="">${path === "font" ? "Cascadia Mono (original)" : "Same as everything"}</option>${LK_FONTS.map((x) => `<option value="${x}"${x === f && !other ? " selected" : ""} style="font-family:'${x}'">${x}</option>`).join("")}<option value="*"${other ? " selected" : ""}>Another font on this PC…</option></select></div>
    ${other ? `<div class="lkr lks"><span></span><input type="text" data-lkfont="${path}" value="${esc(f || "")}" placeholder="type its name, e.g. Fira Code" aria-label="Font name"></div>` : ""}`;
}
function lkControls() {
  if (lkSel === "all") { const b = Object.assign({}, LK_BASE, lkTheme()); return `<div class="lkg">${LK_COLORS.map(([k, n, h]) => lkRow("c." + k, n, LOOK.c[k], b[k], h)).join("")}</div>${lkSize("size", LOOK.size)}${lkFontRow("font", LOOK.font)}`; }
  if (lkSel === "globe") return `<div class="lkg">${LK_GLOBE.map(([k, n]) => lkRow("globe." + k, n, LOOK.globe[k], GC_BASE[k] || LOOK.c.g || lkTheme().g || LK_BASE.g)).join("")}</div>
    <div class="lkshow">${LK_SHOW.map(([k, n, def]) => sw("lk:" + k, LOOK.show[k] == null ? def : LOOK.show[k], n, "")).join("")}</div>`;
  const p = LK_PART[lkSel], x = LOOK.parts[lkSel] || {}, b = Object.assign({}, LK_BASE, lkTheme(), LOOK.c), P = "parts." + lkSel + ".";
  if (p.canvas) return `<p class="sub">Their colour is under <a data-lksel="globe">Globe</a>.</p>${lkSize(P + "s", x.s)}${lkFontRow(P + "f", x.f)}`;
  return `<div class="lkg">${p.tcol ? "" : lkRow(P + "a", "Accent", x.a, b[(p.acc || ["g"])[0]])}${lkRow(P + "t", "Text", x.t, p.tcol ? b[p.tcol] : b.text)}${lkRow(P + "b", "Background", x.b, lkSurf(p.surf || p.on || "card"))}</div>${lkSize(P + "s", x.s)}${lkFontRow(P + "f", x.f)}`;
}
function lkSample() {
  if (lkSel === "globe" || lkSel === "labels") return `<canvas id="lkGlobe" aria-label="Live globe preview"></canvas>`;
  const body = lkSel === "brand" ? `<div class="brand"><b>SEE</b>D THE WORLD</div>` : lkSel === "tabs" ? `<button class="tab on"><b>1</b>WORLD</button><button class="tab"><b>2</b>PEERS</button>`
    : lkSel === "tables" ? `<table class="pt"><thead><tr><th>COUNTRY</th><th>CITY</th></tr></thead><tbody><tr><td class="l-w">Portugal</td><td>Lisbon</td></tr><tr><td class="l-w">Kenya</td><td class="l-d">Nairobi</td></tr></tbody></table>`
    : lkSel === "btns" ? `<button class="btn">BUTTON</button> <button class="btn yel">SAVE</button> <button class="chip on">ON</button> <button class="chip">OFF</button>`
    : `<h4>◆ HEADING</h4><div><b class="l-w">Lisbon, Portugal</b> is sharing with you</div><div class="l-d">muted text · 5,241 km away</div>
       <div><span class="dn">↓ 4.2 MiB/s</span> <span class="up">↑ 1.1 MiB/s</span> <span class="l-g">✔ safe</span> <span class="l-p">✖ danger</span> <span class="l-y">★ unlocked</span></div><div><button class="btn">BUTTON</button> <button class="chip on">ON</button></div>`;
  const p = LK_PART[lkSel], bare = lkSel === "btns" || lkSel === "brand" || lkSel === "tables";
  return `<div class="lkpv${p && !bare && !["heads"].includes(lkSel) ? " pv-" + lkSel : ""}${lkSel === "heads" || lkSel === "cards" ? " card" : ""}"${p ? ` style="--lkb:${lkSurf(p.surf || p.on || "card")}"` : ` style="--lkb:var(--card)"`}>${body}</div>`;
}
function lkNote() {
  const f = lkFix[lkSel], miss = [["font", LOOK.font], ...Object.entries(LOOK.parts).map(([k, x]) => ["parts." + k + ".f", x.f])].find(([k, v]) => v && (k === "font" ? "all" : k.split(".")[1]) === lkSel && !lkInstalled(v));
  return (f ? f.map(([n, a, b]) => `<div class="l-y">${esc(n)} ${a} would be hard to read here, so it shows as ${b}.</div>`).join("") : "") + (miss ? `<div class="l-y">"${esc(miss[1])}" isn't installed on this PC, so the standard font shows instead.</div>` : "");
}
function lookHTML() {
  const tab = (id, n) => `<button class="chip${id === lkSel ? " on" : ""}" data-lksel="${id}">${n}${lkChanged(id) ? " •" : ""}</button>`;
  return `<div class="card" id="lkBox"><h4>◆ CUSTOMIZE<span class="r"><button class="btn red lksafe" data-lkreset>RESET THE WHOLE LOOK</button></span></h4>
    <p class="sub">Pick a part, change its colours, size or font, and see it straight away. Text is kept readable whatever you choose. If you ever get lost, <b class="l-w">Ctrl + Shift + 0</b> brings the original look back.</p>
    <div class="lktabs">${tab("all", "EVERYTHING")}${tab("globe", "GLOBE")}${LK_PARTS.filter((p) => !p.hidden).map((p) => tab(p.id, esc(p.n.toUpperCase()))).join("")}</div>
    <div class="lkmain"><div>${lkControls()}<div id="lkNote">${lkNote()}</div>
      <button class="btn" data-lkpart${lkChanged(lkSel) ? "" : " disabled"}>↺ RESET ${esc(lkSel === "all" ? "EVERYTHING'S COLOURS, SIZE AND FONT" : (lkSel === "globe" ? "GLOBE" : LK_PART[lkSel].n.toUpperCase()))}</button></div>
      <div class="lkprev"><div class="l-d sl">PREVIEW</div>${lkSample()}</div></div></div>`;
}
function lkDraw() { const b = document.getElementById("lkBox"); if (b) { b.outerHTML = lookHTML(); lkGlobe(); } }
function lkSet(path, v) {
  const k = path.split(".");
  if (k.length === 1) LOOK[k[0]] = v == null ? (k[0] === "size" ? 100 : "") : v;
  else if (k.length === 2) { if (v == null) delete LOOK[k[0]][k[1]]; else LOOK[k[0]][k[1]] = v; }
  else { const o = LOOK.parts[k[1]] || (LOOK.parts[k[1]] = {}); if (v == null || v === "" || (k[2] === "s" && v === 100)) delete o[k[2]]; else o[k[2]] = v; if (!Object.keys(o).length) delete LOOK.parts[k[1]]; }
  applyLook(); lkSave();
}
document.addEventListener("input", (e) => {
  const t = e.target, p = t.dataset && t.dataset.lk;
  if (t.dataset && t.dataset.lkfont) { lkSet(t.dataset.lkfont, lkFont(t.value)); $("lkNote").innerHTML = lkNote(); return; }
  if (!p || t.tagName === "SELECT") return;
  lkSet(p, t.type === "range" ? +t.value : t.value);
  const h = document.querySelector(`[data-lkhex="${p}"]`), x = document.querySelector(`[data-lkdel="${p}"]`), b = document.querySelector("[data-lkpart]");
  if (h) h.textContent = t.type === "range" ? t.value + "%" : t.value; if (x) x.hidden = false; if (b) b.disabled = !lkChanged(lkSel);
  const tab = document.querySelector(`#lkBox [data-lksel="${lkSel}"]`); if (tab) tab.textContent = tab.textContent.replace(/ •$/, "") + (lkChanged(lkSel) ? " •" : "");
  $("lkNote").innerHTML = lkNote();
});
document.addEventListener("change", (e) => {
  const t = e.target; if (!t.dataset || !t.dataset.lk || t.tagName !== "SELECT") return;
  const p = t.dataset.lk; lkOther[p] = t.value === "*"; lkSet(p, t.value === "*" ? "" : t.value); t.blur(); lkDraw();
});
document.addEventListener("click", (e) => {
  const at = (a) => e.target.closest && e.target.closest(`[${a}]`); let x;
  if ((x = at("data-lksel"))) { lkSel = x.dataset.lksel; return lkDraw(); }
  if ((x = at("data-lkdel"))) { lkSet(x.dataset.lkdel, null); return lkDraw(); }
  if (at("data-lkreset")) { if (confirm("Put every colour, size, font and the theme back to the original?")) lkReset(); return; }
  if ((x = at("data-lkpart")) && !x.disabled) {
    if (lkSel === "all") { LOOK.c = {}; LOOK.font = ""; LOOK.size = 100; delete lkOther.font; } else if (lkSel === "globe") { LOOK.globe = {}; LOOK.show = {}; } else { delete LOOK.parts[lkSel]; delete lkOther["parts." + lkSel + ".f"]; }
    applyLook(); lkSave(); return lkDraw();
  }
  if ((x = at("data-sw")) && x.dataset.sw.startsWith("lk:")) { const id = x.dataset.sw.slice(3), def = LK_SHOW.find((s) => s[0] === id)[2], now = LOOK.show[id] == null ? def : LOOK.show[id];
    lkSet("show." + id, !now === def ? null : !now); lkDraw(); }
});
/** Open Settings with one part picked (used by the search box) */
function lkGo(id) { lkSel = id; lkDraw(); }
// the real globe, drawn small, while you pick its colours
let lkRAF = 0;
function lkGlobe() {
  cancelAnimationFrame(lkRAF);
  const step = (t) => {
    const c = document.getElementById("lkGlobe"); if (!c || view !== 12) return;
    const w = c.clientWidth, h = c.clientHeight, dpr = Math.min(2, devicePixelRatio || 1);
    if (w && h) {
      if (c.width !== Math.round(w * dpr)) { c.width = Math.round(w * dpr); c.height = Math.round(h * dpr); }
      const keep = [ctx, CW, CH, G.zoom, G.inv, G.R, hits, mouse.in], x = c.getContext("2d");
      try { ctx = x; CW = w; CH = h; G.zoom = 1; mouse.in = false; x.setTransform(dpr, 0, 0, dpr, 0, 0); x.clearRect(0, 0, w, h); drawGlobe(t, 0.016); }
      finally { [ctx, CW, CH, G.zoom, G.inv, G.R, hits, mouse.in] = keep; }
    }
    lkRAF = requestAnimationFrame(step);
  };
  lkRAF = requestAnimationFrame(step);
}
