"use strict";

/* ===================================================================
   Zyn Bot dashboard. No build step: plain JS talking to /api.
   Settings forms are generated from the schema the server sends.

   Layout of this file
     1. state + helpers
     2. design components (icons, badge, head, empty, search field,
        data table, confirm dialog, dropdowns, toasts, skeleton)
     3. login / guild picker / shell (sidebar + header + footer)
     4. router
     5. generic settings form + paged table + simple list
     6. pages (all API calls are unchanged from earlier stages)
   =================================================================== */

const S = { session: null, meta: null, gid: null, page: null, dirty: false, lastHash: "", reverting: false };
const app = document.getElementById("app");

/* ---------- small helpers ---------- */
const reduceMotion = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

async function api(path, opts = {}) {
  const init = { credentials: "same-origin", headers: { "X-Requested-With": "zyn-dashboard" }, ...opts };
  if (opts.body !== undefined) {
    init.headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(opts.body);
  }
  const res = await fetch("/api" + path, init);
  let data = null;
  try { data = await res.json(); } catch (_) { /* empty body */ }
  if (res.status === 401) { S.session = null; liveStop(); renderLogin(); throw new Error("Signed out"); }
  if (!res.ok) throw new Error((data && data.error) || `Request failed (${res.status})`);
  return data;
}
const G = (p) => api(`/guilds/${S.gid}${p}`);
const send = (method, p, body) => api(`/guilds/${S.gid}${p}`, { method, body });

/* Notifications */
function toast(msg, isErr = false) {
  const t = document.createElement("div");
  t.className = "toast" + (isErr ? " err" : "");
  t.textContent = msg;
  document.getElementById("toasts").append(t);
  setTimeout(() => { t.classList.add("out"); setTimeout(() => t.remove(), 260); }, isErr ? 6000 : 2600);
}
const guard = (fn) => async (...a) => { try { return await fn(...a); } catch (e) { if (e.message !== "Signed out") toast(e.message, true); } };

function when(ts) {
  if (!ts) return "—";
  return new Date(ts * 1000).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}
function span(sec) {
  if (!sec) return "";
  const u = [[86400, "d"], [3600, "h"], [60, "m"], [1, "s"]];
  const out = [];
  for (const [n, l] of u) if (sec >= n && out.length < 2) { out.push(Math.floor(sec / n) + l); sec %= n; }
  return out.join(" ");
}

/* ===================================================================
   Design components
   =================================================================== */

/* Icons: 24x24 stroke set. Values are static, trusted markup. */
const ICONS = {
  overview: '<rect x="3" y="3" width="7.5" height="7.5" rx="2"/><rect x="13.5" y="3" width="7.5" height="7.5" rx="2"/><rect x="3" y="13.5" width="7.5" height="7.5" rx="2"/><rect x="13.5" y="13.5" width="7.5" height="7.5" rx="2"/>',
  shield: '<path d="M12 3l7 3v5c0 5-3 8-7 10-4-2-7-5-7-10V6z"/>',
  antinuke: '<path d="M12 3l7 3v5c0 5-3 8-7 10-4-2-7-5-7-10V6z"/><path d="M12 8.5v4M12 15.6h.01"/>',
  antiraid: '<path d="M3 12h4l2.5-6 5 12 2.5-6H21"/>',
  antispam: '<path d="M3 5h18l-7 8.2V19l-4 2v-7.8z"/>',
  words: '<path d="M4 7V5h16v2M12 5v14M9 19h6"/>',
  trusted: '<path d="M15 21v-2a4 4 0 00-4-4H6a4 4 0 00-4 4v2"/><circle cx="8.5" cy="7" r="4"/><path d="M16.5 11l2 2 4-4"/>',
  cases: '<path d="M14 3H7a2 2 0 00-2 2v14a2 2 0 002 2h10a2 2 0 002-2V8z"/><path d="M14 3v5h5M9 13h6M9 17h6"/>',
  warns: '<path d="M12 3.5l9.5 16.5h-19z"/><path d="M12 10v4.5M12 17.4h.01"/>',
  tickets: '<path d="M3 8a2 2 0 012-2h14a2 2 0 012 2v2a2 2 0 000 4v2a2 2 0 01-2 2H5a2 2 0 01-2-2v-2a2 2 0 000-4z"/><path d="M13 6v12" stroke-dasharray="2 2.5"/>',
  "ticket-settings": '<path d="M4 6h9M19 6h1M4 12h3M13 12h7M4 18h11M21 18h-.01"/><circle cx="16" cy="6" r="2"/><circle cx="10" cy="12" r="2"/><circle cx="18" cy="18" r="2"/>',
  panels: '<rect x="3" y="3" width="18" height="18" rx="3"/><path d="M3 9h18M9 21V9"/>',
  blocked: '<circle cx="12" cy="12" r="9"/><path d="M5.6 5.6l12.8 12.8"/>',
  welcome: '<circle cx="12" cy="12" r="9"/><path d="M8 14s1.5 2 4 2 4-2 4-2M9 9.5h.01M15 9.5h.01"/>',
  levels: '<path d="M3 17l6-6 4 4 8-8"/><path d="M15 7h6v6"/>',
  general: '<rect x="3" y="4" width="18" height="7" rx="2.5"/><rect x="3" y="13" width="18" height="7" rx="2.5"/><path d="M7 7.5h.01M7 16.5h.01"/>',
  logs: '<path d="M8 6h13M8 12h13M8 18h13M3.5 6h.01M3.5 12h.01M3.5 18h.01"/>',
  ignored: '<path d="M3 3l18 18"/><path d="M10.6 10.6a2 2 0 002.8 2.8"/><path d="M9.9 5.2A9.9 9.9 0 0112 5c6 0 10 7 10 7a17 17 0 01-3.2 4.1M6.6 6.6A17 17 0 002 12s4 7 10 7a9.7 9.7 0 004-.9"/>',
  backups: '<ellipse cx="12" cy="5.5" rx="8" ry="3"/><path d="M4 5.5v6c0 1.7 3.6 3 8 3s8-1.3 8-3v-6M4 11.5v6c0 1.7 3.6 3 8 3s8-1.3 8-3v-6"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="M20.5 20.5L16 16"/>',
  chevron: '<path d="M6 9l6 6 6-6"/>',
  menu: '<path d="M4 7h16M4 12h16M4 17h10"/>',
  logout: '<path d="M9 21H5a2 2 0 01-2-2V5a2 2 0 012-2h4M16 17l5-5-5-5M21 12H9"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  swap: '<path d="M7 4L3 8l4 4M3 8h14M17 20l4-4-4-4M21 16H7"/>',
  arrow: '<path d="M5 12h14M13 6l6 6-6 6"/>',
  music: '<path d="M9 18V5l11-2v13"/><circle cx="6.5" cy="18" r="2.5"/><circle cx="17.5" cy="16" r="2.5"/>',
  musicbots: '<rect x="4" y="8" width="16" height="11" rx="3"/><path d="M12 8V4M9 13h.01M15 13h.01M9 16.5h6"/>',
  star: '<path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z"/>',
};
const ico = (n) => `<svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[n] || ICONS.overview}</svg>`;

/* Brand mark + chrome four-point stars (decoration only) */
const logoMark = `<svg viewBox="0 0 32 32" aria-hidden="true"><circle cx="16" cy="16" r="16" fill="#d8b4fe"/><path d="M16 6l8 3v6c0 5-3.4 8.6-8 11-4.6-2.4-8-6-8-11V9z" fill="#220135"/></svg>`;
const starDefs = `<svg width="0" height="0" style="position:absolute" aria-hidden="true"><defs>
  <linearGradient id="starg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#f5effa"/><stop offset=".45" stop-color="#520380"/><stop offset=".7" stop-color="#220135"/><stop offset="1" stop-color="#d8b4fe"/></linearGradient>
  <linearGradient id="starr" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#f5effa"/><stop offset=".5" stop-color="#7a3fb0"/><stop offset="1" stop-color="#d8b4fe"/></linearGradient>
  <clipPath id="starclip" clipPathUnits="objectBoundingBox"><path d="M.5 .03C.53 .33 .67 .47 .97 .5 .67 .53 .53 .67 .5 .97 .47 .67 .33 .53 .03 .5 .33 .47 .47 .33 .5 .03z"/></clipPath></defs></svg>`;
const star = (cls) => `<span class="star ${cls}" aria-hidden="true"><span class="star-idle"><svg class="star-art" viewBox="0 0 100 100" focusable="false"><path d="M50 3C53 33 67 47 97 50 67 53 53 67 50 97 47 67 33 53 3 50 33 47 47 33 50 3z" fill="url(#starg)" stroke="url(#starr)" stroke-width="1.6" stroke-linejoin="round"/></svg><i class="star-sheen"></i></span><i class="star-hit"></i></span>`;

/* Badge pill: small label with a round icon, used above every page title */
const badge = (text, icon = "star") => `<span class="badge"><i>${ico(icon)}</i>${esc(text)}</span>`;

/* Page heading */
function head(title, intro) {
  const nav = NAV.find((n) => n[0] === S.page);
  const label = S.page === "overview" ? "Overview" : (nav && nav[2]) || "Dashboard";
  const deco = S.page === "overview" ? star("") + star("b") : "";
  return `<div class="page-head">${deco}${badge(label, nav ? nav[3] : "overview")}<h1>${esc(title)}</h1>${intro ? `<p>${esc(intro)}</p>` : ""}</div>`;
}

/* Avatars / people */
function avatar(u, cls = "") {
  if (u && u.avatar) return `<img class="avatar round sm ${cls}" src="${esc(u.avatar)}" alt="" loading="lazy">`;
  return `<span class="avatar round sm ${cls}">${esc((u && u.name || "?").slice(0, 1).toUpperCase())}</span>`;
}
function who(users, id) {
  const u = users && users[String(id)];
  if (!id) return `<span class="muted">—</span>`;
  return `<span class="who">${avatar(u)}${esc(u ? u.name : id)}</span>`;
}
function userObj(u) { return `<span class="who">${avatar(u)}${esc(u ? u.name : "?")}</span>`; }

/* Empty + loading states */
function empty(title, text, icon = "overview") {
  return `<div class="empty"><div class="chipicon">${ico(icon)}</div><b>${esc(title)}</b>${esc(text)}</div>`;
}
function skeleton(el) { el.innerHTML = `<div class="skeleton" aria-busy="true"><i></i><i></i><i></i><i></i></div>`; }

