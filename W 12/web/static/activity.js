/* ===================================================================
   Server Activity Feed (Feature 2, Stage B). Loaded after ss.js; uses app.js helpers
   (PAGES, head, G, ico, ICONS, esc, when, empty, toast, guard, S).
   Staff only (capability activity.view). Data: GET /mod/activity and /mod/activity/summary. Read-only: no write controls.
   Every value is escaped. Nothing here is mock data. Message text (Stage 4B) comes from the server only when the viewer may search recorded
   messages (`can_message_text`) and the server's message log has it; otherwise a note says why. An actor is shown only when the audit log named one.
   =================================================================== */
Object.assign(ICONS, {
  affeed: '<path d="M3 12h4l3-8 4 16 3-8h4"/>',
  afmembers: '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20a6.5 6.5 0 0113 0"/><path d="M16 4.5a3.5 3.5 0 010 7M18 14a6.5 6.5 0 013.5 6"/>',
  afvoice: '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0014 0M12 18v3"/>',
  afmessages: '<path d="M4 5h16v11H9l-5 4z"/>',
  afmoderation: '<path d="M12 3l7 3v5c0 5-3 8-7 10-4-2-7-5-7-10V6z"/>',
  aftickets: '<path d="M3 8a2 2 0 012-2h14a2 2 0 012 2v2a2 2 0 000 4v2a2 2 0 01-2 2H5a2 2 0 01-2-2v-2a2 2 0 000-4z"/>',
  afserver: '<rect x="3" y="4" width="18" height="6" rx="2"/><rect x="3" y="14" width="18" height="6" rx="2"/><path d="M7 7h.01M7 17h.01"/>',
});

const AF_CATS = ["members", "voice", "messages", "moderation", "tickets", "server"];
const AF_POLL_MS = 5000, AF_SUMMARY_MS = 60000;

/* "3 min ago" for recent rows, a full date after a day. The exact time is always in the tooltip. */
function afAgo(ts, now = Math.floor(Date.now() / 1000)) {
  const s = Math.max(0, now - ts);
  if (s < 10) return "just now";
  if (s < 60) return `${s}s ago`;
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return when(ts);
}

/* One line of detail for a row. Uses only what the API sent; a name that is unknown falls back to the ID. */
function afDetail(it, d) {
  const chan = (id) => { const n = d.channels && d.channels[String(id)]; return n ? `#${n}` : (id ? `channel ${id}` : ""); };
  const data = it.data && typeof it.data === "object" ? it.data : {};
  const parts = [];
  switch (it.category) {
    case "voice":
      if (it.kind === "voice_move" && data.from) parts.push(`${chan(data.from)} → ${chan(it.ref)}`);
      else if (it.ref) parts.push(chan(it.ref));
      break;
    case "messages":
      if (it.ref) parts.push(`in ${chan(it.ref)}`);
      if (d.can === undefined) parts.push("text is never stored");   // older server without the Stage 4 fields
      break;
    case "moderation":
      if (it.ref) parts.push(`Case #${it.ref}`);
      if (it.note) parts.push(it.note);
      break;
    case "tickets":
      if (it.ref) parts.push(`Ticket #${it.ref}`);
      if (it.name) parts.push(it.name);
      if (it.note) parts.push(it.note);
      break;
    case "server":
      if (it.name) parts.push(it.name);
      if (Array.isArray(data.changes) && data.changes.length) parts.push(data.changes.join(", "));
      if (data.channel) parts.push(`for #${data.channel}`);
      break;
    default:
      if (data.role) parts.push(data.role);
      if (it.kind === "nickname") parts.push(`${data.old || "(none)"} → ${data.new || "(none)"}`);
  }
  return parts.filter((x) => x !== null && x !== undefined && x !== "").map(String).join(" · ");
}

