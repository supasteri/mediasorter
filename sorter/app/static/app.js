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
  } catch (e) { /* ignore */ }
}

// ---------------------------------------------------------------- router
let poll = null;
let gen = 0;                                   // bumped on every navigation / re-render
const live = (g) => g === gen;
const routes = { overview: Overview, activity: Activity, review: Review, library: Library, settings: Settings };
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
  const state = sum.scanning ? "Sorting now" : sum.dry_run ? "Dry run" : "Sorting live";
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
          </dl>
          <button class="btn" id="scan-now" type="button" ${sum.scanning ? "disabled" : ""}>${sum.scanning ? "Scanning" : "Scan now"}</button>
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
  bindTiles(act.items);
  poll = setInterval(async () => {
    if (document.hidden || $("#drawer-root").firstChild) return;
    const s = await api("/api/summary").catch(() => null);
    if (s && live(g) && (s.last_scan !== sum.last_scan || s.scanning !== sum.scanning)) Overview();
  }, 10000);
}

async function scanNow() {
  const b = $("#scan-now");
  if (b) { b.disabled = true; b.textContent = "Scanning"; }
  await api("/scan", { method: "POST" });
  toast("Scan started");
  setTimeout(route, 2500);
}

// ---------------------------------------------------------------- tiles & drawer
function tile(it) {
  const flag = it.undone ? `<span class="flag">Undone</span>` : it.attention ? `<span class="flag att">${it.kind.includes("duplicate") ? "Duplicate" : it.kind.includes("flagged") ? "Flagged" : "Needs a look"}</span>` : it.dry ? `<span class="flag dry">Dry run</span>` : "";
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
    <div class="acts">${canUndo ? `<button class="btn danger" id="dr-undo" type="button">Undo this</button>` : ""}</div>
    <details class="raw" style="margin-top:22px"><summary>All details</summary><pre>${esc(JSON.stringify(m, null, 2))}</pre></details>
  </aside>`;
  const close = () => closeDrawer();
  $(".scrim").addEventListener("click", close);
  $(".drawer .close").addEventListener("click", close);
  $(".drawer .close").focus();
  document.addEventListener("keydown", function esc_(e) { if (e.key === "Escape") { close(); document.removeEventListener("keydown", esc_); } });
  $("#dr-undo")?.addEventListener("click", async () => {
    try { await api(`/undo/${it.id}`, { method: "POST" }); toast("Undone"); close(); route(); }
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
async function Library(key) {
  const g = ++gen;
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
          <div class="chips" role="group" aria-label="Sort"><button class="chip" type="button" data-sort="recent" aria-pressed="${libState.sort === "recent"}">Recently added</button><button class="chip" type="button" data-sort="name" aria-pressed="${libState.sort === "name"}">A to Z</button></div>
          <span class="hint" id="lib-count"></span>
        </div>
        <div class="sheet" id="lib-sheet"></div><div class="more" id="lib-more"></div>
      </div>
    </div>`;
  let t;
  $("#lib-q").addEventListener("input", (e) => { clearTimeout(t); t = setTimeout(() => { libState.q = e.target.value; loadLibrary(true, g); }, 250); });
  view.querySelectorAll("[data-sort]").forEach((c) => c.addEventListener("click", () => { libState.sort = c.dataset.sort; Library(key); }));
  $("#lib-refresh").addEventListener("click", async () => { await api("/api/library/refresh", { method: "POST" }); libIndex = null; libState.key = null; Library(key); });
  if (!cur.exists) { $("#lib-sheet").innerHTML = `<p class="empty-note">This folder doesn't exist yet: <code>${esc(cur.path)}</code></p>`; return; }
  await loadLibrary(true, g);
}
async function loadLibrary(reset, g = gen) {
  const base = reset ? [] : libState.items;
  const key = libState.key;
  const p = new URLSearchParams({ q: libState.q, sort: libState.sort, offset: base.length, limit: 60 });
  const r = await api(`/api/library/${key}?${p}`);
  if (!live(g) || !$("#lib-sheet") || key !== libState.key) return;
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
async function Settings() {
  const g = ++gen;
  const s = await api("/api/settings");
  if (!live(g)) return;
  const tr = (k, v) => `<tr><td>${esc(k)}</td><td>${v}</td></tr>`;
  const LABEL = { movies: "Movies", series: "TV shows", documentaries: "Documentaries", home_videos: "Home videos", music_videos: "Music videos", courses: "Courses", music: "Music", podcasts: "Podcasts", audiobooks: "Audiobooks", ebooks: "Ebooks", comics: "Comics", sheet_music: "Sheet music", photos: "Photos", roms: "Games (ROMs)", software: "Software", adult: "Adult videos", adult_pictures: "Adult pictures", _review: "Review", "_review/adult_flagged": "Adult: flagged", "_review/adult_unclassified": "Adult: unclassified", "_review/adult_disabled": "Adult: module off" };
  view.innerHTML = `<div class="page-head"><div><h1>Settings</h1><p class="lede">What the sorter is using right now. Change these in <code>docker-compose.yml</code> or <code>/config/paths.json</code>, then restart the container.</p></div></div>
  <div class="settings">
    <section><h2>Sorting</h2><table>
      ${tr("Mode", s.dry_run ? "Dry run: shows where files would go, moves nothing" : "Live")}
      ${tr("File operation", esc(s.mode) + (s.mode === "hardlink" ? `, falls back to ${esc(s.hardlink_fallback)} across shares` : ""))}
      ${tr("Confidence needed", `${Math.round(s.min_confidence * 100)}%`)}
      ${tr("Scan", `every ${Math.round(s.scan_interval / 60)} min, after files have been still for ${s.settle_seconds} s${s.max_items_per_scan ? `, at most ${s.max_items_per_scan} items per inbox each time` : ""}`)}
      ${tr("Content types", esc(s.modules.join(", ")))}
    </table></section>
    <section><h2>Inboxes</h2><table>
      ${s.inboxes.auto.map((p) => tr("General", `<code>${esc(p)}</code>`)).join("")}
      ${s.inboxes.adult.map((p) => tr("Adult", `<code>${esc(p)}</code>`)).join("")}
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
}

route();
refreshBadge();
