"use strict";
/* mediasorter web UI: a small dependency-free SPA over /api. */

const CSRF = document.querySelector('meta[name="csrf"]').content;
const AUTH = document.querySelector('meta[name="auth"]').content === "on";
const $ = (s, el = document) => el.querySelector(s);
const view = $("#view");

// ---------------------------------------------------------------- utils
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
async function api(path, opts = {}) {
  const o = { ...opts, headers: { ...(opts.headers || {}) } };
  if (o.method && o.method !== "GET") o.headers["X-CSRF-Token"] = CSRF;
  if (o.json) { o.body = JSON.stringify(o.json); o.headers["Content-Type"] = "application/json"; delete o.json; }
  const r = await fetch(path, o);
  if (r.status === 401) { location.href = "/login"; throw new Error("signed out"); }
  if (!r.ok) { let d = r.statusText; try { d = (await r.json()).detail || d; } catch (e) {} throw new Error(d); }
  return r.json();
}
function ago(ts) {
  if (!ts) return "never";
  const s = Math.max(0, Date.now() / 1000 - ts);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  return new Date(ts * 1000).toLocaleDateString(undefined, { day: "numeric", month: "short" });
}
function toast(msg, err = false) {
  const t = document.createElement("div");
  t.className = "toast" + (err ? " err" : "");
  t.setAttribute("role", "status");
  t.textContent = msg;
  document.body.append(t);
  setTimeout(() => t.remove(), 3200);
}
const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;
const lastPart = (p, n = 2) => String(p).split("/").filter(Boolean).slice(-n).join("/");

// ---------------------------------------------------------------- icons & placeholders
const ICON = {
  video: '<path d="M4 6h11v12H4z"/><path d="M15 10l5-3v10l-5-3"/>',
  photos: '<rect x="3" y="5" width="18" height="14" rx="2"/><circle cx="9" cy="10" r="2"/><path d="M21 16l-5-5-8 8"/>',
  music: '<path d="M9 18V5l11-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="17" cy="16" r="3"/>',
  podcasts: '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/>',
  books: '<path d="M4 5a2 2 0 0 1 2-2h13v16H6a2 2 0 0 0-2 2z"/><path d="M4 19V5"/>',
  documents: '<path d="M6 3h9l4 4v14H6z"/><path d="M14 3v5h5M9 13h6M9 17h6"/>',
  games: '<rect x="2" y="7" width="20" height="10" rx="4"/><path d="M7 10v4M5 12h4M16 11v.01M18 13v.01"/>',
  software: '<rect x="3" y="4" width="18" height="14" rx="2"/><path d="M8 21h8M12 18v3"/>',
  adult: '<circle cx="12" cy="12" r="9"/><path d="M8 12h8"/>',
  review: '<path d="M4 4h16v12H8l-4 4z"/><path d="M12 8v3M12 13.5v.01"/>',
  other: '<path d="M6 3h9l4 4v14H6z"/>',
  arrow: '<path d="M5 12h14M13 6l6 6-6 6"/>',
  close: '<path d="M6 6l12 12M18 6L6 18"/>',
  folder: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
  up: '<path d="M12 19V5M6 11l6-6 6 6"/>',
  more: '<circle cx="5" cy="12" r="1.2"/><circle cx="12" cy="12" r="1.2"/><circle cx="19" cy="12" r="1.2"/>',
};
const svg = (name, extra = "") => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" ${extra}>${ICON[name] || ICON.other}</svg>`;
const ext = (p) => { const m = String(p).match(/\.([a-z0-9]{1,5})$/i); return m ? m[1].toUpperCase() : ""; };
const LIB_GROUP = { movies: "video", series: "video", documentaries: "video", home_videos: "video", courses: "video", music_videos: "video", music: "music", podcasts: "podcasts", audiobooks: "books", ebooks: "books", comics: "books", photos: "photos", roms: "games", software: "software", sheet_music: "music", adult: "adult", adult_pictures: "adult" };
const LIB_SHAPE = { movies: "", series: "", documentaries: "", courses: "wide", home_videos: "wide", music_videos: "wide", music: "square", podcasts: "square", audiobooks: "square", ebooks: "", comics: "", photos: "square", roms: "square", software: "square", sheet_music: "", adult: "wide", adult_pictures: "" };

function thumbHTML(src, group, path, shape = "", poster = null) {
  const img = poster || src;
  return `<div class="thumb ${shape}">
    <div class="ph">${svg(group)}<span class="ext">${esc(ext(path))}</span></div>
    ${img ? `<img loading="lazy" alt="" src="${esc(img)}" onerror="${poster && src ? `if(this.dataset.f){this.remove()}else{this.dataset.f=1;this.src='${esc(src)}'}` : "this.remove()"}">` : ""}
  </div>`;
}

// ---------------------------------------------------------------- shell
const prefs = {
  get reveal() { try { return localStorage.getItem("ms-reveal") === "1"; } catch (e) { return false; } },
  set reveal(v) { try { localStorage.setItem("ms-reveal", v ? "1" : "0"); } catch (e) {} },
};
const reveal = $("#reveal-adult");
reveal.checked = prefs.reveal;
document.body.classList.toggle("reveal-adult", reveal.checked);
reveal.addEventListener("change", () => { prefs.reveal = reveal.checked; document.body.classList.toggle("reveal-adult", reveal.checked); });
const light = $("#light-theme");
light.checked = document.documentElement.dataset.theme === "light";
light.addEventListener("change", () => {
  const t = light.checked ? "light" : "dark";
  document.documentElement.dataset.theme = t;
  try { localStorage.setItem("ms-theme", t); } catch (e) {}
});
const signout = $("#signout");
if (!AUTH) signout.hidden = true;
signout.addEventListener("click", async () => { await api("/logout", { method: "POST" }); location.href = "/login"; });

async function refreshBadge(sum) {
  try {
    sum = sum || await api("/api/summary");
    const b = $("#review-count");
    const n = sum.review + sum.errors;
    b.hidden = !n;
    b.textContent = n > 99 ? "99+" : n;
    const qc = $("#queue-count"), qn = (sum.queue?.queued || 0) + (sum.queue?.processing || 0) + (sum.queue?.found || 0);
    qc.hidden = !qn;
    qc.textContent = qn > 999 ? "999+" : qn;
  } catch (e) { /* ignore */ }
}