/* The bot stores some names in Spanish; the dashboard shows them in English. */
const LOG_EN = {
  mensajes: ["Messages", "Edited and deleted messages, and purges"],
  miembros: ["Members", "Joins, leaves, nicknames, roles and avatars"],
  servidor: ["Server", "Channels, roles, emojis, webhooks and invites"],
  voz: ["Voice", "Voice channel activity"],
  moderacion: ["Moderation", "Sanctions applied (cases)"],
  apelaciones: ["Appeals", "Sanction appeals and their resolutions"],
  tickets: ["Tickets", "Ticket opened/closed events and transcripts"],
  seguridad: ["Security", "Anti-nuke, anti-raid and anti-spam"],
};
const PRIORITY_EN = { baja: "Low", media: "Medium", alta: "High", urgente: "Urgent" };

/* Search field (used in table toolbars) */
function searchField(name, placeholder, label) {
  return `<label class="search">${ico("search")}<input type="search" name="${esc(name)}" placeholder="${esc(placeholder)}" inputmode="numeric" autocomplete="off" aria-label="${esc(label || placeholder)}"></label>`;
}

/* Data table. cols: [[label, fn(row, ctx), className]]. td gets data-label so it can become a card on phones. */
function dataTable(cols, items, ctx) {
  return `<div class="tablewrap"><table><thead><tr>${cols.map(([l, , c]) =>
    `<th class="${c || ""}">${esc(l)}</th>`).join("")}</tr></thead><tbody>${items.map((r) =>
    `<tr>${cols.map(([l, fn, c]) => `<td class="${c || ""}" data-label="${esc(l)}">${fn(r, ctx)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
}

/* Count-up for numbers marked data-n (skipped when the user prefers reduced motion) */
function countUp(root) {
  if (reduceMotion()) return;
  root.querySelectorAll("[data-n]").forEach((el) => {
    const to = parseFloat(el.dataset.n), dec = (el.dataset.n.split(".")[1] || "").length, t0 = performance.now();
    const tick = (now) => {
      const p = Math.min(1, (now - t0) / 900);
      el.textContent = (to * (1 - Math.pow(1 - p, 3))).toFixed(dec);
      if (p < 1) requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  });
}

/* Confirmation dialog. Resolves true on confirm, false on cancel / Escape / backdrop. */
function confirmDialog({ title, text, confirmLabel = "Confirm", cancelLabel = "Cancel", danger = false, reason = null }) {
  return new Promise((resolve) => {
    const prev = document.activeElement;
    const el = document.createElement("div");
    el.className = "modal";
    el.innerHTML = `<div class="dialog" role="alertdialog" aria-modal="true" aria-labelledby="dlg-t" aria-describedby="dlg-d">
      <div class="chipicon">${ico(danger ? "warns" : "shield")}</div>
      <h3 id="dlg-t">${esc(title)}</h3><p id="dlg-d">${esc(text)}</p>
      ${reason ? `<label class="field"><span>${esc(reason.label)}</span><textarea id="dlg-r" rows="3" maxlength="${reason.max || 500}" placeholder="${esc(reason.placeholder || "")}"></textarea></label>` : ""}
      <div class="dialog-actions"><button class="btn ghost" data-r="0">${esc(cancelLabel)}</button>
      <button class="btn ${danger ? "solid-danger" : "primary"}" data-r="1">${esc(confirmLabel)}</button></div></div>`;
    const done = (v) => {
      document.removeEventListener("keydown", onKey, true);
      const typed = el.querySelector("#dlg-r");
      const note = typed ? typed.value.trim() : "";
      el.remove();
      if (prev && prev.focus) prev.focus();
      // With a reason field, a confirmed dialog resolves to {reason}; otherwise to true.
      resolve(v && reason ? { reason: note } : v);
    };
    const onKey = (e) => {
      if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); done(false); }
      if (e.key === "Tab") {
        const b = [...el.querySelectorAll("button, textarea")];
        const i = b.indexOf(document.activeElement);
        e.preventDefault();
        b[(i + (e.shiftKey ? -1 : 1) + b.length) % b.length].focus();
      }
    };
    el.addEventListener("click", (e) => {
      if (e.target === el) return done(false);
      const b = e.target.closest("[data-r]");
      if (b) done(b.dataset.r === "1");
    });
    document.addEventListener("keydown", onKey, true);
    document.body.append(el);
    (el.querySelector("#dlg-r") || el.querySelector('[data-r="1"]')).focus();
  });
}

/* Dropdown menus: any .dd containing [data-dd] + .menu is handled globally (see boot). */
function closeMenus(except) {
  document.querySelectorAll(".dd").forEach((d) => {
    if (d === except) return;
    const m = d.querySelector(".menu"), t = d.querySelector("[data-dd]");
    if (m) m.hidden = true;
    if (t) t.setAttribute("aria-expanded", "false");
  });
}
function closeDrawer() {
  const side = document.getElementById("side"), scrim = document.getElementById("scrim"), b = document.getElementById("burger");
  if (side) side.classList.remove("open");
  if (scrim) scrim.classList.remove("open");
  if (b) b.setAttribute("aria-expanded", "false");
}

async function logout() {
  try { await fetch("/auth/logout", { method: "POST", credentials: "same-origin", headers: { "X-Requested-With": "zyn-dashboard" } }); } catch (_) {}
  S.session = null; S.meta = null; S.gid = null;
  history.replaceState(null, "", "/");
  renderLogin();
}

/* ---------- login ---------- */
function renderLogin() {
  const failed = new URLSearchParams(location.search).get("login") === "failed";
  app.innerHTML = `${starDefs}
    <main class="landing">
      <div class="lnav"><span class="brand">${logoMark}Zyn Bot</span><a class="btn small" href="/auth/login">Sign in</a></div>
      <section class="hero">
        ${star("s1")}${star("s2")}${star("s3")}
        <img class="mascot" src="/static/mascot.svg" alt="" aria-hidden="true" width="400" height="500" decoding="async">
        ${badge("Discord server dashboard", "shield")}
        <h1 class="grad-text">Your server's security, from the browser.</h1>
        <p>Sign in with Discord to manage anti-nuke, anti-raid, tickets, logs and everything else for servers where you're an admin.</p>
        <div class="actions"><a class="btn primary" href="/auth/login">Sign in with Discord</a></div>
        ${failed ? `<div class="notice" role="alert">Sign-in didn't complete. Try again.</div>` : ""}
      </section>
      <section class="feat" aria-label="What you can manage">
        <div><div class="chipicon">${ico("antinuke")}</div><h3>Protection</h3><p>Anti-nuke, anti-raid, anti-spam and a word filter, armed or off from one place.</p></div>
        <div><div class="chipicon">${ico("cases")}</div><h3>Moderation</h3><p>Browse cases and warnings, and take a warning off a member's record.</p></div>
        <div><div class="chipicon">${ico("tickets")}</div><h3>Tickets &amp; logs</h3><p>Ticket settings, panels, blocked members and where each log is posted.</p></div>
      </section>
    </main>`;
}

/* ---------- navigation ---------- */
const NAV = [
  ["overview", "Overview", null, "overview"],
  ["ss-home", "My Profile", "Self-Service", "ssuser"], ["ss-onboarding", "Getting Started", "Self-Service", "ssuser"], ["ss-roles", "My Roles", "Self-Service", "sstag"],
  ["ss-requests", "My Requests", "Self-Service", "ssinbox"], ["ss-history", "My Record", "Self-Service", "sshist"],
  ["ss-prefs", "Preferences", "Self-Service", "sssliders"], ["ss-queue", "Request Queue", "Self-Service", "ssinbox"], ["ss-panels", "Role Panels", "Self-Service", "sstag"],
  ["activity", "Server Feed", "Activity", "affeed"],
  ["announcements", "Announcements", "Announcements", "anmegaphone"],
  ["roles", "Roles", "Roles", "sstag"],
  ["onboarding", "Onboarding", "Members", "users"],
  ["automations", "Automations", "Automation", "bolt"],
  ["automation-runs", "Run History", "Automation", "logs"],
  ["antinuke", "Anti-nuke", "Protection", "antinuke"], ["antiraid", "Anti-raid", "Protection", "antiraid"],
  ["antispam", "Anti-spam", "Protection", "antispam"], ["words", "Word filter", "Protection", "words"],
  ["trusted", "Trusted users", "Protection", "trusted"],
  ["mod-overview", "Moderation Overview", "Moderation", "modhome"], ["mod-members", "Member Intelligence", "Moderation", "users"],
  ["mod-actions", "Moderation Actions", "Moderation", "bolt"],
  ["cases", "Cases", "Moderation", "cases"], ["warns", "Warnings", "Moderation", "warns"],
  ["mod-messages", "Message Manager", "Moderation", "message"], ["mod-reports", "Reports & Appeals", "Moderation", "flag"],
  ["mod-logs", "Moderator Logs", "Moderation", "logs"], ["mod-notes", "Staff Notes", "Moderation", "note"],
  ["mod-staff", "Staff Activity", "Moderation", "users"], ["mod-permissions", "Permissions", "Moderation", "shield"],
  ["mod-automod", "Auto Moderation", "Moderation", "antispam"], ["mod-lockdown", "Lockdown", "Moderation", "lock"],
  ["tickets", "Tickets", "Tickets", "tickets"], ["ticket-settings", "Ticket settings", "Tickets", "ticket-settings"],
  ["panels", "Panels", "Tickets", "panels"], ["blocked", "Blocked members", "Tickets", "blocked"],
  ["welcome", "Welcome & goodbye", "Community", "welcome"], ["levels", "Levels", "Community", "levels"],
  ["general", "General", "Server", "general"], ["logs", "Log channels", "Server", "logs"],
  ["ignored", "Ignored", "Server", "ignored"], ["backups", "Backups", "Server", "backups"],
  ["music", "Music settings", "Music", "music"], ["musicbots", "Music bots", "Music", "musicbots"],
];

/* Moderation V2: staff below admin (guild.staff_only) only get the Moderation pages that use /mod/* endpoints.
   Cases and Warnings still use the admin-only routes until phase 3b, so they are not offered to staff. */
const STAFF_PAGES = new Set(["automation-runs", "cases", "warns", "mod-overview", "mod-members", "mod-actions", "mod-messages", "mod-reports", "mod-logs", "mod-notes", "mod-staff", "mod-automod", "mod-lockdown", "activity", "announcements", "roles", "onboarding", "automations"]);

/* Self-Service Panel (Feature 1): pages every member of a server can open (guild.self_service). A member who is not
   staff (guild.member_only) gets ONLY these pages; the Request Queue is for staff and admins. */
const SS_MEMBER = new Set(["ss-home", "ss-onboarding", "ss-roles", "ss-requests", "ss-history", "ss-prefs"]);
const homePage = (g) => (g && g.member_only ? "ss-home" : (g && g.staff_only ? "mod-overview" : "overview"));
function pageVisible(g, id) {
  if (!g) return true;
  if (g.member_only) return SS_MEMBER.has(id);
  if (id.startsWith("ss-")) return id === "ss-queue" || id === "ss-panels" || !!g.self_service;
  return !(g.staff_only && !STAFF_PAGES.has(id));
}

function shell() {
  const g = S.session.guilds.find((x) => x.id === S.gid);
  const cur = NAV.find((n) => n[0] === S.page);
  let lastGroup = "__";
  const prevActive = document.querySelector("nav a[aria-current]");
  const prevTop = prevActive ? prevActive.getBoundingClientRect().top : null;
  const firstShell = !S.shellSeen; S.shellSeen = true;
  let k = 0;
  const links = NAV.filter(([id]) => (id !== "musicbots" || S.session.music_admin) && pageVisible(g, id)).map(([id, label, group, icon]) => {
    const heading = group !== lastGroup && group ? `<h4 style="--k:${k++}">${esc(group)}</h4>` : "";
    lastGroup = group;
    return `${heading}<a style="--k:${k++}" href="#/${S.gid}/${id}" ${id === S.page ? 'aria-current="page"' : ""}>${ico(icon)}<span>${esc(label)}</span></a>`;
  }).join("");
  const icon = (x) => x.icon ? `<img class="avatar" src="${esc(x.icon)}" alt="">`
    : `<span class="avatar">${esc(x.name.slice(0, 1).toUpperCase())}</span>`;
  const others = S.session.guilds.filter((x) => x.id !== S.gid)
    .map((x) => `<button data-guild="${x.id}">${icon(x)}<span>${esc(x.name)}</span></button>`).join("");
  app.innerHTML = `${starDefs}
    <div class="shell">
      <aside class="side${firstShell ? " intro" : ""}" id="side" aria-label="Main navigation">
        <a class="brand" href="#/${S.gid}/${homePage(g)}"><img class="mascot-avatar" src="/static/mascot.svg" alt="" aria-hidden="true" width="30" height="30" decoding="async">Zyn Bot</a>
        <div class="guild-switch dd">
          <button class="guild-btn" id="gswitch" data-dd aria-haspopup="true" aria-expanded="false">
            ${g ? icon(g) : ""}<span><b>${esc(g ? g.name : "")}</b><small>${g ? g.members.toLocaleString() + " members" : ""}</small></span>${ico("swap")}
          </button>
          <div class="menu" id="gmenu" hidden>${others}${others ? "<hr>" : ""}
            <button data-guild="">${ico("general")}<span>All servers</span></button>
            <a href="${esc(S.session.invite)}" target="_blank" rel="noopener">${ico("plus")}<span>Add the bot to a server</span></a>
          </div>
        </div>
        <nav>${links}</nav>
      </aside>
      <div class="scrim" id="scrim"></div>
      <div class="content">
        <header class="bar"><div class="bar-in">
          <button class="btn ghost burger" id="burger" aria-label="Open menu" aria-controls="side" aria-expanded="false">${ico("menu")}</button>
          <div class="crumb"><b>${esc(g ? g.name : "Dashboard")}</b><span class="sep">/</span><span>${esc(cur ? cur[1] : "Overview")}</span></div>
          <div class="dd">
            <button class="userbtn" id="userbtn" data-dd aria-haspopup="true" aria-expanded="false">${avatar(S.session.user)}<span class="uname">${esc(S.session.user.name)}</span>${ico("chevron")}</button>
            <div class="menu right" hidden>
              <div class="label">Signed in as ${esc(S.session.user.name)}</div>
              <button id="logout">${ico("logout")}<span>Sign out</span></button>
            </div>
          </div>
        </div></header>
        <main class="main" id="main"></main>
        <footer class="foot">
          <div class="foot-top"><span>${esc(g ? g.name : "Zyn Bot")} · managed with Zyn Bot</span>
            <a href="${esc(S.session.invite)}" target="_blank" rel="noopener">Add the bot to a server</a></div>
          <div class="word" aria-hidden="true"><b>Zyn</b><em>Bot</em></div>
        </footer>
      </div>
    </div>`;
  const side = document.getElementById("side"), scrim = document.getElementById("scrim"), burger = document.getElementById("burger");
  burger.onclick = () => {
    const open = !side.classList.contains("open");
    side.classList.toggle("open", open); scrim.classList.toggle("open", open);
    burger.setAttribute("aria-expanded", String(open));
  };
  scrim.onclick = closeDrawer;
  const nowActive = document.querySelector("nav a[aria-current]");
  if (prevTop !== null && nowActive && !reduceMotion()) {
    const dy = prevTop - nowActive.getBoundingClientRect().top;
    if (Math.abs(dy) > 2) nowActive.animate([{ transform: `translateY(${dy}px)` }, { transform: "none" }], { duration: 420, easing: "cubic-bezier(.2,.8,.2,1)" });
  }
  document.getElementById("gmenu").onclick = (e) => {
    const b = e.target.closest("[data-guild]");
    if (b) location.hash = b.dataset.guild ? `#/${b.dataset.guild}/overview` : "#/";
  };
  document.getElementById("logout").onclick = logout;
  return document.getElementById("main");
}

/* ---------- guild picker ---------- */
function renderPicker() {
  const gs = S.session.guilds;
  const cards = gs.map((g) => `<a class="srv" href="#/${g.id}/${homePage(g)}" aria-label="${g.member_only ? "Open" : "Manage"} ${esc(g.name)}">
      ${g.icon ? `<img class="avatar" src="${esc(g.icon)}" alt="">` : `<span class="avatar">${esc(g.name.slice(0, 1).toUpperCase())}</span>`}
      <span class="info"><b>${esc(g.name)}</b><small>${g.members.toLocaleString()} members${g.member_only ? " · member" : g.staff_only ? " · staff access" : ""}</small></span>
      <span class="go">${ico("arrow")}</span></a>`).join("");
  app.innerHTML = `${starDefs}
    <main class="landing">
      <div class="lnav"><span class="brand">${logoMark}Zyn Bot</span>
        <button class="btn small" id="logout2">Sign out</button></div>
      <section class="hero pick" style="margin-top:clamp(40px,8vh,90px)">
        ${star("s1")}${star("s3")}
        <img class="mascot" src="/static/mascot.svg" alt="" aria-hidden="true" width="400" height="500" decoding="async">
        ${badge("Signed in as " + S.session.user.name, "trusted")}
        <h1 class="grad-text">Pick a server</h1>
        <p>${gs.length ? gs.some((g) => g.member_only) ? "These are the servers where the bot is present and you're a member. Open one to manage your own roles, requests and settings." : gs.some((g) => g.staff_only) ? "These are the servers where the bot is present and you're an admin or a member of the moderation staff." : "These are the servers where the bot is present and you're an admin." :
          "The bot isn't in any server you manage yet. Add it to one to get started."}</p>
        <div class="srvgrid">${cards}
          <a class="srv add" href="${esc(S.session.invite)}" target="_blank" rel="noopener">
            <span class="chipicon">${ico("plus")}</span>
            <span class="info"><b>Add the bot to a server</b><small>Opens Discord to invite Zyn Bot</small></span>
            <span class="go">${ico("arrow")}</span></a>
        </div>
      </section>
    </main>`;
  document.getElementById("logout2").onclick = logout;
}

/* ---------- router ---------- */
function progress(state) {
  let el = document.getElementById("progress");
  if (!el) { el = document.createElement("div"); el.id = "progress"; document.body.append(el); }
  if (state === "run") { el.className = ""; void el.offsetWidth; el.className = "run"; }
  else { el.className = "done"; }
}
async function route() {
  progress("run");
  try { await routeInner(); } finally { progress("done"); }
}
async function routeInner() {
  if (!S.session) { try { S.session = await api("/session"); } catch (_) { return; } }
  if (S.reverting) { S.reverting = false; return; }   // we only changed the hash back after a cancelled leave
  if (S.dirty && !(await confirmDialog({
    title: "Leave without saving?", text: "You have unsaved changes on this page. If you leave now they will be lost.",
    confirmLabel: "Leave page", cancelLabel: "Stay", danger: true }))) {
    S.reverting = true; location.hash = S.lastHash; return;
  }
  setDirty(false, null);
  liveStop();                       // any navigation closes the live socket of the page we are leaving
  S.lastHash = location.hash;
  const m = location.hash.match(/^#\/(\d+)\/([\w-]+)/);
  if (!m) { S.gid = null; return renderPicker(); }
  const guildSel = S.session.guilds.find((g) => g.id === m[1]);
  if (!guildSel) { location.hash = "#/"; return; }
  if (!pageVisible(guildSel, m[2]) || (guildSel.staff_only && !guildSel.member_only && !STAFF_PAGES.has(m[2]) && !m[2].startsWith("ss-"))) { location.hash = `#/${m[1]}/${homePage(guildSel)}`; return; }
  if (S.gid !== m[1] || !S.meta) {
    S.gid = m[1]; S.meta = null;
    if (guildSel.staff_only) S.meta = { staff_only: true, guild: guildSel };       // /meta is admin-only
    else try { S.meta = await G("/meta"); } catch (e) { toast(e.message, true); location.hash = "#/"; return; }
  }
  S.page = PAGES[m[2]] ? m[2] : homePage(guildSel);
  const main = shell();
  skeleton(main);
  window.scrollTo(0, 0);
  try { await PAGES[S.page](main); } catch (e) {
    if (e.message !== "Signed out") main.innerHTML = head("Couldn't load this page", e.message);
  }
}

/* ---------- option lists from server meta ---------- */
function options(kind, current) {
  const list = kind === "role" ? S.meta.roles : kind === "category" ? S.meta.categories : S.meta.channels;
  const prefix = kind === "channel" ? "#" : "";
  let html = `<option value="">None</option>`;
  let found = !current;
  for (const o of list) {
    if (o.id === current) found = true;
    const grp = o.category && kind === "channel" ? ` (${o.category})` : "";
    html += `<option value="${o.id}" ${o.id === current ? "selected" : ""}>${prefix}${esc(o.name)}${esc(grp)}</option>`;
  }
  if (!found) html += `<option value="${esc(current)}" selected>Deleted (${esc(current)})</option>`;
  return html;
}

/* ===================================================================
   Generic settings form
   view = { title, intro, groups:[{title, fields:[...]}], values, save(changed) }
   =================================================================== */
function setDirty(on, bar) {
  S.dirty = on;
  const old = document.getElementById("savebar");
  if (!on) { if (old) old.remove(); return; }
  if (old) return;
  const el = document.createElement("div");
  el.id = "savebar"; el.className = "savebar";
  el.innerHTML = `<div role="region" aria-label="Unsaved changes"><span>You have unsaved changes.</span>
    <button class="btn ghost" data-act="discard">Discard</button>
    <button class="btn primary" data-act="save">Save changes</button></div>`;
  document.body.append(el);
  el.onclick = (e) => { const a = e.target.closest("[data-act]"); if (a && bar) bar[a.dataset.act](a); };
}

function control(f, value) {
  const k = esc(f.key);
  switch (f.kind) {
    case "bool":
      return `<label class="switch"><input type="checkbox" role="switch" data-key="${k}" ${value ? "checked" : ""} aria-label="${esc(f.label)}"><i></i></label>`;
    case "int":
      return `<input type="number" data-key="${k}" value="${esc(value)}" min="${f.min}" max="${f.max}" inputmode="numeric" aria-label="${esc(f.label)}">`;
    case "enum":
      return `<select data-key="${k}" aria-label="${esc(f.label)}">${f.options.map(([v, l]) =>
        `<option value="${esc(v)}" ${v === value ? "selected" : ""}>${esc(l)}</option>`).join("")}</select>`;
    case "role": case "channel": case "category":
      return `<select data-key="${k}" aria-label="${esc(f.label)}">${options(f.kind, value)}</select>`;
    case "color":
      return `<input type="color" data-key="${k}" value="${esc(value)}" aria-label="${esc(f.label)}">`;
    case "longtext":
      return `<textarea data-key="${k}" maxlength="${f.max || 1500}" aria-label="${esc(f.label)}">${esc(value)}</textarea>`;
    default:
      return `<input type="text" data-key="${k}" value="${esc(value)}" maxlength="${f.max || 200}" spellcheck="false" aria-label="${esc(f.label)}">`;
  }
}

function readControl(f, el) {
  if (f.kind === "bool") return el.checked;
  if (f.kind === "int") return el.value === "" ? null : Number(el.value);
  if (["role", "channel", "category"].includes(f.kind)) return el.value || null;
  if (["text", "longtext", "regex"].includes(f.kind)) return el.value.trim() === "" ? null : el.value;
  return el.value;
}

function formView(main, view) {
  const fields = {};
  view.groups.forEach((g) => g.fields.forEach((f) => (fields[f.key] = f)));
  const orig = { ...view.values };
  const cur = { ...view.values };

  main.innerHTML = head(view.title, view.intro) + view.groups.map((g) => `
    <section class="group"><h3>${esc(g.title)}</h3><div class="rows">
      ${g.fields.map((f) => {
        const wide = f.kind === "longtext";
        return `<div class="row ${f.kind === "bool" ? "bool" : ""} ${wide ? "wide" : ""}" data-row="${esc(f.key)}">
          <div><div class="lbl">${esc(f.label)}</div>${f.help ? `<div class="help">${esc(f.help)}</div>` : ""}</div>
          <div class="ctl">${control(f, cur[f.key])}</div></div>`;
      }).join("")}
    </div></section>`).join("") + (view.extra ? `<div class="stack" id="extra"></div>` : "");

  const changed = () => Object.keys(cur).filter((k) => JSON.stringify(cur[k]) !== JSON.stringify(orig[k]));
  const bar = {
    discard() {
      Object.assign(cur, orig);
      main.querySelectorAll("[data-key]").forEach((el) => {
        const f = fields[el.dataset.key], v = orig[f.key];
        if (f.kind === "bool") el.checked = !!v; else el.value = v ?? "";
      });
      refresh();
    },
    save: guard(async (btn) => {
      const diff = {};
      changed().forEach((k) => (diff[k] = cur[k]));
      if (btn) btn.setAttribute("aria-busy", "true");
      try {
        const res = await view.save(diff);
        Object.assign(orig, res); Object.assign(cur, res);
        refresh(); toast("Saved");
      } finally { if (btn) btn.removeAttribute("aria-busy"); }
    }),
  };
  const refresh = () => {
    const ch = changed();
    main.querySelectorAll("[data-row]").forEach((r) => r.classList.toggle("changed", ch.includes(r.dataset.row)));
    setDirty(ch.length > 0, bar);
  };
  const onEdit = (e) => {
    const el = e.target.closest("[data-key]");
    if (!el) return;
    cur[el.dataset.key] = readControl(fields[el.dataset.key], el);
    refresh();
  };
  main.addEventListener("input", onEdit);
  main.addEventListener("change", onEdit);
  if (view.extra) guard(view.extra)(document.getElementById("extra"));
}

async function sectionPage(main, section, extra) {
  const sch = S.meta.schema[section];
  const { values } = await G(`/config/${section}`);
  formView(main, {
    title: sch.title, intro: sch.intro, groups: sch.groups, values, extra,
    save: async (diff) => (await send("PATCH", `/config/${section}`, { values: diff })).values,
  });
}

/* ===================================================================
   Reusable list / table widgets
   =================================================================== */
function pager(total, page, size, onGo) {
  const pages = Math.max(1, Math.ceil(total / size));
  const el = document.createElement("div");
  el.className = "pager";
  el.innerHTML = `<span>${total.toLocaleString()} total</span>
    <button class="btn small" data-d="-1" ${page <= 1 ? "disabled" : ""}>Previous</button>
    <span class="mono">Page ${page} of ${pages}</span>
    <button class="btn small" data-d="1" ${page >= pages ? "disabled" : ""}>Next</button>`;
  el.onclick = (e) => { const d = e.target.dataset.d; if (d) onGo(page + Number(d)); };
  return el;
}

/* A filterable, paged table. cfg: {url, toolbar, cols:[[label, fn, cls]], emptyTitle, emptyText} */
function pagedTable(main, cfg) {
  main.insertAdjacentHTML("beforeend", `
    <div class="toolbar" id="tb">${cfg.toolbar || ""}</div><div id="tbl"></div><div id="pg"></div>`);
  const tbl = main.querySelector("#tbl"), pg = main.querySelector("#pg"), tb = main.querySelector("#tb");
  let page = 1, filters = {};
  const load = guard(async () => {
    const qs = new URLSearchParams({ page, ...filters, ...(cfg.extra ? cfg.extra() : {}) });
    for (const [k, v] of [...qs]) if (!v) qs.delete(k);
    const d = await G(`${cfg.url}?${qs}`);
    if (cfg.onData) cfg.onData(d, tb);
    tbl.innerHTML = d.items.length ? dataTable(cfg.cols, d.items, d)
      : `<div class="tablewrap">${empty(cfg.emptyTitle, cfg.emptyText, cfg.emptyIcon)}</div>`;
    pg.innerHTML = "";
    if (d.total > d.page_size) pg.append(pager(d.total, page, d.page_size, (p) => { page = p; load(); }));
  });
  tb.addEventListener("change", (e) => { const n = e.target.name; if (n) { filters[n] = e.target.value.trim(); page = 1; load(); } });
  tb.addEventListener("keydown", (e) => { if (e.key === "Enter" && e.target.name) e.target.dispatchEvent(new Event("change", { bubbles: true })); });
  tbl.addEventListener("click", cfg.onClick || (() => {}));
  load();
  return { reload: load, reset: () => { filters = {}; page = 1; return load(); } };
}

/* ===================================================================
   Pages
   =================================================================== */
const PAGES = {};

PAGES.overview = async (main) => {
  const d = await G("/overview");
  const defs = [
    ["antinuke", "Anti-nuke", "Stops mass deletions and restores what was lost."],
    ["antiraid", "Anti-raid", "Catches join waves and suspicious new accounts."],
    ["antispam", "Anti-spam", "Scores spam and escalates the punishment."],
  ];
  const st = d.stats;
  const stat = (icon, value, label) => `<div class="stat"><div class="chipicon">${ico(icon)}</div><b ${typeof value === "number" ? `data-n="${value}"` : ""}>${esc(value)}</b><span>${esc(label)}</span></div>`;
  main.innerHTML = head(S.meta.guild.name, "Protection status and recent activity.") + `
    <div class="armed-band">${defs.map(([k, name, text]) => `
      <div class="armed ${d.protections[k] ? "on" : ""}" data-p="${k}">
        <div class="armed-top"><div class="chipicon">${ico(k)}</div>
          <label class="switch"><input type="checkbox" role="switch" aria-label="${name}" ${d.protections[k] ? "checked" : ""}><i></i></label></div>
        <h3>${name}</h3>
        <div class="state">${d.protections[k] ? "Armed" : "Off"}</div>
        <p>${text}</p><a class="btn small" href="#/${S.gid}/${k}">Settings</a></div>`).join("")}</div>
    <div class="stats">
      ${stat("tickets", st.open_tickets, "open tickets")}
      ${stat("cases", st.cases_week, "cases this week")}
      ${stat("warns", st.warns_total, "warnings issued")}
      ${stat("trusted", st.whitelist, "trusted users")}
      ${stat("logs", `${d.log_channels_set}/${d.log_channels_total}`, "log channels set")}
      ${st.avg_rating != null ? stat("levels", st.avg_rating, "average ticket rating") : ""}
    </div>
    <section class="group"><h3>Recent cases</h3>
    ${d.recent_cases.length ? dataTable([
      ["Case", (c) => "#" + c.number, "mono"],
      ["Action", (c) => `<span class="pill ${esc(c.action)}">${esc(c.action)}</span>`],
      ["Member", (c, x) => who(x.users, c.user_id)],
      ["Moderator", (c, x) => c.moderator_id ? who(x.users, c.moderator_id) : `<span class="unknown">Unknown / unavailable</span>`],
      ["When", (c) => when(c.created_at), "nw"],
    ], d.recent_cases, d)
      : `<div class="tablewrap">${empty("No cases yet", "Bans, kicks, mutes and warnings will show up here.", "cases")}</div>`}
    </section>`;
  countUp(main);
  main.querySelectorAll(".armed input").forEach((inp) => {
    inp.onchange = guard(async () => {
      const tile = inp.closest(".armed"), key = tile.dataset.p;
      try {
        await send("PATCH", `/config/${key}`, { values: { enabled: inp.checked } });
      } catch (e) { inp.checked = !inp.checked; throw e; }
      tile.classList.toggle("on", inp.checked);
      if (inp.checked) { tile.classList.remove("pulse"); void tile.offsetWidth; tile.classList.add("pulse"); }
      tile.querySelector(".state").textContent = inp.checked ? "Armed" : "Off";
      toast(`${key === "antinuke" ? "Anti-nuke" : key === "antiraid" ? "Anti-raid" : "Anti-spam"} ${inp.checked ? "armed" : "turned off"}`);
    });
  });
};

for (const [page, section] of [["antinuke", "antinuke"], ["antiraid", "antiraid"], ["antispam", "antispam"],
  ["welcome", "welcome"], ["general", "general"], ["ticket-settings", "tickets"]]) {
  PAGES[page] = (main) => sectionPage(main, section);
}

PAGES.levels = (main) => sectionPage(main, "levels", async (el) => {
  const roleOpts = options("role", null).replace("None", "Choose a role");
  el.innerHTML = `
    <section class="group"><h3>Role rewards</h3><div class="rows" id="rw"></div></section>
    <section class="group"><h3>Leaderboard</h3><div id="lb"></div></section>`;
  const rw = el.querySelector("#rw");
  const draw = (items) => {
    rw.innerHTML = (items.length ? items.map((r) => `<div class="listrow"><span>Level <b class="mono">${r.level}</b> grants <b>${esc(r.role_name)}</b></span>
      <button class="btn small danger" data-lvl="${r.level}">Remove</button></div>`).join("")
      : empty("No rewards yet", "Give members a role when they reach a level.", "levels")) +
      `<div class="addrow"><input type="number" id="rlvl" min="1" max="500" placeholder="Level" style="max-width:110px">
       <select id="rrole">${roleOpts}</select><button class="btn primary" id="radd">Add reward</button></div>`;
  };
  draw((await G("/levels/rewards")).items);
  rw.onclick = guard(async (e) => {
    if (e.target.dataset.lvl) draw((await send("DELETE", `/levels/rewards/${e.target.dataset.lvl}`)).items);
    if (e.target.id === "radd") {
      draw((await send("PUT", "/levels/rewards", {
        level: Number(rw.querySelector("#rlvl").value), role_id: rw.querySelector("#rrole").value || null })).items);
      toast("Reward saved");
    }
  });
  const lb = el.querySelector("#lb");
  pagedTable(lb, {
    url: "/levels/leaderboard", emptyTitle: "No XP earned yet", emptyText: "Members appear here after they chat with levels turned on.", emptyIcon: "levels",
    cols: [["Member", (r) => userObj(r.user)], ["Level", (r) => r.level, "num mono"], ["XP", (r) => r.xp.toLocaleString(), "num mono"]],
  });
});

/* ---- add/remove list helper used by several pages ---- */
function simpleList(el, cfg) {
  const draw = (items) => {
    el.innerHTML = (items.length ? items.map(cfg.row).join("") : empty(cfg.emptyTitle, cfg.emptyText, cfg.emptyIcon)) +
      `<div class="addrow">${cfg.form}<button class="btn primary" data-add>${cfg.addLabel}</button></div>`;
  };
  const refresh = (d) => draw(d.items);
  draw(cfg.initial);
  el.onclick = guard(async (e) => {
    const del = e.target.closest("[data-del]");
    if (del) { refresh(await send("DELETE", cfg.delPath(del.dataset.del))); toast("Removed"); }
    if (e.target.closest("[data-add]")) {
      refresh(await send("POST", cfg.path, cfg.body(el)));
      toast("Added");
    }
  });
  el.onkeydown = (e) => { if (e.key === "Enter" && e.target.matches(".addrow input")) el.querySelector("[data-add]").click(); };
}

PAGES.trusted = async (main) => {
  main.innerHTML = head("Trusted users", "Anti-nuke and anti-raid never act on these members or bots. Find an ID in Discord with right-click → Copy User ID.") +
    `<div class="rows" id="wl"></div>`;
  simpleList(main.querySelector("#wl"), {
    initial: (await G("/whitelist")).items, path: "/whitelist", delPath: (id) => `/whitelist/${id}`,
    emptyTitle: "Nobody is trusted yet", emptyText: "Add every admin and bot you rely on, or they may be stopped by anti-nuke.", emptyIcon: "trusted",
    row: (r) => `<div class="listrow"><span>${userObj(r.user)} <span class="muted"> added by ${esc(r.added_by ? r.added_by.name : "unknown")}</span></span>
      <button class="btn small danger" data-del="${r.user.id}">Remove</button></div>`,
    form: `<input type="text" id="uid" placeholder="User ID" inputmode="numeric" autocomplete="off">`,
    addLabel: "Add", body: (el) => ({ user_id: el.querySelector("#uid").value.trim() }),
  });
};

PAGES.blocked = async (main) => {
  main.innerHTML = head("Blocked members", "These members can't open tickets.") + `<div class="rows" id="bl"></div>`;
  simpleList(main.querySelector("#bl"), {
    initial: (await G("/tickets/blacklist")).items, path: "/tickets/blacklist", delPath: (id) => `/tickets/blacklist/${id}`,
    emptyTitle: "No one is blocked", emptyText: "Block a member by ID if they abuse the ticket system.", emptyIcon: "blocked",
    row: (r) => `<div class="listrow"><span>${userObj(r.user)} <span class="muted">${r.reason ? "· " + esc(r.reason) : ""}</span></span>
      <button class="btn small danger" data-del="${r.user.id}">Unblock</button></div>`,
    form: `<input type="text" id="uid" placeholder="User ID" inputmode="numeric" autocomplete="off"><input type="text" id="why" placeholder="Reason (optional)" maxlength="200">`,
    addLabel: "Block", body: (el) => ({ user_id: el.querySelector("#uid").value.trim(), reason: el.querySelector("#why").value }),
  });
};

PAGES.words = async (main) => {
  main.innerHTML = head("Word filter", "Messages containing these words add anti-spam points. Turn on regex for patterns.") + `<div class="rows" id="wd"></div>`;
  simpleList(main.querySelector("#wd"), {
    initial: (await G("/words")).items, path: "/words", delPath: (id) => `/words/${id}`,
    emptyTitle: "No filtered words", emptyText: "Add a word or pattern below.", emptyIcon: "words",
    row: (r) => `<div class="listrow"><span><code>${esc(r.word)}</code> ${r.is_regex ? '<span class="pill">regex</span>' : ""}</span>
      <button class="btn small danger" data-del="${r.id}">Remove</button></div>`,
    form: `<input type="text" id="w" placeholder="Word or pattern" maxlength="200" autocomplete="off">
      <label class="who"><input type="checkbox" id="rx"> Regex</label>`,
    addLabel: "Add", body: (el) => ({ word: el.querySelector("#w").value, is_regex: el.querySelector("#rx").checked }),
  });
};

PAGES.logs = async (main) => {
  const { channels } = await G("/logs");
  formView(main, {
    title: "Log channels", intro: "Pick where the bot posts each kind of event. Leave a category empty to skip it.",
    groups: [{ title: "Channels", fields: S.meta.log_categories.map((c) => ({
      key: c.key, label: (LOG_EN[c.key] || [c.key[0].toUpperCase() + c.key.slice(1)])[0],
      help: (LOG_EN[c.key] || [0, c.label])[1], kind: "channel" })) }],
    values: channels,
    save: async (diff) => (await send("PUT", "/logs", { channels: diff })).channels,
  });
};

PAGES.ignored = async (main) => {
  main.innerHTML = head("Ignored", "Anti-spam, logs and levels skip these channels, roles and members.") +
    `<div class="stack" id="ig"></div>`;
  const root = main.querySelector("#ig");
  const draw = (d) => {
    const block = (kind, title, form) => `
      <section class="group"><h3>${title}</h3><div class="rows" data-kind="${kind}">
        ${d[kind].length ? `<div class="chips">${d[kind].map((x) =>
          `<span class="chip">${kind === "channel" ? "#" : ""}${esc(x.name)}<button aria-label="Remove ${esc(x.name)}" data-del="${x.id}">×</button></span>`).join("")}</div>`
          : empty("Nothing ignored", "", "ignored")}
        <div class="addrow">${form}<button class="btn primary" data-add>Add</button></div></div></section>`;
    root.innerHTML =
      block("channel", "Channels", `<select id="ci">${options("channel", null).replace("None", "Choose a channel")}</select>`) +
      block("role", "Roles", `<select id="ri">${options("role", null).replace("None", "Choose a role")}</select>`) +
      block("user", "Members", `<input type="text" id="ui" placeholder="User ID" inputmode="numeric" autocomplete="off">`);
  };
  draw(await G("/ignored"));
  root.onclick = guard(async (e) => {
    const rows = e.target.closest("[data-kind]");
    if (!rows) return;
    const kind = rows.dataset.kind;
    if (e.target.dataset.del) draw(await send("DELETE", `/ignored/${kind}/${e.target.dataset.del}`));
    if (e.target.closest("[data-add]")) {
      const v = rows.querySelector("select, input").value.trim();
      if (!v) { toast("Choose something to add first.", true); return; }
      draw(await send("POST", "/ignored", { kind, target_id: v }));
      toast("Added");
    }
  });
};

/* ---------- Cases: moderation activity ---------- */
const ACTION_EN = {
  ban: "Ban", tempban: "Temp ban", softban: "Softban", unban: "Unban", kick: "Kick",
  timeout: "Timeout", untimeout: "Timeout removed", warn: "Warning", unwarn: "Warning removed",
  quarantine: "Quarantine", strip: "Roles removed", purge: "Purge", voice_disconnect: "Voice disconnect",
};
const STATUS_EN = { active: "Active", expired: "Expired", reverted: "Reverted", ended: "Ended" };
const SOURCE_EN = { audit: "Audit log", dashboard: "Dashboard" };

function statusBadge(r) {
  if (!r.status) return "";
  const tip = r.status === "reverted" && r.resolved_by_case ? `Lifted in case #${r.resolved_by_case}`
    : r.status === "expired" ? "Ran out on its own — nobody lifted it"
    : r.status === "ended" ? "No longer in effect (lifted outside the bot or replaced)" : "Currently in effect";
  return `<span class="status ${esc(r.status)}" title="${esc(tip)}">${esc(STATUS_EN[r.status] || r.status)}</span>`;
}
function durationCell(r) {
  if (r.permanent) return `<span class="muted">Permanent</span>`;
  const top = r.duration ? span(r.duration) : `<span class="muted">—</span>`;
  let sub = "";
  if (r.ends_at && (r.action === "timeout" || r.action === "tempban")) {
    sub = r.status === "active" ? `Ends ${when(r.ends_at)}`
      : r.status === "reverted" && r.resolved_at ? `Lifted ${when(r.resolved_at)}`
      : `Ended ${when(r.ends_at)}`;
  }
  return `<div class="cellbox">${top}${sub ? `<span class="cellsub">${esc(sub)}</span>` : ""}</div>`;
}
function reasonCell(r) {
  const extra = [];
  if (r.channel_name) extra.push(`Voice channel: ${esc(r.channel_name)}`);
  if (SOURCE_EN[r.source]) extra.push(`via ${esc(SOURCE_EN[r.source].toLowerCase())}`);
  return `<div class="cellbox"><div class="reason">${esc(r.reason || "No reason given")}</div>${extra.length ? `<span class="cellsub">${extra.join(" · ")}</span>` : ""}</div>`;
}
function actionButton(r) {
  if (S.meta && S.meta.staff_only) return "";      // the revoke route is still admin-only; staff use Moderation Actions
  // Buttons come ONLY from the server's quick_action, which is set only while the punishment is active.
  if (r.quick_action === "unban") return `<button class="btn small danger" data-revoke="${r.number}">Unban</button>`;
  if (r.quick_action === "untimeout") return `<button class="btn small danger" data-revoke="${r.number}">Remove timeout</button>`;
  if (r.action === "kick") return `<span class="cellsub nowrap" title="A kick can't be undone: the member can rejoin with a new invite.">Can't be undone</span>`;
  return "";
}

PAGES.cases = (main) => {
  main.innerHTML = head("Cases", "Who banned, kicked, timed out or disconnected whom, and why. Active punishments can be lifted from here.");
  const busy = new Set();          // case numbers with a request in flight (blocks double submits)
  let last = null, table = null;
  const opts = (map, all) => `<option value="">${all}</option>` + Object.entries(map).map(([k, v]) =>
    `<option value="${esc(k)}">${esc(v)}</option>`).join("");
  table = pagedTable(main, {
    url: "/mod/cases", emptyTitle: "No cases found", emptyText: "Nothing matches these filters. Bans, kicks, timeouts and voice disconnects show up here as they happen.", emptyIcon: "cases",
    extra: () => ({ tz: new Date().getTimezoneOffset() }),
    toolbar: `
      <label class="search">${ico("search")}<input type="search" name="q" placeholder="Search reason, name or case #" autocomplete="off" aria-label="Search cases"></label>
      <input type="text" name="member" placeholder="Member name or ID" autocomplete="off" aria-label="Filter by member">
      <select name="moderator" aria-label="Filter by moderator"><option value="">All moderators</option></select>
      <select name="action" aria-label="Filter by action type">${opts(ACTION_EN, "All actions")}</select>
      <select name="status" aria-label="Filter by status">${opts(STATUS_EN, "Any status")}</select>
      <label class="datef"><span>From</span><input type="date" name="from" aria-label="From date"></label>
      <label class="datef"><span>To</span><input type="date" name="to" aria-label="To date"></label>
      <button class="btn small ghost" type="button" data-clear>Clear filters</button>
      <span class="exportbtns" id="exp" hidden><button class="btn small" type="button" data-export="csv">Export CSV</button><button class="btn small" type="button" data-export="json">Export JSON</button></span>`,
    onData: (d, tb) => {
      last = d;
      const sel = tb.querySelector('select[name="moderator"]'), v = sel.value;
      sel.innerHTML = `<option value="">All moderators</option>` +
        (d.unknown_moderators ? `<option value="unknown">${esc(d.unknown_label)}</option>` : "") +
        d.moderators.map((id) => `<option value="${esc(id)}">${esc((d.users[id] || {}).name || id)}</option>`).join("");
      sel.value = v;
    },
    cols: [
      ["Case", (r) => `<a class="linklike mono" href="#/${S.gid}/cases/${r.number}" title="Open case #${r.number}">#${r.number}</a>`, "mono"],
      ["Action", (r) => `<div class="cellbox"><span class="pill ${esc(r.action)}">${esc(ACTION_EN[r.action] || r.action)}</span>${r.voided ? `<span class="cellsub">Voided</span>` : ""}${statusBadge(r) ? `<span class="cellsub">${statusBadge(r)}</span>` : ""}</div>`],
      ["Member", (r, d) => `<button class="linklike" data-member="${esc(r.user_id)}" title="Show only this member">${who(d.users, r.user_id)}</button>`],
      ["Moderator", (r, d) => r.moderator_id ? who(d.users, r.moderator_id)
        : `<span class="unknown" title="Discord's audit log didn't say who did this">${esc(d.unknown_label)}</span>`],
      ["Reason", reasonCell],
      ["Duration", durationCell],
      ["When", (r) => when(r.created_at), "nw"],
      ["", actionButton, "num"],
    ],
    onClick: async (e) => {
      const m = e.target.closest("[data-member]");
      if (m) {
        const inp = main.querySelector('input[name="member"]');
        inp.value = m.dataset.member; inp.dispatchEvent(new Event("change", { bubbles: true }));
        return;
      }
      const btn = e.target.closest("[data-revoke]");
      if (!btn) return;
      const num = btn.dataset.revoke;
      if (busy.has(num)) return;
      busy.add(num);
      let attempted = false;
      try {
        const row = last && last.items.find((r) => String(r.number) === num);
        if (!row) return;
        const name = (last.users[row.user_id] || {}).name || row.target_name || row.user_id;
        const unban = row.quick_action === "unban";
        const answer = await confirmDialog({
          title: unban ? `Unban ${name}?` : `Remove ${name}'s timeout?`,
          text: unban
            ? `Discord will lift the ban now. A new "unban" case is recorded under your name (${S.session.user.name}) and the member can rejoin with an invite.`
            : `The timeout ends immediately. A new "untimeout" case is recorded under your name (${S.session.user.name}).`,
          confirmLabel: unban ? "Unban" : "Remove timeout", danger: true,
          reason: { label: "Reason (optional)", placeholder: "Shown in the case and the Discord audit log", max: 500 } });
        if (!answer) return;
        btn.disabled = true; btn.setAttribute("aria-busy", "true");
        attempted = true;
        const out = await send("POST", `/cases/${num}/revoke`, { reason: answer.reason || null });
        toast(`${unban ? "Unbanned" : "Timeout removed"} · case #${out.case_number}`);
      } catch (err) {
        if (err.message !== "Signed out") toast(err.message, true);
      } finally {
        busy.delete(num);
        if (attempted) table.reload();   // refresh: the row shows its new status (or why it can't change)
      }
    },
  });
  main.querySelector("#tb").addEventListener("click", (e) => {
    if (!e.target.closest("[data-clear]")) return;
    main.querySelectorAll("#tb input, #tb select").forEach((el) => { el.value = ""; });
    table.reset();
  });
};

PAGES.warns = (main) => {
  main.innerHTML = head("Warnings", "Active warnings. Remove one to take it off a member's record.");
  const t = pagedTable(main, {
    url: "/warns", emptyTitle: "No warnings", emptyText: "Nobody has been warned yet.", emptyIcon: "warns",
    toolbar: searchField("user", "Filter by user ID", "Filter by user ID"),
    cols: [["Member", (r, d) => who(d.users, r.user_id)], ["Moderator", (r, d) => who(d.users, r.moderator_id)],
      ["Reason", (r) => `<div class="reason">${esc(r.reason || "No reason given")}</div>`], ["When", (r) => when(r.created_at), "nw"],
      ["", (r) => `<button class="btn small danger" data-w="${r.id}">Remove</button>`, "num"]],
    onClick: guard(async (e) => {
      const id = e.target.dataset.w;
      if (!id) return;
      const ok = await confirmDialog({
        title: "Remove this warning?", text: "It will be taken off the member's record. This can't be undone.",
        confirmLabel: "Remove warning", danger: true });
      if (ok) { await send("DELETE", `/warns/${id}`); toast("Warning removed"); t.reload(); }
    }),
  });
};

PAGES.tickets = (main) => {
  main.innerHTML = head("Tickets", "Every ticket opened in this server, newest first.");
  pagedTable(main, {
    url: "/tickets", emptyTitle: "No tickets found", emptyText: "Tickets show up here once members open them from a panel.", emptyIcon: "tickets",
    toolbar: `<select name="status" aria-label="Filter by status"><option value="">All statuses</option><option value="open">Open</option><option value="closed">Closed</option><option value="deleted">Deleted</option></select>
      ${searchField("user", "Filter by user ID", "Filter by user ID")}`,
    cols: [["Ticket", (r) => "#" + r.number, "mono"], ["Member", (r, d) => who(d.users, r.user_id)], ["Category", (r) => esc(r.category_name || "—")],
      ["Priority", (r) => `<span class="pill ${esc(r.priority)}">${esc(PRIORITY_EN[r.priority] || r.priority)}</span>`], ["Status", (r) => `<span class="pill ${esc(r.status)}">${esc(r.status)}</span>`],
      ["Claimed by", (r, d) => who(d.users, r.claimed_by)], ["Opened", (r) => when(r.opened_at), "nw"],
      ["Rating", (r) => (r.rating ? "★".repeat(r.rating) : "—"), "num"]],
  });
};

PAGES.panels = async (main) => {
  const { items } = await G("/tickets/panels");
  main.innerHTML = head("Panels", "Ticket panels are created and posted from Discord with /panel crear, /panel categoria and /panel publicar.") +
    (items.length ? `<div class="stack">${items.map((p) => `
      <section class="group"><h3>${esc(p.name)} <span class="pill ${p.published ? "open" : ""}">${p.published ? "Published" : "Draft"}</span></h3>
        <div class="rows"><div class="listrow"><span><b>${esc(p.title)}</b><br><span class="muted">${p.style === "select" ? "Dropdown" : "Buttons"}${p.channel ? " in #" + esc(p.channel) : ""}</span></span></div>
        ${p.categories.length ? p.categories.map((c) => `<div class="listrow"><span>${esc(c.emoji || "")} <b>${esc(c.label)}</b>
          <span class="muted">${esc(c.description || "")}</span></span></div>`).join("") : `<div class="listrow muted">No categories yet.</div>`}
        </div></section>`).join("")}</div>`
      : `<div class="tablewrap">${empty("No panels yet", "Create one in Discord with /panel crear.", "panels")}</div>`);
};

PAGES.backups = async (main) => {
  const { items } = await G("/backups");
  main.innerHTML = head("Backups", "Saved copies of the server structure. Create and restore them in Discord with /backup.") +
    (items.length ? dataTable([
      ["Name", (b) => esc(b.name || "Untitled")], ["Created", (b) => when(b.created_at), "nw"], ["By", (b) => userObj(b.by)],
      ["Roles", (b) => b.roles, "num mono"], ["Categories", (b) => b.categories, "num mono"], ["Channels", (b) => b.channels, "num mono"],
    ], items, {})
      : `<div class="tablewrap">${empty("No backups yet", "Run /backup crear in Discord to save the current structure.", "backups")}</div>`);
};


/* ===================================================================
   Zyn Music
   =================================================================== */

/* Live updates: a WebSocket only says "something changed"; the page then re-reads its normal REST view (debounced).
   Reconnects with back-off and re-reads after every (re)connect, so a missed event can never leave stale data. */
function liveStop() { if (S.live) { S.live.stop(); S.live = null; } }
function musicLive(query, onChange, onStatus) {
  liveStop();
  let ws = null, timer = null, pending = null, delay = 1000, stopped = false;
  const fire = () => { clearTimeout(pending); pending = setTimeout(() => { if (!stopped) onChange(); }, 200); };
  const connect = () => {
    if (stopped) return;
    onStatus("connecting");
    ws = new WebSocket(`${location.protocol === "https:" ? "wss:" : "ws:"}//${location.host}/api/music/ws?${query}`);
    ws.onopen = () => { delay = 1000; onStatus("live"); fire(); };
    ws.onmessage = (e) => { let m; try { m = JSON.parse(e.data); } catch (_) { return; } if (m && m.type === "event") fire(); };
    ws.onclose = () => { if (stopped) return; onStatus("down"); timer = setTimeout(connect, delay); delay = Math.min(delay * 2, 15000); };
    ws.onerror = () => { try { ws.close(); } catch (_) { /* already closed */ } };
  };
  S.live = { stop() { stopped = true; clearTimeout(timer); clearTimeout(pending); try { if (ws) ws.close(); } catch (_) { /* ignore */ } } };
  connect();
}
const livePill = (st) => `<span class="pill ${st === "live" ? "open" : ""}" data-live="${esc(st)}" title="Live updates">${st === "live" ? "Live" : st === "down" ? "Reconnecting\u2026" : "Connecting\u2026"}</span>`;

const HEALTH_LABEL = { healthy: "Healthy", degraded: "Degraded", down: "Down", unknown: "Unknown" };
function healthLine(h) {
  if (!h) return "";
  const nodes = (h.nodes || []).map((n) => n.ok
    ? `${esc(n.name)}: ${n.latency_ms ?? "?"} ms, ${n.players ?? 0} players${n.cpu_pct != null ? `, CPU ${n.cpu_pct}%` : ""}`
    : `${esc(n.name)}: unreachable${n.error ? ` (${esc(n.error)})` : ""}`).join(" | ");
  const r = h.resources || {};
  const host = [r.mem_pct != null ? `memory ${r.mem_pct}%` : r.process_mb != null ? `memory ${r.process_mb} MB` : null, r.load_pct != null ? `CPU load ${r.load_pct}%` : null].filter(Boolean).join(", ");
  return `<p class="muted" data-health="${esc(h.state)}">Audio server: <b>${esc(HEALTH_LABEL[h.state] || h.state)}</b>${nodes ? ` - ${nodes}` : ""}${host ? ` - Host: ${esc(host)}` : ""}</p>`;
}

const MUSIC_MODES = [["automatic", "D - Automatic (join on request, leave when idle or alone)"],
  ["always", "A - Always connected (24/7)"], ["always_autoplay", "B - Always connected + autoplay"],
  ["timeout", "C - Leave after the idle timeout"]];
const AVAIL = { available: ["open", "Available"], occupied: ["warn", "Occupied"], offline: ["", "Offline"], disabled: ["", "Disabled"] };
const availPill = (a) => { const [c, l] = AVAIL[a] || ["", a]; return `<span class="pill ${c}">${esc(l)}</span>`; };
const trackText = (t) => (t ? esc(t.title) : "<span class=\"muted\">Nothing playing</span>");

function musicNotice(text) { return `<div class="rows"><div class="listrow"><span class="muted">${esc(text)}</span></div></div>`; }

PAGES.music = async (main) => {
  const d = await G("/music");
  const botOpts = [["0", "Automatic (any free bot)"], ...d.bots.map((b) =>
    [b.id, `${b.name} - ${(AVAIL[b.availability] || ["", b.availability])[1]}${b.in_server ? "" : " (not in this server)"}`])];
  formView(main, {
    title: "Music settings", intro: "How the music bots behave in this server. Other servers are not affected.",
    groups: [
      { title: "Idle behaviour", fields: [
        { key: "idle_mode", kind: "enum", label: "Mode", options: MUSIC_MODES,
          help: "A and B keep the bot in the channel 24/7 (B also plays related songs when the queue ends). C and D leave after the timeout." },
        { key: "idle_timeout", kind: "int", label: "Idle timeout (seconds)", min: 10, max: 86400, help: "Used by modes C and D. 300 = 5 minutes." },
      ] },
      { title: "Playback", fields: [
        { key: "default_volume", kind: "int", label: "Default volume (0-100)", min: 0, max: 100 },
        { key: "dj_role_id", kind: "role", label: "DJ role", help: "Only this role (and admins) can control music. None = everyone." },
        { key: "preferred_bot_id", kind: "enum", label: "Preferred music bot", options: botOpts,
          help: "Used first when it is free; otherwise any free bot is assigned automatically." },
      ] },
    ],
    values: d.values,
    save: async (diff) => (await send("PATCH", "/music", { values: diff })).values,
    extra: async (el) => {
      const draw = (x) => {
        el.innerHTML = (x.unavailable ? musicNotice(x.unavailable) : "") + (x.enabled ? "" : musicNotice("Music is not switched on for this bot yet (the owner has to configure the audio server). Settings can still be saved.")) +
          `<section class="group"><h3>Playing in this server</h3>${x.sessions.length ? dataTable([
            ["Voice channel", (r) => "#" + esc(r.channel_name)], ["Track", (r) => trackText(r.current)],
            ["Queue", (r) => r.queue_length, "num mono"], ["Volume", (r) => r.volume, "num mono"],
            ["Bot", (r) => esc((x.bots.find((b) => b.id === String(r.bot_id)) || {}).name || "?")],
          ], x.sessions, {}) : `<div class="tablewrap">${empty("Nothing is playing", "Use /music play in a voice channel.", "music")}</div>`}</section>
          <section class="group"><h3>Music bots</h3>${x.bots.length ? dataTable([
            ["Bot", (b) => esc(b.name)], ["Status", (b) => availPill(b.availability)],
            ["In this server", (b) => (b.in_server ? "Yes" : "<span class=\"muted\">No</span>")],
          ], x.bots, {}) : `<div class="tablewrap">${empty("No music bots yet", "The bot owner adds them on the Music bots page.", "musicbots")}</div>`}
          <p class="muted" style="margin-top:12px">${livePill(liveState)} <button class="btn small" data-refresh>Refresh</button></p></section>`;
      };
      let last = d, liveState = "connecting";
      const reload = guard(async () => { last = await G("/music"); draw(last); });
      draw(d);
      el.onclick = guard(async (e) => { if (e.target.closest("[data-refresh]")) await reload(); });
      musicLive(`guild=${S.gid}`, reload, (st) => { liveState = st; draw(last); });
    },
  });
};

function tokenDialog(botName) {
  return new Promise((resolve) => {
    const prev = document.activeElement, el = document.createElement("div");
    el.className = "modal";
    el.innerHTML = `<div class="dialog" role="dialog" aria-modal="true" aria-labelledby="dlg-t"><div class="chipicon">${ico("musicbots")}</div>
      <h3 id="dlg-t">Replace token</h3><p>New token for <b>${esc(botName)}</b>. It must belong to the same bot. It is encrypted and never shown again.</p>
      <label class="field"><span>Bot token</span><input type="password" id="tk" autocomplete="off" spellcheck="false"></label>
      <div class="dialog-actions"><button class="btn ghost" data-r="0">Cancel</button><button class="btn primary" data-r="1">Replace</button></div></div>`;
    const done = (v) => { document.removeEventListener("keydown", onKey, true); const t = el.querySelector("#tk").value.trim(); el.remove(); if (prev && prev.focus) prev.focus(); resolve(v && t ? t : null); };
    const onKey = (e) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); done(false); } if (e.key === "Enter") done(true); };
    el.addEventListener("click", (e) => { if (e.target === el) return done(false); const b = e.target.closest("[data-r]"); if (b) done(b.dataset.r === "1"); });
    document.addEventListener("keydown", onKey, true);
    document.body.append(el); el.querySelector("#tk").focus();
  });
}