/* Stage 4B: the recorded text of an edited / deleted message. Everything is escaped; the server decides who may see it. */
function afMessage(it, can) {
  if (it.category !== "messages") return "";
  const m = it.message;
  if (!m) return can === false ? `<div class="muted af-msg-note">Message text is only shown to staff who can search recorded messages.</div>` : "";
  if (m.state === "log_off") return `<div class="muted af-msg-note">The message log is off, so no text was kept for this message.</div>`;
  if (m.state !== "logged") return `<div class="muted af-msg-note">Text not available: this message was not recorded, or it has already expired from the message log.</div>`;
  const blk = (label, text, old) => `<div class="af-msg-b${old ? " old" : ""}"><small>${esc(label)}</small>${text ? esc(text) : '<i class="muted">(no text)</i>'}</div>`;
  const hasOrig = typeof m.original === "string";
  const edit = it.kind === "message_edit";
  const out = [];
  if (hasOrig) out.push(blk("First version", m.original, true));
  out.push(blk(edit ? (hasOrig ? "Latest version" : "Text") : (hasOrig ? "Last version before deletion" : "Deleted text"), m.content, false));
  const notes = [];
  if (Array.isArray(m.attachments) && m.attachments.length) notes.push("Attachments: " + m.attachments.map(String).join(", "));
  if (m.truncated) notes.push("shortened for display");
  if (m.preserved) notes.push("saved as evidence");
  return `<div class="af-msg">${out.join("")}${notes.length ? `<div class="muted af-msg-note">${esc(notes.join(" · "))}</div>` : ""}</div>`;
}
/* Rows whose actor the audit log may name; a missing actor is shown as unknown (never guessed). */
const AF_ACTOR_KINDS = new Set(["channel_create", "channel_delete", "channel_update", "role_create", "role_delete", "role_update", "role_add", "role_remove", "nickname"]);