// ---------------------------------------------------------------- router
let poll = null;
let gen = 0;                                   // bumped on every navigation / re-render
const live = (g) => g === gen;
const routes = { overview: Overview, queue: Queue, folders: Folders, activity: Activity, review: Review, library: Library, ai: AiUsage, settings: Settings };
function route() {
  clearInterval(poll);
  const [name = "overview", ...rest] = location.hash.replace(/^#\/?/, "").split("/");
  const fn = routes[name] || Overview;
  document.querySelectorAll("[data-nav]").forEach((a) => { if (a.dataset.nav === (routes[name] ? name : "overview")) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current"); });
  closeDrawer();
  const pending = fn(...rest.map(decodeURIComponent));   // views bump `gen` synchronously on entry
  const g = gen;
  pending.catch((e) => {
    if (live(g)) view.innerHTML = `<p class="empty-note">Couldn't load this page: ${esc(e.message)}</p>`;
  });
}
window.addEventListener("hashchange", route);

// ---------------------------------------------------------------- overview
const GROUP_LABEL = { video: "Video", photos: "Photos", music: "Music", podcasts: "Podcasts", books: "Books", documents: "Documents", games: "Games", software: "Software", adult: "Adult", review: "Sent to review", other: "Other" };

async function Overview() {
  const g = ++gen;
  const [sum, act] = await Promise.all([api("/api/summary"), api("/api/activity?limit=12")]);
  if (!live(g)) return;
  refreshBadge(sum);
  const inboxTotal = sum.inboxes.reduce((n, i) => n + i.items, 0);
  const groups = Object.entries(sum.today).sort((a, b) => b[1] - a[1]);
  const maxG = Math.max(1, ...groups.map((g) => g[1]));
  const state = sum.paused ? "Paused" : sum.now ? "Sorting now" : !sum.auto ? "Manual" : sum.dry_run ? "Dry run" : "Sorting live";
  const stateSub = sum.dry_run ? "Shows where files would go. Nothing is moved." : `Files are ${sum.mode === "hardlink" ? "hardlinked" : sum.mode === "move" ? "moved" : "copied"} into your library.`;
  view.innerHTML = `
    <div class="page-head"><div><h1>Overview</h1>
      <p class="lede">${inboxTotal ? `${plural(inboxTotal, "item is", "items are")} waiting in your inboxes.` : "Your inboxes are empty."} ${sum.today_total ? `${plural(sum.today_total, "item", "items")} filed in the last 24 hours.` : ""}</p></div></div>

    <section class="route" aria-label="How files flow">
      <div class="route-col">
        <span class="col-name">Inboxes</span>
        ${sum.inboxes.map((i) => `<div class="inbox-row"><div style="min-width:0"><div class="name" title="${esc(i.path)}">${esc(i.name)}</div>
          <small>${i.adult ? "Adult" : "General"}, ${i.mode === "move" ? "moves files out" : i.mode === "copy" ? "copies" : "keeps originals"}${i.settling ? `, ${i.settling} still copying` : ""}</small></div><span class="n">${i.items}</span></div>`).join("")}
      </div>
      <div class="route-col wire" style="padding:0;background:transparent;border:0">
        <div class="tag" style="height:100%">
          <span class="state">${state}</span>
          <span class="sub">${esc(stateSub)}</span>
          <dl class="facts">
            <dt>AI</dt><dd><span class="dot ${sum.ai.ok ? "ok" : "bad"}"></span>${sum.ai.ok ? esc(sum.ai.detail || "online") : (sum.ai.detail === "unreachable" ? "Can't reach it" : `Not ready: ${esc(sum.ai.detail)}`)}</dd>
            <dt>Last scan</dt><dd>${ago(sum.last_scan)}</dd>
            <dt>Next scan</dt><dd>every ${Math.round(sum.scan_interval / 60)} min</dd>
            ${sum.now ? `<dt>Working on</dt><dd><a href="#/queue" class="now-link">${esc(sum.now.name)}</a><small class="now-step">${esc(sum.now.step || "")}${sum.now.total ? ` ${sum.now.done + 1} of ${sum.now.total}` : ""}, ${dur(Date.now() / 1000 - sum.now.since)}</small></dd>` : sum.batch ? `<dt>Working on</dt><dd>${esc(sum.batch)}</dd>` : ""}
            <dt>Queue</dt><dd><a href="#/queue" class="now-link">${plural(sum.queue.queued || 0, "queued", "queued")}${sum.queue.found ? `, ${sum.queue.found} waiting for you` : ""}${sum.queue.held ? `, ${sum.queue.held} on hold` : ""}</a></dd>
          </dl>
          <label class="switch"><input type="checkbox" id="auto-toggle" ${sum.auto ? "checked" : ""}><span>Process new items automatically</span></label>
          <div class="tag-actions">
            <button class="btn" id="scan-now" type="button" ${sum.scanning ? "disabled" : ""}>${sum.scanning ? "Scanning" : "Scan now"}</button>
            <button class="btn" id="pause-toggle" type="button">${sum.paused ? "Resume" : "Pause"}</button>
          </div>
        </div>
      </div>
      <div class="route-col">
        <span class="col-name">Filed in the last 24 hours</span>
        ${groups.length ? groups.map(([g, n]) => `<div class="dest-row"><span>${esc(GROUP_LABEL[g] || g)}</span><b>${n}</b><span class="bar"><i style="width:${(n / maxG) * 100}%"></i></span></div>`).join("")
          : `<p class="empty-note">Nothing yet. Drop files into an inbox and press Scan now.</p>`}
      </div>
    </section>

    ${(sum.review || sum.errors || sum.attention_today) ? `<section class="attention" aria-label="Needs attention">
      <a href="#/review" class="${sum.review ? "hot" : ""}"><span class="big">${sum.review}</span><span>${sum.review === 1 ? "item needs" : "items need"} a decision in review</span></a>
      <a href="#/review" class="${sum.errors ? "hot" : ""}"><span class="big">${sum.errors}</span><span>${sum.errors === 1 ? "item" : "items"} couldn't be processed</span></a>
    </section>` : ""}

    <h2>Recently filed</h2>
    ${act.items.length ? `<div class="sheet">${act.items.map(tile).join("")}</div><div class="more"><a class="btn" href="#/activity">See all activity</a></div>`
      : `<p class="empty-note">Nothing has been sorted yet.</p>`}`;
  $("#scan-now")?.addEventListener("click", scanNow);
  $("#auto-toggle").addEventListener("change", async (e) => {
    await setControl({ auto: e.target.checked });
    toast(e.target.checked ? "New items will be processed automatically" : "New items will wait in the queue for you");
    Overview();
  });
  $("#pause-toggle").addEventListener("click", async () => {
    await setControl({ paused: !sum.paused });
    toast(sum.paused ? "Processing resumed" : "Paused after the current item");
    Overview();
  });
  bindTiles(act.items);
  poll = setInterval(async () => {
    if (document.hidden || $("#drawer-root").firstChild) return;
    const s = await api("/api/summary").catch(() => null);
    if (s && live(g) && (s.last_scan !== sum.last_scan || s.scanning !== sum.scanning || s.now?.id !== sum.now?.id)) Overview();
  }, 10000);
}

async function scanNow() {
  const b = $("#scan-now");
  if (b) { b.disabled = true; b.textContent = "Scanning"; }
  await api("/scan", { method: "POST" });
  toast("Scan started");
  setTimeout(route, 2500);
}


// ---------------------------------------------------------------- queue
const setControl = (body) => api("/api/control", { method: "POST", json: body });
const Q_STATUS = {
  processing: ["Processing", "Being sorted right now"],
  queued: ["Queued", "Will be sorted next"],
  found: ["Waiting", "Waiting for you to process it"],
  settling: ["Copying", "Still being copied in; checked again shortly"],
  held: ["On hold", "Won't be processed until you release it"],
  failed: ["Failed", "Couldn't be processed"],
  review: ["Needs a look", "Processed, but parts went to review"],
  done: ["Done", "Filed"],
  gone: ["Gone", "Left the inbox before it was processed"],
};
const Q_FILTERS = [["", "All"], ["processing,queued", "Queue"], ["found", "Waiting"], ["held", "On hold"], ["failed", "Failed"], ["review", "Needs a look"], ["done", "Done"], ["settling", "Copying"], ["gone", "Gone"]];
// which menu actions make sense for each status
const Q_ACTIONS = {
  found: ["process", "hold", "ignore"], settling: ["hold", "ignore"], queued: ["process", "unqueue", "hold", "ignore"], processing: [],
  held: ["release", "process", "ignore"], failed: ["process", "hold", "dismiss", "ignore"], review: ["process", "dismiss"],
  done: ["process", "dismiss"], gone: ["dismiss"],
};
const Q_LABEL = { process: "Process now", unqueue: "Take out of queue", hold: "Put on hold", release: "Release hold", dismiss: "Remove from list", ignore: "Ignore permanently" };
const Q_REPROCESS = { done: "Process again", review: "Process again", failed: "Retry" };
const KIND_GROUP = { video: "video", audio: "music", audiobook: "books", image: "photos", raw: "photos", ebook: "books", comic: "books", doc: "documents", document: "documents", sheet: "music", rom: "games", software: "software" };
const fmtSize = (b) => !b ? "" : b < 1e6 ? `${Math.round(b / 1e3)} KB` : b < 1e9 ? `${(b / 1e6).toFixed(b < 1e8 ? 1 : 0)} MB` : `${(b / 1e9).toFixed(1)} GB`;

let qState = { status: "", q: "", items: [], total: 0, sel: new Set(), last: null };
async function Queue() {
  const g = ++gen;
  const r0 = await api("/api/control");
  if (!live(g)) return;
  view.innerHTML = `<div class="page-head"><div><h1>Queue</h1>
      <p class="lede" id="q-lede"></p></div>
      <div class="q-controls">
        <label class="switch"><input type="checkbox" id="q-auto" ${r0.auto ? "checked" : ""}><span>Process automatically</span></label>
        <button class="btn" type="button" id="q-pause">${r0.paused ? "Resume" : "Pause"}</button>
        <button class="btn" type="button" id="q-scan">Scan now</button>
      </div></div>
    <div class="toolbar">
      <input class="field" type="search" id="q-q" placeholder="Search names and paths" value="${esc(qState.q)}" aria-label="Search">
      <div class="chips" role="group" aria-label="Filter by status" id="q-chips"></div>
    </div>
    <div class="q-bulk" id="q-bulk" hidden></div>
    <div class="q-list" id="q-list" role="grid" aria-label="Queue items" aria-multiselectable="true"></div>
    <div class="more" id="q-more"></div>`;
  $("#q-auto").addEventListener("change", async (e) => { await setControl({ auto: e.target.checked }); toast(e.target.checked ? "New items will be processed automatically" : "New items will wait here for you"); loadQueue(true, g); });
  $("#q-pause").addEventListener("click", async (e) => { const c = await setControl({ paused: e.target.textContent === "Pause" }); e.target.textContent = c.paused ? "Resume" : "Pause"; toast(c.paused ? "Paused after the current item" : "Processing resumed"); loadQueue(true, g); });
  $("#q-scan").addEventListener("click", async () => { await api("/scan", { method: "POST" }); toast("Scan started"); setTimeout(() => loadQueue(true, g), 2000); });
  let t;
  $("#q-q").addEventListener("input", (e) => { clearTimeout(t); t = setTimeout(() => { qState.q = e.target.value; loadQueue(true, g); }, 250); });
  await loadQueue(true, g);
  poll = setInterval(() => { if (!document.hidden && !$(".ctx-menu") && !$("#drawer-root").firstChild) loadQueue(true, g, true); }, 5000);
}

async function loadQueue(reset, g = gen, quiet = false) {
  const want = reset ? Math.max(100, quiet ? qState.items.length : 0) : qState.items.length + 100;
  const p = new URLSearchParams({ status: qState.status, q: qState.q, limit: Math.min(want, 500), offset: 0 });
  const r = await api(`/api/queue?${p}`);
  if (!live(g) || !$("#q-list")) return;
  qState.items = r.items; qState.total = r.total; qState.prog = r.progress;
  const ids = new Set(r.items.map((i) => i.id));
  qState.sel = new Set([...qState.sel].filter((id) => ids.has(id)));
  const c = r.counts;
  const lede = [
    c.processing ? "Sorting 1 item now" : r.progress?.batch?.step ? r.progress.batch.step : r.paused ? "Paused" : "",
    `${plural((c.queued || 0), "item", "items")} queued`,
    c.found ? `${c.found} waiting for you` : "",
    c.failed ? `${c.failed} failed` : "",
  ].filter(Boolean).join(", ");
  $("#q-lede").textContent = `${lede}. ${r.auto ? "New items are processed automatically." : "Automatic processing is off: right-click an item, or select several, to process them."}`;
  $("#q-chips").innerHTML = Q_FILTERS.map(([s, l]) => {
    const n = s ? s.split(",").reduce((a, k) => a + (c[k] || 0), 0) : Object.entries(c).filter(([k]) => k !== "dismissed").reduce((a, [, v]) => a + v, 0);
    return `<button class="chip" type="button" data-s="${s}" aria-pressed="${qState.status === s}">${l}${n ? ` <span class="n">${n}</span>` : ""}</button>`;
  }).join("");
  $("#q-chips").querySelectorAll(".chip").forEach((b) => b.addEventListener("click", () => { qState.status = b.dataset.s; qState.sel.clear(); loadQueue(true, g); }));
  $("#q-list").innerHTML = r.items.length ? r.items.map(qRow).join("")
    : `<p class="empty-note">${qState.q || qState.status ? "Nothing matches." : "Nothing in your inboxes. New items show up here after the next scan."}</p>`;
  $("#q-more").innerHTML = r.items.length < r.total ? `<button class="btn" type="button" id="q-load">Show more (${r.total - r.items.length} left)</button>` : "";
  $("#q-load")?.addEventListener("click", () => loadQueue(false, g));
  bindQueue(g);
  renderBulk(g);
  if (c.processing) watchProgress(g);
}

function dur(sec) {
  sec = Math.max(0, Math.round(sec));
  return sec < 60 ? `${sec}s` : sec < 3600 ? `${Math.floor(sec / 60)}m ${String(sec % 60).padStart(2, "0")}s` : `${Math.floor(sec / 3600)}h ${Math.floor(sec % 3600 / 60)}m`;
}
// text + bar for the item being processed; a step with done/total gets a determinate bar and an estimate
function progHTML(p) {
  if (!p || !p.step) return `<span class="q-step">Working</span><span class="bar indet"><i></i></span>`;
  const now = Date.now() / 1000;
  const has = p.total != null && p.total > 0;
  const pct = has ? Math.min(100, (p.done / p.total) * 100) : 0;
  let eta = "";
  if (has && p.done > 0 && p.step_since) {
    const per = (now - p.step_since) / p.done;
    eta = `, about ${dur(per * (p.total - p.done))} left`;
  }
  return `<span class="q-step">${esc(p.step)}${has ? ` <span class="q-n">${p.done + 1} of ${p.total}</span>` : ""}<span class="q-eta">${p.since ? `, ${dur(now - p.since)} so far` : ""}${eta}</span></span>
    <span class="bar ${has ? "" : "indet"}" role="progressbar" aria-label="${esc(p.step)}" ${has ? `aria-valuemin="0" aria-valuemax="${p.total}" aria-valuenow="${p.done}"` : ""}><i style="${has ? `width:${Math.max(3, pct)}%` : ""}"></i></span>`;
}
let progTimer = null;
function watchProgress(g) {
  clearInterval(progTimer);
  progTimer = setInterval(async () => {
    const el = document.querySelector("[data-prog]");
    if (!live(g) || !el) { clearInterval(progTimer); return; }
    if (document.hidden) return;
    const p = await api("/api/progress").catch(() => null);
    if (!p || !live(g)) return;
    if (String(p.item) !== el.dataset.prog) { loadQueue(true, g, true); return; }   // finished: refresh the list
    qState.prog = p;
    el.innerHTML = progHTML(p);
  }, 1500);
}

function qRow(it) {
  const [label, tip] = Q_STATUS[it.status] || [it.status, ""];
  const when = it.status === "processing" ? `started ${ago(it.started)}` : ago(it.updated);
  return `<div class="q-row ${it.adult ? "adult" : ""}" role="row" data-id="${it.id}" tabindex="0" aria-selected="${qState.sel.has(it.id)}">
    <span class="q-check" role="gridcell"><input type="checkbox" aria-label="Select ${esc(it.name)}" ${qState.sel.has(it.id) ? "checked" : ""}></span>
    <span class="q-thumb" role="gridcell">${thumbHTML(it.thumb, it.adult ? "adult" : KIND_GROUP[it.kind] || "other", it.path, "square")}</span>
    <span class="q-name" role="gridcell"><b title="${esc(it.path)}">${esc(it.name)}</b>
      <small>${esc(it.inbox_name)}${it.files > 1 ? `, ${it.files} files` : ""}${it.size ? `, ${fmtSize(it.size)}` : ""}${it.kind ? `, ${esc(it.kind)}` : ""}</small>
      ${it.detail && (it.status === "failed" || it.status === "review") ? `<small class="q-detail">${esc(it.detail)}</small>` : ""}
      ${it.status === "processing" ? `<span class="q-prog" data-prog="${it.id}">${progHTML(qState.prog)}</span>` : ""}</span>
    <span class="q-status st-${it.status}" role="gridcell" title="${esc(tip)}">${it.status === "processing" ? '<i class="spin" aria-hidden="true"></i>' : ""}${label}${it.dry && (it.status === "done" || it.status === "review") ? " (dry run)" : ""}</span>
    <span class="q-when" role="gridcell">${when}</span>
    <span role="gridcell"><button class="btn icon q-more-btn" type="button" aria-label="Actions for ${esc(it.name)}" aria-haspopup="menu">${svg("more")}</button></span>
  </div>`;
}

function bindQueue(g) {
  const byId = Object.fromEntries(qState.items.map((i) => [i.id, i]));
  $("#q-list").querySelectorAll(".q-row").forEach((row) => {
    const id = Number(row.dataset.id);
    const it = byId[id];
    row.querySelector("input").addEventListener("click", (e) => { e.stopPropagation(); toggleSel(id, e.shiftKey, g); });
    row.addEventListener("click", (e) => {
      if (e.target.closest(".q-more-btn")) return;
      if (e.shiftKey || e.ctrlKey || e.metaKey) { toggleSel(id, e.shiftKey, g); return; }
      openQueueItem(it);
    });
    row.addEventListener("contextmenu", (e) => {
      e.preventDefault();
      if (!qState.sel.has(id)) { qState.sel = new Set([id]); syncSel(g); }
      ctxMenu(e.clientX, e.clientY, g);
    });
    row.addEventListener("keydown", (e) => {
      if (e.key === " ") { e.preventDefault(); toggleSel(id, e.shiftKey, g); }
      else if (e.key === "Enter") openQueueItem(it);
      else if (e.key === "ContextMenu" || (e.shiftKey && e.key === "F10")) { e.preventDefault(); if (!qState.sel.has(id)) { qState.sel = new Set([id]); syncSel(g); } const b = row.getBoundingClientRect(); ctxMenu(b.left + 60, b.bottom, g); }
      else if (e.key === "ArrowDown") row.nextElementSibling?.focus();
      else if (e.key === "ArrowUp") row.previousElementSibling?.focus();
    });
    row.querySelector(".q-more-btn").addEventListener("click", (e) => {
      e.stopPropagation();
      if (!qState.sel.has(id)) { qState.sel = new Set([id]); syncSel(g); }
      const b = e.currentTarget.getBoundingClientRect();
      ctxMenu(b.right, b.bottom + 4, g, true);
    });
  });
}

function toggleSel(id, range, g) {
  if (range && qState.last != null) {
    const ids = qState.items.map((i) => i.id);
    const [a, b] = [ids.indexOf(qState.last), ids.indexOf(id)].sort((x, y) => x - y);
    ids.slice(a, b + 1).forEach((x) => qState.sel.add(x));
  } else if (qState.sel.has(id)) qState.sel.delete(id);
  else qState.sel.add(id);
  qState.last = id;
  syncSel(g);
}
function syncSel(g) {
  $("#q-list")?.querySelectorAll(".q-row").forEach((row) => {
    const on = qState.sel.has(Number(row.dataset.id));
    row.setAttribute("aria-selected", on);
    row.querySelector("input").checked = on;
  });
  renderBulk(g);
}

// actions that apply to at least one selected item, with how many each would affect
function selActions() {
  const sel = qState.items.filter((i) => qState.sel.has(i.id));
  const out = {};
  sel.forEach((it) => (Q_ACTIONS[it.status] || []).forEach((a) => { (out[a] ||= []).push(it.id); }));
  return { sel, out };
}
function actLabel(a, sel) {
  if (a === "process" && sel.length === 1 && Q_REPROCESS[sel[0].status]) return Q_REPROCESS[sel[0].status];
  return Q_LABEL[a];
}
function renderBulk(g) {
  const bar = $("#q-bulk");
  if (!bar) return;
  const { sel, out } = selActions();
  bar.hidden = sel.length < 2;
  if (bar.hidden) return;
  bar.innerHTML = `<span><b>${sel.length}</b> selected</span>
    ${["process", "hold", "release", "unqueue", "dismiss", "ignore"].filter((a) => out[a]).map((a) => `<button class="btn ${a === "process" ? "primary" : ""}" type="button" data-a="${a}">${Q_LABEL[a]}${out[a].length !== sel.length ? ` (${out[a].length})` : ""}</button>`).join("")}
    <button class="btn" type="button" data-all>Select all ${qState.items.length}</button>
    <button class="btn" type="button" data-none>Clear</button>`;
  bar.querySelectorAll("[data-a]").forEach((b) => b.addEventListener("click", () => runAction(b.dataset.a, out[b.dataset.a], g)));
  bar.querySelector("[data-all]").addEventListener("click", () => { qState.items.forEach((i) => qState.sel.add(i.id)); syncSel(g); });
  bar.querySelector("[data-none]").addEventListener("click", () => { qState.sel.clear(); syncSel(g); });
}

async function runAction(action, ids, g) {
  closeCtx();
  if (!ids?.length) return;
  const r = await api("/api/queue/bulk", { method: "POST", json: { ids, action } }).catch((e) => { toast(e.message, true); return null; });
  if (!r) return;
  const done = { process: "queued", hold: "put on hold", release: "released", unqueue: "taken out of the queue", dismiss: "removed", ignore: "ignored from now on (undo in Settings)" }[action];
  if (r.failed.length) toast(`${plural(r.ok.length, "item", "items")} ${done}. ${r.failed.length} skipped: ${r.failed[0].error}`, true);
  else toast(`${plural(r.ok.length, "item", "items")} ${done}`);
  qState.sel.clear();
  loadQueue(true, g);
}

function closeCtx() { document.querySelectorAll(".ctx-menu").forEach((m) => m.remove()); }
function ctxMenu(x, y, g, alignRight = false) {
  closeCtx();
  const { sel, out } = selActions();
  const order = ["process", "release", "unqueue", "hold", "dismiss", "ignore"];
  const items = order.filter((a) => out[a]);
  const m = document.createElement("div");
  m.className = "ctx-menu"; m.setAttribute("role", "menu");
  m.innerHTML = `<div class="ctx-head">${sel.length === 1 ? esc(sel[0].name) : `${sel.length} items`}</div>` +
    (items.length ? items.map((a) => `<button type="button" role="menuitem" data-a="${a}" class="${a === "dismiss" || a === "ignore" ? "quiet" : ""}">${actLabel(a, sel)}${sel.length > 1 && out[a].length !== sel.length ? `<span>${out[a].length} of ${sel.length}</span>` : ""}</button>`).join("")
      : `<p class="ctx-none">${sel.some((i) => i.status === "processing") ? "Being sorted right now." : "Nothing to do here."}</p>`) +
    (sel.length === 1 ? `<button type="button" role="menuitem" data-details>Details</button>` : "");
  document.body.append(m);
  const w = m.offsetWidth, h = m.offsetHeight;
  m.style.left = `${Math.max(8, Math.min((alignRight ? x - w : x), innerWidth - w - 8))}px`;
  m.style.top = `${Math.max(8, Math.min(y, innerHeight - h - 8))}px`;
  m.querySelectorAll("[data-a]").forEach((b) => b.addEventListener("click", () => runAction(b.dataset.a, out[b.dataset.a], g)));
  m.querySelector("[data-details]")?.addEventListener("click", () => { closeCtx(); openQueueItem(sel[0]); });
  const btns = [...m.querySelectorAll("button")];
  btns[0]?.focus();
  m.addEventListener("keydown", (e) => {
    const i = btns.indexOf(document.activeElement);
    if (e.key === "ArrowDown") { e.preventDefault(); btns[(i + 1) % btns.length].focus(); }
    else if (e.key === "ArrowUp") { e.preventDefault(); btns[(i - 1 + btns.length) % btns.length].focus(); }
    else if (e.key === "Escape") { closeCtx(); $(`.q-row[data-id="${sel[0]?.id}"]`)?.focus(); }
  });
}
document.addEventListener("click", (e) => { if (!e.target.closest(".ctx-menu")) closeCtx(); });
document.addEventListener("scroll", closeCtx, true);
window.addEventListener("hashchange", closeCtx);

async function openQueueItem(it) {
  if (!it) return;
  const g = gen;
  const d = await api(`/api/queue/${it.id}`).catch((e) => { toast(e.message, true); return null; });
  if (!d || !live(g)) return;
  const [label, tip] = Q_STATUS[d.status] || [d.status, ""];
  const acts = Q_ACTIONS[d.status] || [];
  $("#drawer-root").innerHTML = `<div class="scrim" data-close></div>
    <aside class="drawer ${d.adult ? "adult" : ""}" role="dialog" aria-modal="true" aria-labelledby="dq-title">
      <button class="btn icon close" type="button" data-close aria-label="Close">${svg("close")}</button>
      <div class="hero"><div>${thumbHTML(d.thumb, d.adult ? "adult" : KIND_GROUP[d.kind] || "other", d.path, "square")}</div>
        <div style="min-width:0"><h3 id="dq-title">${esc(d.name)}</h3>
          <p class="q-status st-${d.status}" title="${esc(tip)}">${label}${d.dry && (d.status === "done" || d.status === "review") ? " (dry run)" : ""}</p>
          <dl class="kv"><dt>Inbox</dt><dd>${esc(d.inbox)}</dd><dt>Path</dt><dd>${esc(d.path)}</dd>
            ${d.files ? `<dt>Files</dt><dd>${d.files}${d.size ? `, ${fmtSize(d.size)}` : ""}</dd>` : ""}
            ${d.kind ? `<dt>Looks like</dt><dd>${esc(d.kind)}</dd>` : ""}
            <dt>First seen</dt><dd>${ago(d.created)}</dd>
            ${d.finished ? `<dt>Finished</dt><dd>${ago(d.finished)}</dd>` : ""}
            ${d.detail ? `<dt>Note</dt><dd>${esc(d.detail)}</dd>` : ""}</dl></div></div>
      ${acts.length ? `<div class="acts" style="margin-bottom:22px">${acts.map((a) => `<button class="btn ${a === "process" ? "primary" : ""}" type="button" data-a="${a}">${actLabel(a, [d])}</button>`).join("")}</div>` : ""}
      ${d.actions.length ? `<p class="q-loghead">What happened</p><ol class="q-log">${d.actions.map((a) => `<li><b>${esc(a.kind || "")}</b> <span title="${esc(a.dst || "")}">${esc(lastPart(a.dst || a.src || "", 3))}</span></li>`).join("")}</ol>` : ""}
    </aside>`;
  $("#drawer-root").querySelectorAll("[data-close]").forEach((b) => b.addEventListener("click", closeDrawer));
  $("#drawer-root").querySelectorAll("[data-a]").forEach((b) => b.addEventListener("click", async () => {
    try { await api(`/api/queue/${d.id}/${b.dataset.a}`, { method: "POST" }); toast(`${actLabel(b.dataset.a, [d])}: done`); }
    catch (e) { toast(e.message, true); }
    closeDrawer(); if (location.hash.startsWith("#/queue")) loadQueue(true, g);
  }));
  $("#drawer-root .close").focus();
}


// ---------------------------------------------------------------- folders (1:1 with the disk)
const parentOf = (p) => String(p).replace(/\/[^/]+\/?$/, "") || "/";
const baseName = (p) => String(p).replace(/\/$/, "").split("/").pop();
const folderHref = (p, highlight = true) => `#/folders/${encodeURIComponent(parentOf(p))}${highlight ? `/${encodeURIComponent(baseName(p))}` : ""}`;
const KIND_WORD = { adult: "labelled", music_staged: "staged for matching", music_unverified: "named by AI", music_review: "sent to review" };
let fState = { sort: "name", q: "" };

async function Folders(path, highlight) {
  const g = ++gen;
  if (!path) {
    const r = await api("/api/folders");
    if (!live(g)) return;
    const sections = {};
    r.roots.forEach((x) => (sections[x.section] ||= []).push(x));
    view.innerHTML = `<div class="page-head"><div><h1>Folders</h1>
      <p class="lede">Your inboxes, library folders and review folders exactly as they are on disk. Anything the sorter put somewhere, or took from somewhere, is marked.</p></div></div>
      ${Object.entries(sections).map(([sec, rows]) => `<h2>${esc(sec)}</h2><div class="f-list">${rows.map((x) => `
        <a class="f-row ${x.exists ? "" : "missing"}" href="#/folders/${encodeURIComponent(x.path)}">
          <span class="f-icon">${svg("folder")}</span>
          <span class="f-name"><b>${esc(x.label)}</b><small>${esc(x.path)}${x.exists ? "" : " (doesn't exist yet)"}</small></span>
        </a>`).join("")}</div>`).join("")}`;
    return;
  }
  view.innerHTML = `<div class="page-head"><div><nav class="crumbs" id="f-crumbs" aria-label="Folder path"></nav>
      <h1 id="f-title">${esc(baseName(path))}</h1><p class="lede" id="f-lede"></p></div></div>
    <div class="toolbar">
      <input class="field" type="search" id="f-q" placeholder="Filter this folder" value="${esc(fState.q)}" aria-label="Filter">
      <div class="chips" role="group" aria-label="Sort">${[["name", "Name"], ["newest", "Newest"], ["filed", "Filed by the sorter"]].map(([k, l]) => `<button class="chip" type="button" data-sort="${k}" aria-pressed="${fState.sort === k}">${l}</button>`).join("")}</div>
    </div>
    <div class="f-list" id="f-list"></div><div class="more" id="f-more"></div>`;
  let t;
  $("#f-q").addEventListener("input", (e) => { clearTimeout(t); t = setTimeout(() => { fState.q = e.target.value; loadFolder(path, null, g); }, 250); });
  view.querySelectorAll("[data-sort]").forEach((b) => b.addEventListener("click", () => { fState.sort = b.dataset.sort; Folders(path); }));
  await loadFolder(path, highlight, g);
}

async function loadFolder(path, highlight, g, limit = 200) {
  const p = new URLSearchParams({ path, q: fState.q, sort: fState.sort, limit });
  const r = await api(`/api/folders/list?${p}`);
  if (!live(g) || !$("#f-list")) return;
  const adult = r.root?.adult;
  const isInbox = r.root?.kind === "inbox";
  $("#f-crumbs").innerHTML = `<a href="#/folders">Folders</a>` + r.crumbs.map((c, i) => i === r.crumbs.length - 1 ? "" : `<span aria-hidden="true">/</span><a href="#/folders/${encodeURIComponent(c.path)}">${esc(c.name)}</a>`).join("");
  $("#f-title").textContent = r.crumbs.length ? r.crumbs[r.crumbs.length - 1].name : baseName(path);
  const filedHere = r.entries.filter((e) => e.filed || e.filed_inside).length;
  const goneOut = r.entries.filter((e) => e.went).length;
  $("#f-lede").innerHTML = `<code>${esc(r.path)}</code><br>${plural(r.total, "entry", "entries")}${filedHere ? `, ${filedHere} with things the sorter filed` : ""}${goneOut ? `, ${goneOut} the sorter has handled` : ""}.`;
  $("#f-list").innerHTML = (r.parent ? `<a class="f-row up" href="#/folders/${encodeURIComponent(r.parent)}"><span class="f-icon">${svg("up")}</span><span class="f-name"><b>Up one level</b></span></a>` : "") +
    (r.entries.length ? r.entries.map((e) => fRow(e, adult, isInbox)).join("") : `<p class="empty-note">${fState.q ? "Nothing matches." : "This folder is empty."}</p>`);
  $("#f-more").innerHTML = r.entries.length < r.total ? `<button class="btn" type="button" id="f-load">Show all ${r.total}</button>` : "";
  $("#f-load")?.addEventListener("click", () => loadFolder(path, null, g, 100000));
  $("#f-list").querySelectorAll("[data-act]").forEach((el) => el.addEventListener("click", async (ev) => {
    ev.preventDefault();
    const a = await api(`/api/activity/${el.dataset.act}`).catch((e) => { toast(e.message, true); return null; });
    if (a && live(g)) openDrawer(a);
  }));
  if (highlight) {
    const el = [...$("#f-list").querySelectorAll(".f-row")].find((x) => x.dataset.name === highlight);
    if (el) { el.classList.add("flash"); el.scrollIntoView({ block: "center" }); }
  }
}

function fRow(e, adult, isInbox, href = (p) => `#/folders/${encodeURIComponent(p)}`) {
  const meta = e.dir ? (e.children == null ? "folder" : plural(e.children, "item", "items")) : fmtSize(e.size);
  const notes = [];
  if (e.filed) notes.push(`<span class="f-note in" data-act="${e.filed.id}" title="From ${esc(e.filed.src)}">Filed by the sorter ${ago(e.filed.ts)}${KIND_WORD[e.filed.kind] ? `, ${KIND_WORD[e.filed.kind]}` : ""}</span>`);
  else if (e.filed_inside) notes.push(`<span class="f-note in">${plural(e.filed_inside, "file", "files")} inside filed by the sorter</span>`);
  if (e.went) notes.push(`<span class="f-note out" data-act="${e.went.id}" title="${esc(e.went.dst)}">${e.went.staged ? (e.went.dry ? "Would be staged" : "Waiting in staging for the next step") : `${e.went.dry ? "Would go to" : e.went.mode === "move" ? "Moved to" : "Copied to"} ${esc(lastPart(e.went.dst, 3))}`}</span>`);
  if (e.queue && isInbox) notes.push(`<span class="q-status st-${e.queue.status}">${(Q_STATUS[e.queue.status] || [e.queue.status])[0]}</span>`);
  const icon = e.dir ? `<span class="f-icon">${svg("folder")}</span>` : `<span class="q-thumb">${thumbHTML(e.thumb, adult ? "adult" : "other", e.path, "square")}</span>`;
  const where = e.rel !== undefined ? `<small class="f-rel">in ${esc(e.rel || "this folder")}</small>` : "";
  const inner = `${icon}<span class="f-name"><b>${esc(e.name)}</b>${where}<small>${meta}, changed ${ago(e.mtime)}</small></span><span class="f-notes">${notes.join("")}</span>`;
  return e.dir
    ? `<a class="f-row ${adult ? "adult" : ""}" data-name="${esc(e.name)}" href="${href(e.path)}">${inner}</a>`
    : `<div class="f-row ${adult ? "adult" : ""}" data-name="${esc(e.name)}">${inner}</div>`;
}


// ---------------------------------------------------------------- help links
const DOCS = "https://supasteri.github.io/mediasorter/guide";
const HELP = { overview: "web-ui.html", queue: "web-ui.html#statuses-on-the-queue-page", folders: "web-ui.html", activity: "web-ui.html",
  review: "troubleshooting.html", library: "web-ui.html", ai: "ai.html", settings: "settings.html" };
function helpLink(page, anchor) {
  const href = `${DOCS}/${anchor ? `settings.html#${anchor}` : HELP[page] || ""}`;
  return `<a class="help-link" href="${href}" target="_blank" rel="noopener" title="Help for this page" aria-label="Help for this page">?</a>`;
}
window.addEventListener("hashchange", () => setTimeout(addHelp, 50));
function addHelp() {
  const h1 = document.querySelector(".page-head h1");
  if (!h1 || h1.querySelector(".help-link")) return;
  const page = (location.hash.replace(/^#\/?/, "").split("/")[0]) || "overview";
  const sub = page === "settings" ? (location.hash.split("/")[2] || "general") : null;
  h1.insertAdjacentHTML("beforeend", " " + helpLink(page, sub && sub !== "status" ? sub : null));
}
new MutationObserver(addHelp).observe(document.getElementById("view") || document.body, { childList: true });

// ---------------------------------------------------------------- settings (one form per plugin)
const TESTABLE = new Set(["ai", "integrations", "video", "music", "adult"]);
const SRC_NOTE = { compose: "from docker-compose", default: "default" };
let setState = { units: null };
async function Settings(name) {
  const g = ++gen;
  const r = await api("/api/plugins");
  if (!live(g)) return;
  setState.units = r.units;
  name = name || "general";
  const groups = [["Sorter", r.units.filter((u) => u.kind === "section")], ["Content types", r.units.filter((u) => u.kind === "plugin")]];
  view.innerHTML = `<div class="page-head"><div><h1>Settings</h1>
      <p class="lede">Each part of the sorter has its own settings file in <code>${esc(r.config_dir)}</code>. Change them here or in the file; saved changes apply straight away.</p></div></div>
    <div class="lib">
      <nav class="lib-types" aria-label="Settings sections">
        ${groups.map(([h, us]) => `<p class="nav-h">${h}</p>${us.map((u) => `<a href="#/settings/${u.name}" ${u.name === name ? 'aria-current="page"' : ""}>${esc(u.label)}${u.kind === "plugin" && !u.settings.find((x) => x.key === "enabled")?.value ? ' <small class="muted">off</small>' : ""}</a>`).join("")}`).join("")}
        <p class="nav-h">More</p><a href="#/settings/status" ${name === "status" ? 'aria-current="page"' : ""}>Status</a><a href="#/ai">AI usage</a>
      </nav>
      <div id="set-body"></div>
    </div>`;
  if (name === "status") { await Status($("#set-body")); return; }
  const u = r.units.find((x) => x.name === name);
  if (!u) { $("#set-body").innerHTML = `<p class="empty-note">No settings called ${esc(name)}.</p>`; return; }
  renderUnit(u, r, g);
}

function fieldHTML(x) {
  const id = `f-${x.key}`;
  const note = [x.source !== "file" ? SRC_NOTE[x.source] : "", x.restart ? "needs a restart" : ""].filter(Boolean).join(", ");
  let input;
  const v = x.value;
  if (x.type === "bool") input = `<label class="switch"><input type="checkbox" id="${id}" data-key="${x.key}" ${v ? "checked" : ""}><span>${v ? "On" : "Off"}</span></label>`;
  else if (x.type === "choice") input = `<select class="field" id="${id}" data-key="${x.key}">${x.choices.map((c) => `<option ${c === v ? "selected" : ""}>${esc(c)}</option>`).join("")}</select>`;
  else if (x.type === "list") input = `<textarea class="field" id="${id}" data-key="${x.key}" rows="${Math.max(2, (v || []).length + 1)}" placeholder="one per line">${esc((v || []).join("\n"))}</textarea>`;
  else if (x.type === "secret") input = `<input class="field" type="password" id="${id}" data-key="${x.key}" value="${esc(v || "")}" placeholder="not set" autocomplete="off">`;
  else if (x.type === "int" || x.type === "float") input = `<input class="field" type="number" step="${x.type === "int" ? 1 : "any"}" id="${id}" data-key="${x.key}" value="${esc(v ?? "")}">`;
  else input = `<input class="field" type="text" id="${id}" data-key="${x.key}" value="${esc(v ?? "")}" spellcheck="false">`;
  return `<div class="set-row" data-row="${x.key}">
    <label for="${id}" class="set-label">${esc(x.label)}${note ? `<small>${esc(note)}</small>` : ""}</label>
    <div class="set-input">${input}
      <p class="set-help">${esc(x.help).replace(/\n/g, "<br>")}</p>
      ${x.source === "file" ? `<button class="linkish" type="button" data-reset="${x.key}">Use the default${x.env ? " / compose value" : ""}</button>` : ""}
    </div></div>`;
}

function renderUnit(u, r, g) {
  const body = $("#set-body");
  body.innerHTML = `<section class="set-unit"><h2>${esc(u.label)}</h2>
      ${u.description ? `<p class="lede">${esc(u.description)}</p>` : ""}
      <p class="set-file">File: <code>${esc(u.file)}</code></p>
      <form id="set-form" autocomplete="off">${u.settings.map(fieldHTML).join("")}
        <div class="acts set-acts"><button class="btn primary" type="submit" id="set-save" disabled>Save</button>
        ${TESTABLE.has(u.name) ? `<button class="btn" type="button" id="set-test">Test connections</button>` : ""}
        <span class="muted" id="set-dirty"></span></div>
      </form>
      <div id="set-tests"></div>
      ${u.name === "general" ? `<h3>Mounted folders</h3><p class="set-help">These come from the <code>volumes:</code> in docker-compose and can only be changed there. Every inbox and destination must be inside one of them.</p>
        <table class="kvt">${r.mounts.map((m) => `<tr><td><code>${esc(m.container)}</code></td><td class="muted">${esc(m.host)}</td></tr>`).join("") || "<tr><td>Not available</td></tr>"}</table>` : ""}
    </section>`;
  const form = $("#set-form");
  const orig = {};
  form.querySelectorAll("[data-key]").forEach((el) => { orig[el.dataset.key] = valOf(el); });
  const dirty = () => Object.keys(orig).filter((k) => JSON.stringify(valOf(form.querySelector(`[data-key="${k}"]`))) !== JSON.stringify(orig[k]));
  form.addEventListener("input", (e) => {
    if (e.target.type === "checkbox") e.target.nextElementSibling.textContent = e.target.checked ? "On" : "Off";
    const d = dirty();
    $("#set-save").disabled = !d.length;
    $("#set-dirty").textContent = d.length ? `${plural(d.length, "change", "changes")} not saved` : "";
  });
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const values = {};
    dirty().forEach((k) => { values[k] = valOf(form.querySelector(`[data-key="${k}"]`)); });
    await saveUnit(u.name, values, g);
  });
  body.querySelectorAll("[data-reset]").forEach((b) => b.addEventListener("click", () => saveUnit(u.name, { [b.dataset.reset]: null }, g)));
  $("#set-test")?.addEventListener("click", async (e) => {
    e.target.disabled = true; e.target.textContent = "Testing…";
    const t = await api(`/api/plugins/${u.name}/test`, { method: "POST" }).catch((err) => ({ checks: { Error: { ok: false, detail: err.message } } }));
    e.target.disabled = false; e.target.textContent = "Test connections";
    const rows = Object.entries(t.checks || {});
    $("#set-tests").innerHTML = rows.length ? `<ul class="checks">${rows.map(([k, c]) => `<li class="${c.ok ? "ok" : "bad"}"><b>${esc(k)}</b> ${c.ok ? "works" : "failed"}${c.detail ? `<small>${esc(c.detail)}</small>` : ""}</li>`).join("")}</ul>` : `<p class="muted">Nothing to test: fill in the addresses and keys first.</p>`;
  });
}

function valOf(el) {
  if (el.type === "checkbox") return el.checked;
  if (el.tagName === "TEXTAREA") return el.value.split("\n").map((x) => x.trim()).filter(Boolean);
  if (el.type === "number") return el.value === "" ? null : Number(el.value);
  return el.value;
}

async function saveUnit(name, values, g) {
  const r = await api(`/api/plugins/${name}`, { method: "POST", json: { values } }).catch((e) => { toast(e.message, true); return null; });
  if (!r || !live(g)) return;
  if (r.restart_required?.length) {
    toast("Saved. Restart the sorter for this to take effect.");
    showRestart();
  } else toast("Saved and applied");
  Settings(name);
}

function showRestart() {
  if ($("#restart-bar")) return;
  const bar = document.createElement("div");
  bar.id = "restart-bar"; bar.className = "restart-bar";
  bar.innerHTML = `<span>Some saved settings take effect after a restart.</span><button class="btn primary" type="button">Restart the sorter</button>`;
  document.body.append(bar);
  bar.querySelector("button").addEventListener("click", async () => {
    bar.querySelector("span").textContent = "Restarting…";
    await api("/api/restart", { method: "POST" }).catch(() => {});
    const wait = async () => { try { await api("/api/control"); location.reload(); } catch { setTimeout(wait, 2000); } };
    setTimeout(wait, 4000);
  });
}

// ---------------------------------------------------------------- AI usage
let aiState = { plugin: "", ok: "", q: "" };
async function AiUsage() {
  const g = ++gen;
  const u = await api("/api/ai/usage?days=30");
  if (!live(g)) return;
  const money = (x) => (u.prices.in || u.prices.out) ? x.toFixed(x < 1 ? 4 : 2) : "free";
  const card = (h, st) => `<div class="ai-card"><h3>${h}</h3><dl>
      <dt>Requests</dt><dd>${st.calls}</dd><dt>Tokens</dt><dd>${(st.tokens_in + st.tokens_out).toLocaleString()}</dd>
      <dt>Cost</dt><dd>${money(st.cost)}</dd><dt>Average time</dt><dd>${st.calls ? dur(st.avg_ms / 1000) : "-"}</dd>
      <dt>Errors</dt><dd class="${st.errors ? "bad" : ""}">${st.errors}</dd></dl></div>`;
  const max = Math.max(1, ...u.period.days.map((d) => d.calls));
  const table = (rows, label) => `<table class="kvt ai-t"><thead><tr><th>${label}</th><th>Requests</th><th>Tokens</th><th>Cost</th><th>Avg time</th><th>Errors</th></tr></thead><tbody>${rows.map((r) => `<tr><td>${esc(r.name || "-")}</td><td>${r.calls}</td><td>${(r.tokens_in + r.tokens_out).toLocaleString()}</td><td>${money(r.cost)}</td><td>${dur(r.avg_ms / 1000)}</td><td class="${r.errors ? "bad" : ""}">${r.errors}</td></tr>`).join("") || `<tr><td colspan="6" class="muted">No requests yet</td></tr>`}</tbody></table>`;
  view.innerHTML = `<div class="page-head"><div><h1>AI usage</h1>
      <p class="lede">Every request the sorter sent to the AI: who asked and why, how long it took, tokens and cost. Endpoint <code>${esc(u.endpoint)}</code>, model <code>${esc(u.model)}</code>. Prices are set under <a href="#/settings/ai">Settings, AI provider</a>.</p></div></div>
    <div class="ai-cards">${card("Today", u.today)}${card("Last 7 days", u.week)}${card("Last 30 days", u.period)}</div>
    <h2>Requests per day</h2>
    <div class="ai-days" role="img" aria-label="Requests per day, last 30 days">${u.period.days.map((d) => `<div class="ai-day" title="${d.day}: ${d.calls} requests, ${d.errors} errors"><i style="height:${Math.round(d.calls / max * 100)}%"></i><span>${d.day.slice(5)}</span></div>`).join("") || `<p class="muted">No requests in the last 30 days.</p>`}</div>
    <div class="ai-grid"><section><h2>By plugin</h2>${table(u.period.by_plugin, "Plugin")}</section>
      <section><h2>By purpose</h2>${table(u.period.by_purpose, "Purpose")}</section>
      <section><h2>By model</h2>${table(u.period.by_model, "Model")}</section></div>
    <h2>Requests</h2>
    <div class="toolbar"><input class="field" type="search" id="ai-q" placeholder="Search prompts, models, errors" value="${esc(aiState.q)}">
      <select class="field" id="ai-plugin"><option value="">All plugins</option>${u.period.by_plugin.map((p) => `<option ${p.name === aiState.plugin ? "selected" : ""}>${esc(p.name)}</option>`).join("")}</select>
      <div class="chips"><button class="chip" type="button" data-ok="" aria-pressed="${aiState.ok === ""}">All</button><button class="chip" type="button" data-ok="0" aria-pressed="${aiState.ok === "0"}">Errors</button></div></div>
    <div class="f-list" id="ai-list"></div><div class="more" id="ai-more"></div>`;
  let t;
  $("#ai-q").addEventListener("input", (e) => { clearTimeout(t); t = setTimeout(() => { aiState.q = e.target.value; loadCalls(g, true); }, 300); });
  $("#ai-plugin").addEventListener("change", (e) => { aiState.plugin = e.target.value; loadCalls(g, true); });
  view.querySelectorAll("[data-ok]").forEach((b) => b.addEventListener("click", () => { aiState.ok = b.dataset.ok; AiUsage(); }));
  await loadCalls(g, true);
}
let aiItems = [];
async function loadCalls(g, reset) {
  const p = new URLSearchParams({ ...aiState, offset: reset ? 0 : aiItems.length, limit: 100 });
  const r = await api(`/api/ai/calls?${p}`);
  if (!live(g) || !$("#ai-list")) return;
  aiItems = reset ? r.items : aiItems.concat(r.items);
  $("#ai-list").innerHTML = aiItems.length ? aiItems.map((c) => `<a class="f-row ai-row" href="#" data-call="${c.id}">
      <span class="ai-st ${c.ok ? "ok" : "bad"}" aria-label="${c.ok ? "ok" : "error"}"></span>
      <span class="f-name"><b>${esc(c.purpose || c.kind)}</b><small>${esc(c.plugin)}, ${esc(c.model || "")}${c.images ? `, ${plural(c.images, "image", "images")}` : ""}${c.error ? `, <span class="bad">${esc(c.error.slice(0, 120))}</span>` : ""}</small></span>
      <span class="ai-num">${dur(c.ms / 1000)}<small>${(c.tokens_in + c.tokens_out).toLocaleString()} tokens${c.cost ? `, ${c.cost.toFixed(4)}` : ""}</small></span>
      <span class="q-when">${ago(c.ts)}</span></a>`).join("") : `<p class="empty-note">No requests${aiState.q || aiState.plugin || aiState.ok ? " match" : " yet"}.</p>`;
  $("#ai-more").innerHTML = aiItems.length < r.total ? `<button class="btn" type="button" id="ai-load">Show more</button>` : "";
  $("#ai-load")?.addEventListener("click", () => loadCalls(g, false));
  $("#ai-list").querySelectorAll("[data-call]").forEach((a) => a.addEventListener("click", async (e) => {
    e.preventDefault();
    const c = await api(`/api/ai/calls/${a.dataset.call}`);
    $("#drawer-root").innerHTML = `<div class="scrim" data-close></div><aside class="drawer" role="dialog" aria-modal="true" aria-labelledby="ai-h">
      <button class="btn icon close" type="button" data-close aria-label="Close">${svg("close")}</button>
      <h3 id="ai-h">${esc(c.purpose || c.kind)}</h3>
      <dl class="kv"><dt>When</dt><dd>${new Date(c.ts * 1000).toLocaleString()}</dd><dt>Plugin</dt><dd>${esc(c.plugin)}</dd>
        ${c.item ? `<dt>Item</dt><dd>${esc(c.item.name)}</dd>` : ""}
        <dt>Endpoint</dt><dd>${esc(c.endpoint)}</dd><dt>Model</dt><dd>${esc(c.model || "")}</dd>
        <dt>Time</dt><dd>${dur(c.ms / 1000)}</dd><dt>Tokens</dt><dd>${c.tokens_in} in, ${c.tokens_out} out</dd>
        <dt>Cost</dt><dd>${c.cost || 0}</dd><dt>Result</dt><dd class="${c.ok ? "" : "bad"}">${c.ok ? "OK" : esc(c.error || "error")}</dd></dl>
      <h4>Request</h4><pre class="ai-body">${esc(c.request || "(not kept: logging of prompts is off)")}</pre>
      <h4>Reply</h4><pre class="ai-body">${esc(c.response || "")}</pre></aside>`;
    $("#drawer-root").querySelectorAll("[data-close]").forEach((b) => b.addEventListener("click", closeDrawer));
  }));
}

// ---------------------------------------------------------------- tiles & drawer
function tile(it) {
  const flag = it.undone ? `<span class="flag">Undone</span>` : it.kind === "music_unverified" ? `<span class="flag dry" title="Named by the AI from tags and filename, not matched to a catalogue">Unverified</span>` : it.attention ? `<span class="flag att">${it.kind.includes("duplicate") ? "Duplicate" : it.kind.includes("flagged") ? "Flagged" : "Needs a look"}</span>` : it.dry ? `<span class="flag dry">Dry run</span>` : "";
  return `<button class="tile ${it.adult ? "adult" : ""} ${it.undone ? "undone" : ""}" data-id="${it.id}" type="button">
    <div style="position:relative">${thumbHTML(`/api/thumb/${it.id}`, it.group, it.dst, "", it.adult ? null : it.poster)}${flag}</div>
    <span class="t">${esc(it.title)}</span>
    ${it.subtitle ? `<span class="s">${esc(it.subtitle)}</span>` : ""}
    <span class="slip">${svg("arrow")}<span title="${esc(it.dst)}">${esc(lastPart(it.dst, 2))}</span></span>
  </button>`;
}
function bindTiles(items) {
  const byId = Object.fromEntries(items.map((i) => [String(i.id), i]));
  view.querySelectorAll(".tile[data-id]").forEach((el) => el.addEventListener("click", () => openDrawer(byId[el.dataset.id])));
}
function closeDrawer() { $("#drawer-root").innerHTML = ""; }
function openDrawer(it) {
  if (!it) return;
  const m = it.meta || {};
  const book = m.book || {};
  const match = m.match || {};
  const labels = m.labels || {};
  const rows = [];
  const add = (k, v) => { if (v !== undefined && v !== null && v !== "" && !(Array.isArray(v) && !v.length)) rows.push(`<dt>${esc(k)}</dt><dd>${v}</dd>`); };
  add("What happened", esc(it.kind.replaceAll("_", " ")) + (it.dry ? " (dry run)" : ""));
  add("When", new Date(it.ts * 1000).toLocaleString());
  add("How", esc(it.mode));
  if (match.tmdb_id) add("Matched on", `TMDB #${esc(match.tmdb_id)}`);
  if (m.classified_by) add("Category", `${esc(m.category)} <small class="muted">(${({ ai: "decided by the AI", rules: "by a rule", folder: "from the folder name" })[m.classified_by] || esc(m.classified_by)}${m.confidence ? `, ${Math.round(m.confidence * 100)}%` : ""})</small>`);
  if (m.classified_by && m.reason) add("Why", esc(m.reason));
  if (book.source) add("Identified by", esc(book.source));
  if (book.isbn) add("ISBN", esc(book.isbn));
  if (book.narrator) add("Narrator", esc(book.narrator));
  if (m.date) add("Taken", esc(new Date(m.date).toLocaleString()) + (m.date_source ? ` (from ${esc(m.date_source)})` : ""));
  if (m.camera) add("Camera", esc(m.camera));
  if (m.version) add("Version", esc(m.version));
  if (it.confidence != null) add("Confidence", `${Math.round(it.confidence * 100)}%<div class="conf"><i style="width:${it.confidence * 100}%"></i></div>`);
  const labelList = [labels.category, labels.format, labels.participants && `${labels.participants} people`, labels.setting, ...(labels.tags || [])].filter(Boolean);
  if (labelList.length) add("Labels", `<div class="labels">${labelList.map((l) => `<span>${esc(l)}</span>`).join("")}</div>`);
  if (m.adult?.reason) add("Note", esc(m.adult.reason));
  const canUndo = !it.dry && !it.undone && it.kind !== "requeued";
  $("#drawer-root").innerHTML = `<div class="scrim"></div>
  <aside class="drawer ${it.adult ? "adult" : ""}" role="dialog" aria-modal="true" aria-labelledby="dr-title">
    <button class="btn close" type="button" aria-label="Close">${svg("close")}</button>
    <div class="hero"><div class="tile ${it.adult ? "adult" : ""}" style="cursor:default">${thumbHTML(`/api/thumb/${it.id}`, it.group, it.dst, "", it.adult ? null : it.poster)}</div>
      <div><h3 id="dr-title">${esc(it.title)}</h3><div class="meta-sub">${esc(it.subtitle)}</div>
      ${it.overview ? `<p class="overview">${esc(it.overview)}</p>` : ""}</div></div>
    <div class="route-mini"><div class="p">${esc(it.src)}</div><div class="arrow">${svg("arrow", 'style="width:14px;height:14px;transform:rotate(90deg)"')}</div><div class="p">${esc(it.dst)}</div></div>
    <dl class="kv">${rows.join("")}</dl>
    <div class="acts">${it.dry ? "" : `<a class="btn" href="${folderHref(it.dst)}">Show in folder</a>`}${it.src ? `<a class="btn" href="${folderHref(it.src)}">Show where it came from</a>` : ""}${canUndo ? `<button class="btn danger" id="dr-undo" type="button">Undo this</button>` : ""}</div>
    <details class="raw" style="margin-top:22px"><summary>All details</summary><pre>${esc(JSON.stringify(m, null, 2))}</pre></details>
  </aside>`;
  const close = () => closeDrawer();
  $(".scrim").addEventListener("click", close);
  $(".drawer .close").addEventListener("click", close);
  $(".drawer .close").focus();
  document.addEventListener("keydown", function esc_(e) { if (e.key === "Escape") { close(); document.removeEventListener("keydown", esc_); } });
  $("#dr-undo")?.addEventListener("click", async () => {
    try { const r = await api(`/undo/${it.id}`, { method: "POST" }); toast(r.result === "already gone" ? "That copy was already gone. Marked as undone." : "Undone"); close(); route(); }
    catch (e) { toast(`Couldn't undo: ${e.message}`, true); }
  });
}

// ---------------------------------------------------------------- activity
const ACT_GROUPS = ["", "video", "photos", "music", "podcasts", "books", "documents", "games", "software", "adult"];
let actState = { group: "", q: "", attention: false, items: [], total: 0 };
async function Activity() {
  const g = ++gen;
  view.innerHTML = `<div class="page-head"><div><h1>Activity</h1><p class="lede">Everything the sorter has filed, newest first. Select an item to see how it was identified, or to undo it.</p></div></div>
    <div class="toolbar">
      <input class="field" type="search" id="act-q" placeholder="Search titles and paths" value="${esc(actState.q)}" aria-label="Search">
      <div class="chips" role="group" aria-label="Filter by type">${ACT_GROUPS.map((g) => `<button class="chip" type="button" data-g="${g}" aria-pressed="${actState.group === g && !actState.attention}">${g ? GROUP_LABEL[g] : "All"}</button>`).join("")}
        <button class="chip" type="button" data-att aria-pressed="${actState.attention}">Needs a look</button></div>
    </div>
    <div class="sheet" id="act-sheet"></div><div class="more" id="act-more"></div>`;
  let t;
  $("#act-q").addEventListener("input", (e) => { clearTimeout(t); t = setTimeout(() => { actState.q = e.target.value; loadActivity(true, g); }, 250); });
  view.querySelectorAll(".chip[data-g]").forEach((c) => c.addEventListener("click", () => { actState.group = c.dataset.g; actState.attention = false; Activity(); }));
  $(".chip[data-att]").addEventListener("click", () => { actState.attention = !actState.attention; actState.group = ""; Activity(); });
  await loadActivity(true, g);
}
async function loadActivity(reset, g = gen) {
  const base = reset ? [] : actState.items;
  const p = new URLSearchParams({ limit: 60, offset: base.length, group: actState.group, q: actState.q, attention: actState.attention });
  const r = await api(`/api/activity?${p}`);
  if (!live(g) || !$("#act-sheet")) return;      // user moved on while this was loading
  actState.items = base;
  actState.items = actState.items.concat(r.items);
  actState.total = r.total;
  $("#act-sheet").innerHTML = actState.items.length ? actState.items.map(tile).join("") : `<p class="empty-note">Nothing matches.</p>`;
  bindTiles(actState.items);
  $("#act-more").innerHTML = actState.items.length < r.total ? `<button class="btn" type="button" id="act-load">Show more (${r.total - actState.items.length} left)</button>` : "";
  $("#act-load")?.addEventListener("click", () => loadActivity(false, g));
}

// ---------------------------------------------------------------- review
async function Review() {
  const g = ++gen;
  const [rv, er] = await Promise.all([api("/api/review"), api("/api/errors")]);
  if (!live(g)) return;
  refreshBadge();
  view.innerHTML = `<div class="page-head"><div><h1>Review</h1><p class="lede">Items the sorter wasn't sure about. Fix the name, or move them yourself, then send them back to the inbox to sort again.</p></div>
    ${er.items.length ? `<button class="btn" type="button" id="retry">Retry failed items</button>` : ""}</div>
    ${er.items.length ? `<h2>Couldn't be processed</h2><div class="rlist" style="margin-bottom:30px">${er.items.map((e) => `<div class="ritem" style="grid-template-columns:1fr"><div><div class="name">${esc(e.key)}</div><div class="why">${esc(e.detail)}</div><div class="bucket">${ago(e.ts)}</div></div></div>`).join("")}</div>` : ""}
    <h2>${rv.items.length ? plural(rv.items.length, "item waiting", "items waiting") : "Nothing to review"}</h2>
    ${rv.items.length ? "" : `<p class="empty-note">Everything recent was identified with enough confidence.</p>`}
    <div class="rlist">${rv.items.map((it, i) => `<div class="ritem ${it.adult ? "adult" : ""}">
      ${thumbHTML(`/api/thumb?path=${encodeURIComponent(it.path)}`, it.adult ? "adult" : "review", it.name, "square")}
      <div style="min-width:0"><div class="name">${esc(it.name)}</div><div class="why">${esc(it.reason)}</div>
        <div class="bucket">${esc(it.bucket.replaceAll("_", " "))}, ${ago(it.mtime)}</div></div>
      <div class="acts">${it.action ? `<button class="btn" type="button" data-detail="${i}">Details</button>` : ""}
        <button class="btn primary" type="button" data-requeue="${i}">Send back to inbox</button></div>
    </div>`).join("")}</div>`;
  $("#retry")?.addEventListener("click", async () => { await api("/api/retry-errors", { method: "POST" }); toast("Retrying on the next scan"); Review(); });
  view.querySelectorAll("[data-detail]").forEach((b) => b.addEventListener("click", () => openDrawer(rv.items[+b.dataset.detail].action)));
  view.querySelectorAll("[data-requeue]").forEach((b) => b.addEventListener("click", async () => {
    const it = rv.items[+b.dataset.requeue];
    b.disabled = true;
    try { const r = await api("/api/review/requeue", { method: "POST", json: { path: it.path } }); toast(`Sent back to ${lastPart(r.inbox)}`); Review(); }
    catch (e) { b.disabled = false; toast(`Couldn't send it back: ${e.message}`, true); }
  }));
}