function historyDialog(bot, events) {
  const el = document.createElement("div");
  el.className = "modal";
  el.innerHTML = `<div class="dialog" role="dialog" aria-modal="true" aria-labelledby="dlg-t" style="max-width:640px"><h3 id="dlg-t">History - ${esc(bot.name)}</h3>
    <div class="rows" style="max-height:50vh;overflow:auto">${events.length ? events.map((e) => `<div class="listrow"><span><b>${esc(e.kind)}</b> <span class="muted">${esc(e.detail || "")}</span></span>
      <span class="muted nw">${when(e.created_at)}</span></div>`).join("") : `<div class="listrow muted">No history yet.</div>`}</div>
    <div class="dialog-actions"><button class="btn primary" data-r="1">Close</button></div></div>`;
  const close = () => { document.removeEventListener("keydown", onKey, true); el.remove(); };
  const onKey = (e) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(); } };
  el.addEventListener("click", (e) => { if (e.target === el || e.target.closest("[data-r]")) close(); });
  document.addEventListener("keydown", onKey, true);
  document.body.append(el); el.querySelector("[data-r]").focus();
}

PAGES.musicbots = async (main) => {
  let data = await api("/music/bots"), liveState = "connecting";
  const drawTop = () => {
    const c = data.capacity, h = data.health;
    const warn = [!data.secret_ok && "MUSIC_SECRET_KEY is not set: bots cannot be added until it is.",
      !data.music_enabled && "The audio server is not configured (LAVALINK_URI / wavelink), so bots stay offline.",
      c.over_capacity && `${c.enabled} bots are enabled but this host runs at most ${c.max_active} at once; the rest wait offline until a slot frees up.`,
      c.level === "full" && `All ${c.max_active} session slots are in use: new music requests are refused until one ends.`,
      c.level === "warning" && `Session capacity is at ${c.sessions_pct}% (${c.active_sessions}/${c.max_active}).`,
      h && h.state === "down" && "The audio server is unreachable: new music requests are refused and running sessions were released.",
      h && h.state === "degraded" && "Part of the audio capacity is unreachable; bots on the failing node are not used.",
      h && h.level === "critical" && "Host memory is critical: new music sessions are paused until it recovers.",
      h && h.level === "warning" && `Host memory is high (${h.resources.mem_pct}%).`].filter(Boolean);
    main.querySelector("#mb-top").innerHTML = (warn.length ? `<div class="rows">${warn.map((w) => `<div class="listrow"><span>${esc(w)}</span></div>`).join("")}</div>` : "") +
      `<p class="muted">${c.configured} configured - ${c.enabled} enabled - ${data.running} running - ${c.active_sessions}/${c.max_active} sessions
        ${livePill(liveState)} <button class="btn small" data-act="refresh">Refresh</button></p>` + healthLine(h);
  };
  const drawList = () => {
    main.querySelector("#mb-list").innerHTML = data.bots.length ? dataTable([
      ["Bot", (b) => `<b>${esc(b.name)}</b><br><span class="muted mono">${esc(b.token_masked)}</span>`],
      ["Status", (b) => `${availPill(b.availability)}${b.status === "error" ? ` <span class="pill ban">Error</span>` : ""}${b.last_error ? `<br><span class="muted">${esc(b.last_error)}</span>` : ""}`],
      ["Playing", (b) => (b.playback ? `${trackText(b.playback.current)}<br><span class="muted">${esc(b.playback.guild_name)} - #${esc(b.playback.channel_name)}</span>`
        : "<span class=\"muted\">-</span>")],
      ["Actions", (b) => `<span class="acts"><button class="btn small" data-act="toggle" data-id="${b.id}">${b.enabled ? "Disable" : "Enable"}</button>
        <button class="btn small" data-act="token" data-id="${b.id}">Token</button>
        <button class="btn small" data-act="history" data-id="${b.id}">History</button>
        <button class="btn small danger" data-act="remove" data-id="${b.id}">Remove</button></span>`],
    ], data.bots, {}) : `<div class="tablewrap">${empty("No music bots yet", "Create a Discord application per bot, invite it to your servers, then add its token above.", "musicbots")}</div>`;
  };
  const draw = () => { drawTop(); drawList(); };
  // static skeleton: the add form is drawn once, so live updates never wipe what you are typing
  main.innerHTML = head("Music bots", "The shared pool of music bots. Each bot needs its own Discord application and token. Only you (the bot owner) see this page.") +
    `<div id="mb-top"></div>
    <section class="group"><h3>Add a music bot</h3><div class="rows"><div class="addrow">
      <input type="text" id="mb-name" placeholder="Name (e.g. Zyn Music 1)" maxlength="32" autocomplete="off">
      <input type="password" id="mb-token" placeholder="Bot token" autocomplete="off" spellcheck="false">
      <button class="btn primary" data-act="add">Add</button></div></div>
      <p class="muted" style="margin-top:8px">The token is encrypted on the server and never shown again (only its last 4 characters).</p></section>
    <div id="mb-list"></div>`;
  draw();
  const reload = guard(async () => { data = await api("/music/bots"); draw(); });
  musicLive("scope=pool", reload, (st) => { liveState = st; drawTop(); });
  main.onclick = guard(async (e) => {
    const b = e.target.closest("[data-act]");
    if (!b) return;
    const bot = data.bots.find((x) => x.id === b.dataset.id);
    const act = b.dataset.act;
    if (act === "refresh") { await reload(); return; }
    if (act === "add") {
      const nameEl = main.querySelector("#mb-name"), tokEl = main.querySelector("#mb-token");
      data = await api("/music/bots", { method: "POST", body: { name: nameEl.value.trim(), token: tokEl.value.trim() } });
      nameEl.value = ""; tokEl.value = ""; draw(); toast("Music bot added"); return;
    }
    if (act === "toggle") {
      data = await api(`/music/bots/${bot.id}`, { method: "PATCH", body: { enabled: !bot.enabled } }); draw(); toast(bot.enabled ? "Disabled" : "Enabled"); return;
    }
    if (act === "token") {
      const t = await tokenDialog(bot.name); if (!t) return;
      data = await api(`/music/bots/${bot.id}`, { method: "PATCH", body: { token: t } }); draw(); toast("Token replaced"); return;
    }
    if (act === "history") { historyDialog(bot, (await api(`/music/bots/${bot.id}/events`)).events); return; }
    if (act === "remove") {
      const busy = !!bot.playback;
      if (!(await confirmDialog({ title: `Remove ${bot.name}?`, danger: true, confirmLabel: busy ? "Stop and remove" : "Remove",
        text: busy ? "It is playing right now; removing it will stop that session." : "Its token and history are deleted. Servers that preferred it fall back to automatic assignment." }))) return;
      data = await api(`/music/bots/${bot.id}${busy ? "?force=1" : ""}`, { method: "DELETE" }); draw(); toast("Removed");
    }
  });
};

