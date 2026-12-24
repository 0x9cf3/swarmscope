// Updates: says when a newer version is out, and shows the download, the check and the restart.
"use strict";
let U = null, updAsked = "", updFast = null, updLeft = 0, updHtml = "";
const UPD_BUSY = ["download", "verify", "install", "restart"], updBusy = () => !!U && UPD_BUSY.includes(U.stage);
const updPc = () => U.size ? Math.min(100, Math.floor(U.got / U.size * 100)) : 0;

/** Every second with the rest of the news, and faster while an update runs */
function updNews(d) {
  if (!d || !d.now || window.updGone) return;
  if (U && U.now !== d.now) return void updReload();      // the new version answered
  const was = U && U.stage; U = d;
  if (was === "restart" && !updBusy()) updLeft = 0;
  if (U.stage === "restart" && !updLeft) updLeft = Date.now();
  if (updBusy() && !updFast) updFast = setInterval(async () => { const x = await pget("update"); if (x) updNews(x); }, 300);
  if (!updBusy() && updFast) { clearInterval(updFast); updFast = null; }
  updDraw();
  const busyNow = $("modal").classList.contains("on") || $("drawer").classList.contains("open") || /INPUT|TEXTAREA|SELECT/.test((document.activeElement || {}).tagName || "");
  if (U.new && U.ask && updAsked !== U.new && !updBusy() && !busyNow) { updAsked = U.new; updOpen(); }
  if (U.from && localStorage.getItem("ss.updated") !== U.from + ">" + U.now) { localStorage.setItem("ss.updated", U.from + ">" + U.now); pnote("UPDATED", `Seed the World is now version ${U.now}. You had ${U.from}.`); }
}
/** True while the app is restarting into the new version: not answering is normal then */
window.updAway = () => updLeft && Date.now() - updLeft < 60000;
/** The new version answers: load its pages, and its pictures instead of the saved ones */
window.updReload = async () => {
  if (window.updGone) return;
  window.updGone = true;      // this page is on its way out: the news is for the next one
  await Promise.all(["/world.json", "/icon.png", "/streetview.png"].map((u) => fetch(u, { cache: "reload" }).catch(() => 0)));
  location.reload();
};