// ---------------------------------------------------------------- library
let libIndex = null;
let libState = { key: null, q: "", sort: "recent", items: [], total: 0 };
async function Library(key, folder) {
  const g = ++gen;
  libView = folder ? "folders" : libView;
  libIndex = libIndex || (await api("/api/library")).types;
  if (!live(g)) return;
  const first = libIndex.find((t) => t.exists && !t.adult) || libIndex[0];
  key = key || first.key;
  if (libState.key !== key) libState = { key, q: "", sort: "recent", items: [], total: 0 };
  const cur = libIndex.find((t) => t.key === key) || first;
  view.innerHTML = `<div class="page-head"><div><h1>Library</h1><p class="lede">What's been filed, by type. This is a browser only: open items in their app to watch, read or listen.</p></div>
      <button class="btn" type="button" id="lib-refresh">Refresh</button></div>
    <div class="lib">
      <nav class="lib-types" aria-label="Library types">${libIndex.map((t) => `<a href="#/library/${t.key}" class="${t.exists ? "" : "missing"}" ${t.key === key ? 'aria-current="page"' : ""} title="${esc(t.path)}">${esc(t.label)}</a>`).join("")}</nav>
      <div>
        <div class="toolbar">
          <input class="field" type="search" id="lib-q" placeholder="Search ${esc(cur.label.toLowerCase())}" value="${esc(libState.q)}" aria-label="Search">
          <div class="chips" role="group" aria-label="View"><button class="chip" type="button" data-view="tiles" aria-pressed="${libView === "tiles"}">Covers</button><button class="chip" type="button" data-view="folders" aria-pressed="${libView === "folders"}">Folders</button></div>
          ${libView === "tiles" ? `<div class="chips" role="group" aria-label="Sort"><button class="chip" type="button" data-sort="recent" aria-pressed="${libState.sort === "recent"}">Recently added</button><button class="chip" type="button" data-sort="name" aria-pressed="${libState.sort === "name"}">A to Z</button></div>` : ""}
          <span class="hint" id="lib-count"></span>
        </div>
        <div class="sheet" id="lib-sheet"></div><div class="more" id="lib-more"></div>
      </div>
    </div>`;
  view.querySelectorAll("[data-view]").forEach((c) => c.addEventListener("click", () => {
    libView = c.dataset.view; try { localStorage.setItem("libView", libView); } catch {}
    location.hash = `#/library/${key}`; Library(key);
  }));
  let t;
  if (libView === "folders") {
    $("#lib-q").placeholder = "Search this folder and below";
    $("#lib-q").addEventListener("input", (e) => { clearTimeout(t); t = setTimeout(() => { libState.q = e.target.value; libFolder(key, folder || cur.path, g); }, 300); });
    $("#lib-refresh").addEventListener("click", () => libFolder(key, folder || cur.path, g));
    if (!cur.exists) { $("#lib-sheet").innerHTML = `<p class="empty-note">This folder doesn't exist yet: <code>${esc(cur.path)}</code></p>`; return; }
    await libFolder(key, folder || cur.path, g);
    return;
  }
  $("#lib-q").addEventListener("input", (e) => { clearTimeout(t); t = setTimeout(() => { libState.q = e.target.value; loadLibrary(true, g); }, 250); });
  view.querySelectorAll("[data-sort]").forEach((c) => c.addEventListener("click", () => { libState.sort = c.dataset.sort; Library(key); }));
  $("#lib-refresh").addEventListener("click", async () => { await api("/api/library/refresh", { method: "POST" }); libIndex = null; libState.key = null; Library(key); });
  if (!cur.exists) { $("#lib-sheet").innerHTML = `<p class="empty-note">This folder doesn't exist yet: <code>${esc(cur.path)}</code></p>`; return; }
  await loadLibrary(true, g);
}
let libView = (() => { try { return localStorage.getItem("libView") || "tiles"; } catch { return "tiles"; } })();
async function libFolder(key, path, g) {
  const p = new URLSearchParams({ path, q: libState.q || "", deep: libState.q ? 1 : 0, limit: libState.q ? 300 : 2000 });
  const r = await api(`/api/folders/list?${p}`).catch((e) => { toast(e.message, true); return null; });
  if (!r || !live(g) || !$("#lib-sheet")) return;
  const href = (x) => `#/library/${key}/${encodeURIComponent(x)}`;
  const root = libIndex.find((t) => t.key === key);
  const crumbs = r.crumbs.length ? r.crumbs : [{ name: root?.label || key, path }];
  $("#lib-count").textContent = r.deep ? `${plural(r.total, "match", "matches")}${r.capped ? " (first ones only, narrow the search)" : ""}` : plural(r.total, "item", "items");
  $("#lib-sheet").className = "";
  const up = !r.deep && crumbs.length > 1 ? `<a class="f-row up" href="${href(crumbs[crumbs.length - 2].path)}"><span class="f-icon">${svg("up")}</span><span class="f-name"><b>Up one level</b></span></a>` : "";
  $("#lib-sheet").innerHTML = `<nav class="crumbs lib-crumbs" aria-label="Folder path">${crumbs.map((c, i) => i === crumbs.length - 1 ? `<b>${esc(c.name)}</b>` : `<a href="${href(c.path)}">${esc(c.name)}</a><span aria-hidden="true">/</span>`).join("")}</nav>
    <div class="f-list">${up}${r.entries.length ? r.entries.map((e) => fRow(e, root?.adult, false, href)).join("") : `<p class="empty-note">${libState.q ? "Nothing matches." : "This folder is empty."}</p>`}</div>`;
  $("#lib-more").innerHTML = "";
  $("#lib-sheet").querySelectorAll("[data-act]").forEach((el) => el.addEventListener("click", async (ev) => {
    ev.preventDefault();
    const a = await api(`/api/activity/${el.dataset.act}`).catch(() => null);
    if (a && live(g)) openDrawer(a);
  }));
}
async function loadLibrary(reset, g = gen) {
  const base = reset ? [] : libState.items;
  const key = libState.key;
  const p = new URLSearchParams({ q: libState.q, sort: libState.sort, offset: base.length, limit: 60 });
  const r = await api(`/api/library/${key}?${p}`);
  if (!live(g) || !$("#lib-sheet") || key !== libState.key) return;
  $("#lib-sheet").className = "sheet";
  libState.items = base;
  libState.items = libState.items.concat(r.items);
  const group = LIB_GROUP[key] || "other";
  $("#lib-count").textContent = plural(r.total, "item", "items");
  $("#lib-sheet").innerHTML = libState.items.length ? libState.items.map((it) => `<div class="tile ${r.adult ? "adult" : ""}" style="cursor:default">
      ${thumbHTML(`/api/thumb?path=${encodeURIComponent(it.path)}`, group, it.path, LIB_SHAPE[key] || "")}
      <span class="t" title="${esc(it.path)}">${esc(it.name)}</span>
      ${it.parent || it.count ? `<span class="s">${esc(it.parent)}${it.parent && it.count ? ", " : ""}${it.count ? plural(it.count, "file", "files") : ""}</span>` : ""}
      ${it.open ? `<a class="open-in" href="${esc(it.open.url)}" target="_blank" rel="noopener">Open in ${esc(it.open.app)}</a>` : ""}
    </div>`).join("") : `<p class="empty-note">${libState.q ? "Nothing matches." : "Nothing here yet."}</p>`;
  $("#lib-more").innerHTML = libState.items.length < r.total ? `<button class="btn" type="button" id="lib-load">Show more (${r.total - libState.items.length} left)</button>` : "";
  $("#lib-load")?.addEventListener("click", () => loadLibrary(false, g));
}