PAGES["activity"] = async (main) => {
  main.innerHTML = head("Server Activity", "What is happening in this server, newest first. Joins, roles, voice, moderation, tickets and server changes.") + `<div class="skeleton" aria-busy="true"><i></i><i></i><i></i><i></i></div>`;
  let caps = [];
  try { caps = (await G("/mod/me")).caps || []; } catch (e) { if (e.message !== "Signed out") main.innerHTML = head("Server Activity", "") + `<div class="tablewrap">${empty("Couldn't load this page", e.message, "affeed")}</div>`; return; }
  if (!caps.includes("activity.view")) {
    main.innerHTML = head("Server Activity", "") + `<div class="tablewrap">${empty("No access", "Your staff level can't open the activity feed. Ask an administrator.", "affeed")}</div>`;
    return;
  }

  const st = { cats: new Set(AF_CATS), user: "", live: true, items: [], users: {}, channels: {}, more: false, seq: 0, busy: false, labels: {}, can: undefined };
  main.innerHTML = head("Server Activity", "What is happening in this server, newest first. Joins, roles, voice, moderation, tickets and server changes.") + `
    <div id="af-sum" class="af-sum"></div>
    <div class="toolbar af-bar" id="af-bar">
      <div class="af-chips" id="af-cats" role="group" aria-label="Categories"></div>
      <input id="af-user" type="text" inputmode="numeric" maxlength="20" placeholder="Member ID" aria-label="Filter by member ID" autocomplete="off">
      <label class="af-live"><input type="checkbox" id="af-livebox" checked> <span>Live</span> <i class="af-dot" id="af-dot" aria-hidden="true"></i></label>
      <button class="btn small ghost" id="af-refresh">Refresh</button>
    </div>
    <p id="af-err" role="alert" class="af-error" hidden></p>
    <div id="af-list" aria-live="off"></div>
    <div class="af-more" id="af-more" hidden><button class="btn" id="af-older">Load older</button></div>`;
  const $ = (s) => main.querySelector(s);

  /* ---- summary cards + 24 h bars ---- */
  let sumTimer = 0;
  const drawSummary = (s) => {
    const labels = s.category_labels || {};
    const max = Math.max(1, ...s.hours);
    $("#af-sum").innerHTML = `
      <div class="stats">${AF_CATS.map((c) => `<div class="stat card"><span class="muted">${esc(labels[c] || c)}</span>
        <b style="display:block;font-size:26px;margin-top:6px">${esc((s.day[c] || 0).toLocaleString())}</b>
        <span class="muted" style="font-size:12px">last 24 h · ${esc((s.week[c] || 0).toLocaleString())} in 7 days</span></div>`).join("")}</div>
      <section class="group"><h3>Last 24 hours</h3><div class="rows"><div class="listrow" style="display:block">
        <div class="af-bars" role="img" aria-label="Events per hour, last 24 hours. ${esc(s.total_day)} in total.">${s.hours.map((n, i) => `<i title="${esc(n)} event${n === 1 ? "" : "s"}, ${23 - i === 0 ? "this hour" : (23 - i) + " h ago"}" style="height:${Math.max(n ? 6 : 2, Math.round((n / max) * 100))}%"></i>`).join("")}</div>
        <div class="af-axis muted"><span>24 h ago</span><span>now</span></div>
        <div class="muted" style="font-size:12px;margin-top:8px">History starts when this feature was first switched on and is kept for ${esc(s.retention_days)} days. This page stores no message text itself: edits and deletions show text only when the server's message log is on and you may search recorded messages.</div>
      </div></div></section>`;
  };
  const loadSummary = async () => {
    try { drawSummary(await G("/mod/activity/summary")); }
    catch (e) { if (e.message !== "Signed out" && !$("#af-sum").innerHTML) $("#af-sum").innerHTML = `<p class="muted" style="margin:0 4px 12px">Couldn't load the summary: ${esc(e.message)}</p>`; }
  };

  /* ---- filter chips ---- */
  const drawChips = () => {
    const labels = st.labels;
    $("#af-cats").innerHTML = AF_CATS.map((c) => `<button type="button" class="af-chip${st.cats.has(c) ? " on" : ""}" data-cat="${c}" aria-pressed="${st.cats.has(c)}">${ico("af" + c)}${esc(labels[c] || c[0].toUpperCase() + c.slice(1))}</button>`).join("");
  };
  st.labels = { members: "Members", voice: "Voice", messages: "Messages", moderation: "Moderation", tickets: "Tickets", server: "Server changes" };
  drawChips();

  /* ---- list ---- */
  const rowHtml = (it) => {
    const nm = (id) => { if (!id) return ""; const n = st.users[id]; return n ? esc(n) : esc(id); };
    const person = it.user_id ? `<a class="linklike" href="#/${S.gid}/mod-members/${esc(it.user_id)}">${nm(it.user_id)}</a>` : "";
    const by = it.actor_id && it.actor_id !== it.user_id ? ` <span class="muted">by</span> <a class="linklike" href="#/${S.gid}/mod-members/${esc(it.actor_id)}">${nm(it.actor_id)}</a>`
      : it.actor_id ? ` <span class="muted">(by themselves)</span>`
      : AF_ACTOR_KINDS.has(it.kind) ? ` <span class="muted af-unk" title="The audit log had no matching entry, or the bot can't read it.">· who: unknown</span>` : "";
    const detail = afDetail(it, st);
    const cs = it.category === "moderation" && it.ref ? ` <a class="linklike" href="#/${S.gid}/cases/${esc(it.ref)}">Case #${esc(it.ref)}</a>` : "";
    return `<div class="listrow af-row" data-key="${esc(it.key)}"><span class="af-ic af-${esc(it.category)}">${ico("af" + (AF_CATS.includes(it.category) ? it.category : "server"))}</span>
      <div class="af-body"><div><b>${esc(it.label)}</b> ${person}${by}${cs}</div>${detail ? `<div class="muted af-detail">${esc(detail)}</div>` : ""}${afMessage(it, st.can)}</div>
      <time class="muted af-time" datetime="${new Date(it.ts * 1000).toISOString()}" title="${esc(when(it.ts))}" data-ts="${esc(it.ts)}">${esc(afAgo(it.ts))}</time></div>`;
  };
  const drawList = () => {
    $("#af-list").innerHTML = st.items.length
      ? `<section class="group"><div class="rows">${st.items.map(rowHtml).join("")}</div></section>`
      : `<div class="tablewrap">${empty("No activity yet", st.user || st.cats.size < AF_CATS.length ? "Nothing matches these filters." : "Nothing has been recorded here yet. New events appear as they happen.", "affeed")}</div>`;
    $("#af-more").hidden = !st.more || !st.items.length;
  };
  const merge = (d) => {
    Object.assign(st.users, d.users || {}); Object.assign(st.channels, d.channels || {});
    if (typeof d.can_message_text === "boolean") st.can = d.can_message_text;
  };
  const query = (extra) => {
    const p = new URLSearchParams({ limit: "50" });
    if (st.cats.size && st.cats.size < AF_CATS.length) p.set("categories", AF_CATS.filter((c) => st.cats.has(c)).join(","));
    if (st.user) p.set("user", st.user);
    for (const k in extra) p.set(k, extra[k]);
    return `/mod/activity?${p}`;
  };
  const showError = (e) => { const el = $("#af-err"); if (!e) { el.hidden = true; return; } el.textContent = e.message; el.hidden = false; };

  /* Full (re)load: first page for the current filters. A newer request always wins (seq). */
  const reload = async () => {
    const my = ++st.seq;
    if (!st.cats.size) { st.items = []; st.more = false; showError(null); drawList(); return; }
    $("#af-list").innerHTML = `<div class="skeleton" aria-busy="true"><i></i><i></i><i></i></div>`;
    try {
      const d = await G(query({}));
      if (my !== st.seq) return;
      st.items = d.items; st.more = d.has_more; st.users = {}; st.channels = {}; merge(d); showError(null);
    } catch (e) {
      if (my !== st.seq || e.message === "Signed out") return;
      st.items = []; st.more = false; $("#af-list").innerHTML = ""; showError(e); $("#af-more").hidden = true; return;
    }
    drawList();
  };

  const older = async () => {
    if (st.busy || !st.items.length) return;
    st.busy = true; const b = $("#af-older"); b.disabled = true; const my = st.seq;
    try {
      const d = await G(query({ before: st.items[st.items.length - 1].cursor }));
      if (my !== st.seq) return;
      const have = new Set(st.items.map((i) => i.key));
      st.items.push(...d.items.filter((i) => !have.has(i.key))); st.more = d.has_more; merge(d); showError(null); drawList();
    } catch (e) { if (e.message !== "Signed out") toast(e.message, true); }
    finally { st.busy = false; const b2 = $("#af-older"); if (b2) b2.disabled = false; }
  };

  /* Live polling: only while this page is on screen and the tab is visible; only rows newer than the newest one we hold. */
  const dot = () => { const el = $("#af-dot"); if (el) el.className = "af-dot" + (st.live && !document.hidden ? " on" : ""); };
  const poll = async () => {
    if (!main.isConnected || S.page !== "activity") return stop();
    if (!st.live || document.hidden || st.busy || !st.cats.size) return;
    const my = st.seq;
    try {
      const d = await G(query(st.items.length ? { after: st.items[0].cursor } : {}));
      if (my !== st.seq || !st.live) return;
      const have = new Set(st.items.map((i) => i.key)), fresh = d.items.filter((i) => !have.has(i.key));
      if (!fresh.length) return;
      merge(d); st.items = [...fresh, ...st.items]; showError(null); drawList();
    } catch (e) { if (e.message !== "Signed out") { /* a failed poll is silent; the next one retries */ } }
  };
  let pollTimer = setInterval(guard(poll), AF_POLL_MS);
  sumTimer = setInterval(() => { if (!main.isConnected || S.page !== "activity") return stop(); if (!document.hidden) loadSummary(); }, AF_SUMMARY_MS);
  const tick = setInterval(() => { /* keep "3 min ago" honest without a request */
    if (!main.isConnected) return stop();
    main.querySelectorAll("time[data-ts]").forEach((t) => { t.textContent = afAgo(Number(t.dataset.ts)); });
  }, 30000);
  function stop() { clearInterval(pollTimer); clearInterval(sumTimer); clearInterval(tick); document.removeEventListener("visibilitychange", dot); }
  document.addEventListener("visibilitychange", dot);

  /* ---- events ---- */
  main.addEventListener("click", guard(async (e) => {
    const chip = e.target.closest("[data-cat]");
    if (chip) {
      const c = chip.dataset.cat;
      if (st.cats.has(c)) st.cats.delete(c); else st.cats.add(c);
      drawChips(); return reload();
    }
    if (e.target.closest("#af-older")) return older();
    if (e.target.closest("#af-refresh")) { loadSummary(); return reload(); }
  }));
  $("#af-livebox").addEventListener("change", (e) => { st.live = e.target.checked; dot(); if (st.live) poll(); });
  let ut = 0;
  $("#af-user").addEventListener("input", (e) => {
    clearTimeout(ut);
    const v = e.target.value.trim();
    ut = setTimeout(() => {
      if (v && !/^\d{1,19}$/.test(v)) { showError(new Error("A member ID is only digits.")); return; }
      showError(null); if (v !== st.user) { st.user = v; reload(); }
    }, 350);
  });

  dot();
  loadSummary();
  await reload();
};