/* ---------- boot ---------- */
window.addEventListener("hashchange", guard(route));
document.addEventListener("click", (e) => {
  if (e.target.closest("nav a")) closeDrawer();
  const trigger = e.target.closest("[data-dd]");
  const dd = trigger && trigger.closest(".dd");
  closeMenus(dd);
  if (dd) {
    const m = dd.querySelector(".menu");
    m.hidden = !m.hidden;
    trigger.setAttribute("aria-expanded", String(!m.hidden));
  } else if (e.target.closest(".menu")) {
    closeMenus();            // picked something inside an open menu
  }
});
/* ---------- interaction layer: stars, cards, panels, page light ----------
   ONE pointer listener (mouse/pen only, rAF-throttled). It only writes CSS variables / one class; every
   animation itself runs in CSS. Nothing happens on touch screens or when reduced motion is requested. */
const FX = (() => {
  const POP = ".srv, .armed, .stat, .feat > div, .rows, .tablewrap";
  const PANEL = ".rows, .tablewrap";                 // big panels: no tilt
  const SLOP = 10;                                   // px: a lifted card keeps its hover state while the cursor rests on its old edge
  const fine = matchMedia("(hover: hover) and (pointer: fine)");
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  let hot = null, starEl = null, last = null, raf = 0;
  const active = () => fine.matches && !reduceMotion();

  const unheat = () => {
    if (!hot) return;
    hot.classList.remove("is-hot");
    ["--mx", "--my", "--rx", "--ry"].forEach((n) => hot.style.removeProperty(n));
    hot = null;
  };
  const unstar = () => {
    if (!starEl) return;
    ["--tx", "--ty", "--gx", "--gy"].forEach((n) => starEl.style.removeProperty(n));
    starEl = null;
  };
  const release = () => { unheat(); unstar(); };

  function frame() {
    raf = 0;
    const e = last;
    if (!e) return;
    if (!active()) { release(); return; }
    const t = e.t;
    // soft page light (a 560px layer moved with `translate`, no repaint)
    document.body.style.setProperty("--cx", e.x + "px");
    document.body.style.setProperty("--cy", e.y + "px");

    // metallic stars: tilt toward the cursor + reflection position
    const s = t && t.closest && t.closest(".star-hit") ? t.closest(".star") : null;
    if (s !== starEl) { unstar(); starEl = s; }
    if (s) {
      const r = s.getBoundingClientRect();
      const nx = clamp(((e.x - r.left) / r.width) * 2 - 1, -1, 1), ny = clamp(((e.y - r.top) / r.height) * 2 - 1, -1, 1);
      s.style.setProperty("--tx", (-ny * 14).toFixed(1) + "deg");
      s.style.setProperty("--ty", (nx * 14).toFixed(1) + "deg");
      s.style.setProperty("--gx", ((nx + 1) * 50).toFixed(1) + "%");
      s.style.setProperty("--gy", ((ny + 1) * 50).toFixed(1) + "%");
    }

    // cards & panels
    let c = t && t.closest ? t.closest(POP) : null;
    if (!c && hot && hot.isConnected) {
      const r = hot.getBoundingClientRect();
      if (e.x >= r.left - SLOP && e.x <= r.right + SLOP && e.y >= r.top - SLOP && e.y <= r.bottom + SLOP) c = hot;
    }
    if (c !== hot) { unheat(); if (c) { hot = c; c.classList.add("is-hot"); } }
    if (hot) {
      const r = hot.getBoundingClientRect();
      hot.style.setProperty("--mx", (e.x - r.left).toFixed(0) + "px");
      hot.style.setProperty("--my", (e.y - r.top).toFixed(0) + "px");
      if (!hot.matches(PANEL)) {                     // very light tilt (about 1.8 degrees at the edges)
        hot.style.setProperty("--rx", ((0.5 - (e.y - r.top) / r.height) * 3.6).toFixed(2) + "deg");
        hot.style.setProperty("--ry", (((e.x - r.left) / r.width - 0.5) * 3.6).toFixed(2) + "deg");
      }
    }
  }
  const schedule = () => { if (!raf) raf = requestAnimationFrame(frame); };

  document.addEventListener("pointermove", (e) => {
    if (e.pointerType === "touch") return;
    last = { x: e.clientX, y: e.clientY, t: e.target };
    schedule();
  }, { passive: true });
  // content scrolling under a resting cursor: re-test what is under it
  window.addEventListener("scroll", () => {
    if (!last || !(hot || starEl)) return;
    last.t = document.elementFromPoint(last.x, last.y);
    schedule();
  }, { passive: true });
  document.addEventListener("pointerout", (e) => { if (!e.relatedTarget) { last = null; release(); } });
  window.addEventListener("blur", () => { last = null; release(); });
  return { release };
})();
document.addEventListener("pointerdown", (e) => {      // button ripple
  const b = e.target.closest && e.target.closest(".btn");
  if (!b || b.disabled || reduceMotion()) return;
  const r = b.getBoundingClientRect(), s = document.createElement("span");
  s.className = "ripple"; s.style.left = (e.clientX - r.left) + "px"; s.style.top = (e.clientY - r.top) + "px";
  b.append(s); setTimeout(() => s.remove(), 700);
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !document.querySelector(".modal")) { closeMenus(); closeDrawer(); }
});
window.addEventListener("beforeunload", (e) => { if (S.dirty) { e.preventDefault(); e.returnValue = ""; } });
(async () => {
  try { S.session = await api("/session"); } catch (_) { return; }
  /* mod.js / ss.js register their pages after this file runs: never route before they have loaded. */
  if (document.readyState === "loading") await new Promise((r) => document.addEventListener("DOMContentLoaded", r, { once: true }));
  guard(route)();
})();