// ---------------------------------------------------------------- settings
async function Status(host = view) {
  const g = gen;
  const s = await api("/api/settings");
  if (!live(g)) return;
  const tr = (k, v) => `<tr><td>${esc(k)}</td><td>${v}</td></tr>`;
  const LABEL = { movies: "Movies", series: "TV shows", documentaries: "Documentaries", home_videos: "Home videos", music_videos: "Music videos", courses: "Courses", music: "Music", podcasts: "Podcasts", audiobooks: "Audiobooks", ebooks: "Ebooks", comics: "Comics", sheet_music: "Sheet music", photos: "Photos", roms: "Games (ROMs)", software: "Software", adult: "Adult videos", adult_pictures: "Adult pictures", _review: "Review", "_review/adult_flagged": "Adult: flagged", "_review/adult_unclassified": "Adult: unclassified", "_review/adult_disabled": "Adult: module off" };
  host.innerHTML = `<h2>Status</h2><p class="lede">What the sorter is using right now.</p>
  <div class="settings">
    <section><h2>Sorting</h2><table>
      ${tr("Mode", s.dry_run ? "Dry run: shows where files would go, moves nothing" : "Live")}
      ${tr("File operation", esc(s.mode) + (s.mode === "hardlink" ? `, falls back to ${esc(s.hardlink_fallback)} across shares` : ""))}
      ${tr("Confidence needed", `${Math.round(s.min_confidence * 100)}%`)}
      ${tr("Scan", `every ${Math.round(s.scan_interval / 60)} min, after files have been still for ${s.settle_seconds} s${s.max_items_per_scan ? `, at most ${s.max_items_per_scan} items per inbox each time` : ""}`)}
      ${tr("Content types", esc(s.modules.join(", ")))}
    </table>
    <div class="acts" style="margin-top:12px"><button class="btn" type="button" id="clear-dry">Clear dry-run history</button>
      <small class="muted">Removes the dry-run entries from Activity and the Queue. Nothing on disk changes; the items are checked again on the next scan.</small></div></section>
    <section><h2>Inboxes</h2><table>
      ${s.inboxes.auto.map((p) => tr("General", `<code>${esc(p)}</code>`)).join("")}
      ${s.inboxes.adult.map((p) => tr("Adult", `<code>${esc(p)}</code>`)).join("")}
    </table></section>
    <section><h2>Never picked up</h2><table>
      ${tr("Patterns (EXCLUDE)", s.exclude.length ? s.exclude.map((x) => `<code>${esc(x)}</code>`).join(" ") : "None")}
      ${s.ignored.length ? s.ignored.map((p) => `<tr><td>Ignored</td><td><code>${esc(p)}</code> <button class="btn" type="button" data-unignore="${esc(p)}">Stop ignoring</button></td></tr>`).join("") : tr("Ignored", "Nothing. Right-click an item on the Queue page and choose Ignore permanently.")}
    </table></section>
    <section><h2>Where each type is filed</h2><table>
      ${Object.entries(s.paths).map(([k, v]) => tr(LABEL[k] || k, `<code>${esc(v)}</code>`)).join("")}
    </table></section>
    <section><h2>Services</h2><table>
      ${tr("AI endpoint", `<code>${esc(s.ai.url)}</code>, model <code>${esc(s.ai.model)}</code>`)}
      ${tr("Adult labelling", s.ai.adult_vision ? `On, model <code>${esc(s.ai.adult_model)}</code>` : "Off (Stash fingerprints only)")}
      ${tr("TMDB", s.tmdb ? "Key set" : "No key: movies and TV fall back to the AI")}
      ${tr("Stash tag sync", s.stash ? "On" : "Off")}
      ${Object.entries(s.apps).map(([k, v]) => tr(`Open in ${({ jellyfin: "Jellyfin", stash: "Stash", abs: "Audiobookshelf", paperless: "Paperless" })[k]}`, v ? `<code>${esc(v)}</code>` : `Not set (<code>APP_URL_${k.toUpperCase()}</code>)`)).join("")}
    </table></section>
  </div>`;
  host.querySelectorAll("[data-unignore]").forEach((b) => b.addEventListener("click", async () => {
    await api("/api/ignored/remove", { method: "POST", json: { path: b.dataset.unignore } });
    toast("It will be picked up again on the next scan"); Settings("status");
  }));
  $("#clear-dry").addEventListener("click", async (e) => {
    e.target.disabled = true;
    const r = await api("/api/clear-dry-run", { method: "POST" }).catch((err) => { toast(err.message, true); return null; });
    e.target.disabled = false;
    if (r) toast(r.removed ? `Cleared ${plural(r.removed, "dry-run entry", "dry-run entries")}` : "No dry-run entries to clear");
  });
}

route();
refreshBadge();