function updBody() {
  const err = U.stage === "error", s = UPD_BUSY.indexOf(U.stage);
  const head = updBusy() ? U.stage === "restart" ? "Restarting…" : `Updating to ${esc(U.new)}` : err ? "The update didn't work" : U.new ? `Version ${esc(U.new)} is out` : "You have the newest version";
  const sub = `You're on ${esc(U.now)}${U.size ? ` · ${fmtB(U.size)} download` : ""}${U.new ? ` · <a href="${esc(U.page)}" target="_blank" rel="noopener">what's new</a>` : ""}`;
  const step = (i, t) => `<span class="${s > i ? "ok" : s === i ? "on" : ""}">${s > i ? "✔ " : ""}${t}</span>`;
  let h = `<div class="mhead"><img src="/icon.png" width="58" height="58" alt=""><div><div class="l-d" style="font-size:10.5px;letter-spacing:2px">UPDATE</div><div class="rank-n" style="font-size:26px">${head}</div><div class="l-d">${sub}</div></div></div>`;
  if (updBusy()) h += `<div class="updp${s ? " wait" : ""}"><b id="updPc"></b><div class="bar" role="progressbar" aria-valuemin="0" aria-valuemax="100"><i></i></div></div>
    <div class="updn"><span id="updGot"></span><span id="updSp" class="dn"></span><span id="updEta"></span></div>
    <div class="upds">${step(0, "DOWNLOAD")}${step(1, "CHECK")}${step(2, "INSTALL")}${step(3, "RESTART")}</div>`;
  if (err) h += `<p class="l-p">${esc(U.err)}</p>`;
  if (!updBusy() && U.new && !U.exe) return h + `<p>This copy runs from the source code. Get the new code with <b class="l-g">git pull</b> in its folder, then start it again.</p><div class="frow"><button class="btn" data-upd="later">LATER</button></div>`;
  if (!updBusy() && U.new) h += `<p class="l-d">It downloads here, checks the file, and restarts by itself. Your achievements, settings and torrents stay as they are.${S && S.ks && S.ks.armed ? " The kill switch doesn't watch for a few seconds while it restarts." : ""}</p>
    <div class="frow"><button class="btn updgo" data-upd="start">${err ? "TRY AGAIN" : "UPDATE NOW"}</button><button class="btn" data-upd="later">LATER</button></div>`;
  if (U.stage === "download") h += `<div class="frow"><button class="btn" data-upd="cancel"${U.stopping ? " disabled" : ""}>${U.stopping ? "STOPPING…" : "CANCEL"}</button></div>`;
  if (U.stage === "restart") h += `<p class="l-d" id="updWait"></p>`;
  return h;
}
function updDraw() {
  const b = $("updBtn"), pc = updPc();
  b.hidden = !U.new; b.classList.toggle("busy", updBusy());
  const t = U.stage === "download" ? `⬇ ${pc}%` : updBusy() ? "UPDATING…" : `⬇ UPDATE ${U.new || ""}`; if (b.textContent !== t) { b.textContent = t; if (window.fitSoon) fitSoon(); }
  const box = $("updBox");
  if (box) {
    const h = updBody(); if (h !== updHtml) { updHtml = h; box.innerHTML = h; }
    if (updBusy()) {
      const dl = U.stage === "download";
      $("updPc").textContent = pc + "%"; const bar = box.querySelector(".bar"); bar.firstElementChild.style.width = pc + "%"; bar.setAttribute("aria-valuenow", pc);
      $("updGot").textContent = dl ? `${fmtB(U.got)} of ${fmtB(U.size)}` : { verify: "Checking the file…", install: "Starting the new version…", restart: "Back in a moment…" }[U.stage];
      $("updSp").textContent = dl ? "↓ " + fmtR(U.speed) : ""; $("updEta").textContent = dl ? U.eta == null ? U.got ? "waiting for GitHub…" : "connecting…" : `${fmtDur(Math.ceil(U.eta))} left` : "";
      if ($("updWait")) $("updWait").textContent = updLeft && Date.now() - updLeft > 60000 ? "It's taking longer than it should. If nothing happens, start Seed the World again from where you saved it." : "This window reloads by itself.";
    }
  }
  const c = $("updCard"); if (c) redraw(c, updCard());
}
/** Settings → Updates */
function updCard() {
  if (!U) return "";
  if (U.demo) return `<h4>◆ UPDATES</h4><p class="sub">You're on ${esc(U.now)}. The demo doesn't update itself.</p>`;
  return `<h4>◆ UPDATES<span class="r">${U.new ? `<button class="btn yel" data-upd="open">${updBusy() ? "SHOW" : "UPDATE TO " + esc(U.new)}</button>` : `<button class="btn" data-upd="check"${U.checking ? " disabled" : ""}>${U.checking ? "CHECKING…" : "CHECK NOW"}</button>`}</span></h4>
    <div class="kv"><div>version</div><div>${esc(U.now)} ${U.new ? `<span class="l-y">· ${esc(U.new)} is out</span>` : U.checked && !U.check_err ? `<span class="l-g">· the newest</span>` : ""}</div><div>last check</div><div>${U.check_err ? `<span class="l-p">${esc(U.check_err)}</span>` : U.checked ? ago(U.checked) : "not yet"}</div></div>
    ${sw("updauto", U.auto, "Look for new versions", "Asks GitHub when Seed the World starts and every 6 hours. Nothing is downloaded until you click update.")}`;
}
function updOpen() { updHtml = ""; openBox(`<div id="updBox"></div>`); updDraw(); }
async function updDo(what, more) { const r = await ppost({ action: "update", do: what, ...more }); if (r.error) pnote("UPDATE", r.error); else updNews(r); return r; }
document.addEventListener("click", async (e) => {
  const b = e.target.closest("[data-upd]"), a = b && b.dataset.upd, t = e.target.closest('[data-sw="updauto"]');
  if (t) return void updDo("auto", { on: !U.auto });
  if (!b || b.disabled || !U) return;
  if (a === "open") return updOpen();
  if (a === "check") { U.checking = true; updDraw(); const r = await updDo("check"); if (!r.error && !r.new && !r.check_err) pnote("UPDATE", `${r.now} is the newest version.`); return; }
  if (a === "later") closeModal();
  updDo(a);
});
$("updBtn").onclick = () => { if (U) updOpen(); };
if (S) updNews(S.upd);   // the first news came before this file did
