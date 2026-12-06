/* ===================================================================
   Announcement Manager (Feature 3, Stage B). Loaded after activity.js; uses app.js helpers
   (PAGES, head, G, send, ico, ICONS, esc, when, empty, toast, guard, confirmDialog, S).
   Staff only. Needs capability announcements.view (read) / announcements.manage (write) / announcements.everyone (@everyone, @here).
   Every rule is enforced by the server (/mod/announcements...); this page only mirrors them so the person gets early, clear feedback.
   Every value is escaped. The preview is built on the client from the form, it is an approximation of the Discord embed.
   =================================================================== */
Object.assign(ICONS, {
  anmegaphone: '<path d="M3 11v2a1 1 0 001 1h3l7 4V6L7 10H4a1 1 0 00-1 1z"/><path d="M17 9a4 4 0 010 6M19.5 6.5a8 8 0 010 11"/>',
});

const AN_STATUS = { draft: "Draft", scheduled: "Scheduled", sending: "Sending", sent: "Sent", failed: "Failed" };
const AN_STATUS_ORDER = ["draft", "scheduled", "sending", "sent", "failed"];
const AN_DEFAULT_COLOR = "#5865f2";

const anHex = (n) => "#" + Number(n >= 0 && n <= 0xffffff ? n : 0).toString(16).padStart(6, "0");
const anPill = (s) => `<span class="pill an-${esc(s)}">${esc(AN_STATUS[s] || s)}</span>`;
const AN_TSTATUS = { pending: "Waiting", sending: "Sending", sent: "Sent", failed: "Failed" };
const anTPill = (s) => `<span class="pill an-t-${esc(s)}">${esc(AN_TSTATUS[s] || s)}</span>`;
/* Per-channel delivery. Rows from an older server have no `targets`: fall back to the single channel_id. */
function anTargets(r) {
  if (Array.isArray(r.targets) && r.targets.length) return r.targets;
  return r.channel_id ? [{ channel_id: r.channel_id, channel_name: r.channel_name || null, status: r.status === "sent" ? "sent" : r.status === "failed" ? "failed" : r.status === "sending" ? "sending" : "pending", error: r.status === "failed" ? r.last_error : null }] : [];
}
const anChanLabel = (t) => t.channel_name ? "#" + t.channel_name : "a channel that no longer exists";
/* "#news", "#news +2 more" */
function anChanSummary(r) {
  const t = anTargets(r);
  if (!t.length) return "no channel yet";
  return esc(anChanLabel(t[0])) + (t.length > 1 ? ` +${t.length - 1} more` : "");
}
const anHttps = (u) => typeof u === "string" && /^https:\/\/[^\s<>"']+$/.test(u.trim()) && u.trim().length <= 500;

/* A datetime-local value ("2026-12-01T18:30", the person's own clock) <-> Unix seconds. */
function anToInput(ts) {
  const d = new Date(ts * 1000), p = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`;
}
function anFromInput(v) {
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(v || "")) return null;
  const t = new Date(v).getTime();
  return Number.isFinite(t) ? Math.floor(t / 1000) : null;
}

/* A small, SAFE subset of Discord formatting: everything is escaped first, tags are added afterwards. */
function anMd(s) {
  let t = esc(s);
  t = t.replace(/`([^`\n]+)`/g, "<code>$1</code>");
  t = t.replace(/\*\*([^*\n]+)\*\*/g, "<b>$1</b>");
  t = t.replace(/(^|[^*])\*([^*\n]+)\*/g, "$1<i>$2</i>");
  return t.replace(/\n/g, "<br>");
}

/* Where it went (or will go): one line per channel with its own status and error. */
function anDeliveryHtml(tg, r) {
  if (tg.length === 1) {
    const t = tg[0]; return esc(anChanLabel(t)) + (r.status === "sent" || r.status === "failed" ? " " + anTPill(t.status) : "");
  }
  return `<ul class="an-deliv">${tg.map((t) => `<li><span class="an-dch">${esc(anChanLabel(t))}</span> ${anTPill(t.status)}${t.status === "failed" && t.error ? `<div class="an-err-line">${esc(t.error)}</div>` : ""}</li>`).join("")}</ul>`;
}

/* The embed as Discord shows it, approximately. f = {title, body, color:'#rrggbb', mention, roleName, channelName, image_url}. */
function anPreviewHtml(f) {
  const empty_ = !f.title.trim() && !f.body.trim();
  const mention = f.mention === "everyone" ? "@everyone" : f.mention === "here" ? "@here" : f.mention === "role" ? (f.roleName ? "@" + f.roleName : "@(choose a role)") : "";
  const color = /^#[0-9a-f]{6}$/i.test(f.color) ? f.color : AN_DEFAULT_COLOR;
  return `<div class="an-disc" aria-label="Preview of the announcement">
    <div class="an-disc-head"><span class="an-disc-bot">Z</span><b>Zyn Bot</b><span class="an-disc-tag">BOT</span><span class="muted an-disc-ch">${f.channelName ? "#" + esc(f.channelName) : "no channel yet"}</span></div>
    ${mention ? `<div class="an-disc-mention"><span>${esc(mention)}</span></div>` : ""}
    ${empty_ ? `<p class="muted an-disc-empty">Nothing to preview yet. Write a title or some text.</p>` : `
    <div class="an-embed" style="border-left-color:${esc(color)}">
      ${f.title.trim() ? `<div class="an-embed-title">${esc(f.title.trim())}</div>` : ""}
      ${f.body.trim() ? `<div class="an-embed-body">${anMd(f.body.trim())}</div>` : ""}
      ${anHttps(f.image_url) ? `<img class="an-embed-img" src="${esc(f.image_url.trim())}" alt="" referrerpolicy="no-referrer" loading="lazy">` : ""}
    </div>`}
  </div>`;
}

PAGES["announcements"] = async (main) => {
  const TITLE = "Announcements";
  const INTRO = "Write an announcement, preview it, then send it now or schedule it for later.";
  main.innerHTML = head(TITLE, INTRO) + `<div class="skeleton" aria-busy="true"><i></i><i></i><i></i><i></i></div>`;
  let caps = [];
  try { caps = (await G("/mod/me")).caps || []; } catch (e) { if (e.message !== "Signed out") main.innerHTML = head(TITLE, "") + `<div class="tablewrap">${empty("Couldn't load this page", e.message, "anmegaphone")}</div>`; return; }
  if (!caps.includes("announcements.view")) {
    main.innerHTML = head(TITLE, "") + `<div class="tablewrap">${empty("No access", "Your staff level can't open announcements. Ask an administrator.", "anmegaphone")}</div>`;
    return;
  }

  const st = { status: "", page: 1, data: null, view: "list", cur: null, dirty: false, busy: false, seq: 0 };
  const $ = (s) => main.querySelector(s);
  const can = () => (st.data && st.data.can) || { manage: false, everyone: false };
  const opts = () => (st.data && st.data.options) || { channels: [], roles: [] };
  const lim = () => (st.data && st.data.limits) || { title: 256, body: 4000, scheduled: 50, channels: 10 };
  const tz = (() => { try { return Intl.DateTimeFormat().resolvedOptions().timeZone || "your local time"; } catch (_) { return "your local time"; } })();

  /* ------------------------------------------------ list */
  const loadList = async () => {
    const my = ++st.seq;
    const p = new URLSearchParams({ page: String(st.page) });
    if (st.status) p.set("status", st.status);
    const d = await G(`/mod/announcements?${p}`);
    if (my !== st.seq) return false;
    st.data = d; return true;
  };

  const chipsHtml = () => {
    const c = st.data.counts || {};
    const total = AN_STATUS_ORDER.reduce((n, k) => n + (c[k] || 0), 0);
    const chip = (key, label, n) => `<button type="button" class="af-chip${st.status === key ? " on" : ""}" data-status="${key}" aria-pressed="${st.status === key}">${esc(label)} <span class="an-n">${esc(n)}</span></button>`;
    return chip("", "All", total) + AN_STATUS_ORDER.map((k) => chip(k, AN_STATUS[k], c[k] || 0)).join("");
  };

  const rowHtml = (r) => {
    const bits = [];
    bits.push(anChanSummary(r));
    { const t = anTargets(r); if (t.length > 1 && (r.status === "failed" || r.status === "sent")) { const n = t.filter((x) => x.status === "sent").length; bits.push(`${n} of ${t.length} channels sent`); } }
    if (r.mention === "everyone") bits.push("@everyone"); else if (r.mention === "here") bits.push("@here");
    else if (r.mention === "role") bits.push("@" + esc(r.role_name || "role"));
    if (r.status === "scheduled" && r.scheduled_at) bits.push("sends " + esc(when(r.scheduled_at)));
    else if (r.status === "sent" && r.sent_at) bits.push("sent " + esc(when(r.sent_at)));
    else bits.push("edited " + esc(when(r.updated_at)));
    const by = st.data.users && st.data.users[r.created_by];
    if (by) bits.push("by " + esc(by.name));
    return `<div class="listrow an-row" data-aid="${esc(r.id)}">
      <div class="an-main"><div><button type="button" class="an-open" data-open="${esc(r.id)}">${esc(r.title || "(no title)")}</button> ${anPill(r.status)}</div>
        <div class="muted an-detail">${bits.join(" · ")}</div>
        ${r.status === "failed" && r.last_error ? `<div class="an-err-line">${esc(r.last_error)}</div>` : ""}</div>
      <button type="button" class="btn small ghost" data-open="${esc(r.id)}">${can().manage && r.editable ? "Edit" : "View"}</button></div>`;
  };

  const drawList = () => {
    const d = st.data, pages = Math.max(1, Math.ceil(d.total / (d.page_size || 25)));
    main.innerHTML = head(TITLE, INTRO) + `
      <div class="toolbar af-bar"><div class="af-chips" role="group" aria-label="Status">${chipsHtml()}</div>
        ${can().manage ? `<button class="btn primary" id="an-new">New announcement</button>` : ""}</div>
      ${can().manage ? "" : `<p class="muted an-note">You can read announcements but not change them. Your staff level doesn't include managing announcements.</p>`}
      ${d.items.length ? `<section class="group"><div class="rows">${d.items.map(rowHtml).join("")}</div></section>`
        : `<div class="tablewrap">${empty(st.status ? "Nothing here" : "No announcements yet", st.status ? "No announcement has this status." : (can().manage ? "Create the first one with New announcement." : "Nothing has been written yet."), "anmegaphone")}</div>`}
      ${pages > 1 ? `<div class="an-pager"><button class="btn small" id="an-prev" ${st.page <= 1 ? "disabled" : ""}>Previous</button><span class="muted">Page ${esc(st.page)} of ${esc(pages)}</span><button class="btn small" id="an-next" ${st.page >= pages ? "disabled" : ""}>Next</button></div>` : ""}`;
    st.view = "list";
  };

  const showList = async () => {
    st.cur = null; st.dirty = false;
    main.innerHTML = head(TITLE, INTRO) + `<div class="skeleton" aria-busy="true"><i></i><i></i><i></i></div>`;
    try { if (await loadList()) drawList(); }
    catch (e) { if (e.message !== "Signed out") main.innerHTML = head(TITLE, "") + `<div class="tablewrap">${empty("Couldn't load announcements", e.message, "anmegaphone")}</div>`; }
  };

  /* ------------------------------------------------ editor / viewer */
  const blank = () => ({ id: null, title: "", body: "", color: AN_DEFAULT_COLOR, channel_id: "", channel_ids: [], targets: [], mention: "none", role_id: "", image_url: "", status: "new", editable: true });

  const formState = () => {
    const v = (id) => { const el = $(id); return el ? el.value : ""; };
    const chId = v("#an-channel"), roId = v("#an-role");
    const ch = opts().channels.find((c) => c.id === chId), ro = opts().roles.find((r) => r.id === roId);
    const mention = v("#an-mention") || "none";
    /* first channel = the select; the others = ticked boxes (the first one is never repeated) */
    const extra = [...main.querySelectorAll(".an-xch input:checked")].map((x) => x.value).filter((x) => x !== chId);
    const ids = chId ? [chId, ...extra] : extra;
    const names = ids.map((id) => { const c = opts().channels.find((x) => x.id === id); return c ? c.name : null; });
    return { title: v("#an-title"), body: v("#an-body"), color: v("#an-colorhex").trim() || AN_DEFAULT_COLOR, channel_id: chId, channel_ids: ids, mention,
      role_id: mention === "role" ? roId : "", image_url: v("#an-image").trim(), channelName: ch ? ch.name : (st.cur && st.cur.channel_name) || "", extraCount: extra.length, channelNames: names,
      roleName: ro ? ro.name : (st.cur && st.cur.role_name) || "" };
  };
  const payload = () => { const f = formState(); return { title: f.title, body: f.body, color: f.color, channel_id: f.channel_id || null, channel_ids: f.channel_ids, mention: f.mention, role_id: f.role_id || null, image_url: f.image_url || null }; };

  /* Early, friendly warnings. The server re-checks everything. */
  const warnings = (f) => {
    const w = [];
    if (!f.channel_id) w.push("Choose the channel to post in.");
    const sentIds = new Set(((st.cur && st.cur.targets) || []).filter((t) => t.status === "sent").map((t) => t.channel_id));
    for (const id of (f.channel_ids || [f.channel_id]).filter(Boolean)) {
      if (sentIds.has(id)) continue;                       /* already posted there: it will be skipped */
      const ch = opts().channels.find((c) => c.id === id);
      if (!ch) continue;
      if (!ch.can_send) w.push(`The bot can't post in #${ch.name} (it needs View Channel, Send Messages and Embed Links).`);
      if ((f.mention === "everyone" || f.mention === "here") && !ch.can_mention_everyone) w.push(`The bot doesn't have Mention Everyone in #${ch.name}.`);
      if (f.mention === "role") {
        const ro = opts().roles.find((r) => r.id === f.role_id);
        if (ro && !ro.mentionable && !ch.can_mention_everyone) w.push(`${ro.name} isn't mentionable and the bot can't mention every role in #${ch.name}.`);
      }
    }
    if (f.mention === "role" && !f.role_id) w.push("Choose which role to mention.");
    if ((f.channel_ids || []).length > lim().channels) w.push(`Pick at most ${lim().channels} channels.`);
    if (f.image_url && !anHttps(f.image_url)) w.push("The image must be a link starting with https://.");
    if (!/^#[0-9a-f]{6}$/i.test(f.color)) w.push("Colour must look like #5865f2.");
    if (!f.title.trim() && !f.body.trim()) w.push("Write a title or some text.");
    return w;
  };

  const refreshLive = () => {
    const f = formState();
    $("#an-preview").innerHTML = anPreviewHtml(f.extraCount ? { ...f, channelName: (f.channelName || "") + ` +${f.extraCount} more` } : f);
    $("#an-tc").textContent = `${f.title.length}/${lim().title}`;
    $("#an-bc").textContent = `${f.body.length}/${lim().body}`;
    const w = warnings(f);
    $("#an-warn").innerHTML = w.map((x) => `<li>${esc(x)}</li>`).join("");
    $("#an-warn").hidden = !w.length;
    const sw = $("#an-color"); if (sw && /^#[0-9a-f]{6}$/i.test(f.color)) sw.value = f.color.toLowerCase();
    $("#an-rolewrap").hidden = f.mention !== "role";
    main.querySelectorAll(".an-xch").forEach((lab) => {          /* the first channel is not repeated in "also post in"; stop at the limit */
      const box = lab.querySelector("input"), isFirst = box.value === f.channel_id;
      lab.hidden = isFirst; if (isFirst) box.checked = false;
      if (!box.hasAttribute("data-lock") && !box.hasAttribute("data-nosend")) box.disabled = !box.checked && f.channel_ids.length >= lim().channels;
    });
    const cnt = $("#an-xcount"); if (cnt) cnt.textContent = f.extraCount ? `${f.extraCount} more` : "";
  };

  const setErr = (msg) => { const el = $("#an-err"); if (!el) return; el.textContent = msg || ""; el.hidden = !msg; };
  const busy = (b) => { st.busy = b; main.querySelectorAll("[data-act]").forEach((x) => { x.disabled = b || x.hasAttribute("data-lock"); }); };

  const metaRows = (r) => {
    const by = st.data && st.data.users && st.data.users[r.created_by];
    const tg = anTargets(r);
    const rows = [["Status", anPill(r.status)], [tg.length > 1 ? "Channels" : "Channel", tg.length ? anDeliveryHtml(tg, r) : "—"],
      ["Mention", r.mention === "none" ? "None" : r.mention === "role" ? "@" + esc(r.role_name || "role") : "@" + esc(r.mention)]];
    if (r.scheduled_at && r.status === "scheduled") rows.push(["Scheduled for", esc(when(r.scheduled_at))]);
    if (r.sent_at) rows.push(["Sent", esc(when(r.sent_at))]);
    rows.push(["Last edited", esc(when(r.updated_at))]);
    if (by) rows.push(["Created by", esc(by.name)]);
    return `<dl class="an-meta">${rows.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${v}</dd>`).join("")}</dl>`;
  };

  const drawEditor = (row) => {
    st.cur = row.id ? row : null; st.dirty = false; st.view = "edit";
    const isNew = !row.id, c = can();
    const broadLocked = !c.everyone && (row.mention === "everyone" || row.mention === "here");
    const editable = c.manage && row.editable && !broadLocked;
    const title = isNew ? "New announcement" : (row.title || "(no title)");
    const back = `<button class="btn small ghost" id="an-back">← All announcements</button>`;

    if (!editable) {
      /* read-only: preview + facts, plus the few actions that don't need editing */
      const f = { title: row.title, body: row.body, color: anHex(row.color), mention: row.mention, roleName: row.role_name || "", channelName: row.channel_name || "", image_url: row.image_url || "" };
      const why = !c.manage ? "Your staff level can't change announcements."
        : broadLocked ? "Only an administrator can edit or send an announcement that uses @everyone or @here."
        : row.status === "sent" ? "This announcement was already posted. Sent announcements can't be edited, and the Discord message is not touched from here."
        : row.status === "sending" ? "It is being sent right now. Refresh in a moment." : "This announcement can't be edited.";
      main.innerHTML = head(title, "") + `<div class="an-top">${back}</div>
        <div class="an-grid"><div class="an-panel"><p class="muted an-note" style="margin-top:0">${esc(why)}</p>${metaRows(row)}
          ${row.status === "failed" && row.last_error ? `<p class="an-err-line">${esc(row.last_error)}</p>` : ""}
          <p id="an-err" role="alert" class="af-error" hidden></p>
          <div class="an-actions">
            ${c.manage && row.status === "scheduled" ? `<button class="btn" data-act id="an-unsched">Unschedule</button>` : ""}
            ${c.manage && ["draft", "failed", "sent"].includes(row.status) ? `<button class="btn danger" data-act id="an-del">Delete</button>` : ""}
          </div></div>
          <div class="an-panel"><h3 class="an-h">Preview</h3><div id="an-preview">${anPreviewHtml(f)}</div></div></div>`;
      return;
    }

    const o = opts();
    const tgs = anTargets(row), sentIds = new Set(tgs.filter((t) => t.status === "sent").map((t) => t.channel_id));
    const firstId = row.channel_id || (tgs[0] && tgs[0].channel_id) || "";
    const chOpts = [`<option value="">Choose a channel…</option>`].concat(o.channels.map((ch) =>
      `<option value="${esc(ch.id)}" ${ch.id === firstId ? "selected" : ""} ${ch.can_send || ch.id === firstId ? "" : "disabled"}>#${esc(ch.name)}${ch.can_send ? "" : " (bot can't post here)"}</option>`));
    const picked = new Set(tgs.map((t) => t.channel_id));
    const xBox = (id, label, checked, lock, off) => `<label class="an-xch${lock ? " locked" : ""}"><input type="checkbox" value="${esc(id)}" ${checked ? "checked" : ""} ${lock ? "disabled data-lock" : off ? "disabled data-nosend" : ""}> <span>${label}</span></label>`;
    const extras = o.channels.map((ch) => xBox(ch.id, "#" + esc(ch.name) + (sentIds.has(ch.id) ? " <em>(already posted)</em>" : ch.can_send ? "" : " <em>(bot can't post here)</em>"),
      picked.has(ch.id) && ch.id !== firstId, sentIds.has(ch.id), !ch.can_send && !picked.has(ch.id)))
      .concat(tgs.filter((t) => !o.channels.some((c) => c.id === t.channel_id) && t.channel_id !== firstId).map((t) => xBox(t.channel_id, "(channel no longer exists)", true, sentIds.has(t.channel_id), false)));
    const delivery = tgs.length > 1 || sentIds.size ? `<div class="an-field"><span>Delivery so far</span>${anDeliveryHtml(tgs, row)}<p class="muted an-note" style="margin:6px 0 0">Retrying only posts in the channels that are not Sent yet. A channel that already has the post can't be removed.</p></div>` : "";
    if (firstId && !o.channels.some((x) => x.id === firstId)) chOpts.push(`<option value="${esc(firstId)}" selected>(channel no longer exists)</option>`);
    const roleOpts = [`<option value="">Choose a role…</option>`].concat(o.roles.map((r) => `<option value="${esc(r.id)}" ${r.id === row.role_id ? "selected" : ""}>@${esc(r.name)}${r.mentionable ? "" : " (not mentionable)"}</option>`));
    const mentions = [["none", "No mention"], ...(c.everyone ? [["everyone", "@everyone"], ["here", "@here"]] : []), ["role", "A role…"]];
    const startWhen = row.scheduled_at && row.status === "scheduled" ? anToInput(row.scheduled_at) : "";

    main.innerHTML = head(title, "") + `<div class="an-top">${back}${isNew ? "" : anPill(row.status)}</div>
      <div class="an-grid">
        <form class="an-panel" id="an-form" autocomplete="off" novalidate>
          ${row.status === "failed" && row.last_error ? `<p class="an-err-line">Last attempt failed: ${esc(row.last_error)}</p>` : ""}
          <label class="an-field"><span>Title <em class="muted an-count" id="an-tc"></em></span><input type="text" id="an-title" maxlength="${lim().title}" value="${esc(row.title)}" placeholder="Server update"></label>
          <label class="an-field"><span>Text <em class="muted an-count" id="an-bc"></em></span><textarea id="an-body" rows="7" maxlength="${lim().body}" placeholder="What do you want to tell everyone?">${esc(row.body)}</textarea></label>
          <div class="an-two">
            <label class="an-field"><span>Channel</span><select id="an-channel" ${sentIds.has(firstId) ? "disabled" : ""}>${chOpts.join("")}</select></label>
            <div class="an-field"><span>Colour</span><div class="an-colors"><input type="color" id="an-color" value="${esc(anHex(row.color || 0x5865f2))}" aria-label="Pick a colour"><input type="text" id="an-colorhex" maxlength="7" value="${esc(row.id ? anHex(row.color) : AN_DEFAULT_COLOR)}" aria-label="Colour as hex"></div></div>
          </div>
          ${delivery}
          <details class="an-field an-more" ${picked.size > 1 ? "open" : ""}><summary>Also post in other channels <em class="muted" id="an-xcount"></em></summary>
            <div class="an-xlist" id="an-more">${extras.join("") || `<span class="muted">No other channels.</span>`}</div>
            <p class="muted an-note" style="margin:6px 0 0">Up to ${esc(lim().channels)} channels in total. Each channel gets its own post and its own delivery status.</p></details>
          <div class="an-two">
            <label class="an-field"><span>Mention</span><select id="an-mention">${mentions.map(([v, l]) => `<option value="${v}" ${v === row.mention ? "selected" : ""}>${esc(l)}</option>`).join("")}</select></label>
            <label class="an-field" id="an-rolewrap" ${row.mention === "role" ? "" : "hidden"}><span>Role</span><select id="an-role">${roleOpts.join("")}</select></label>
          </div>
          ${c.everyone ? "" : `<p class="muted an-note">@everyone and @here are limited to administrators.</p>`}
          <label class="an-field"><span>Image link <em class="muted">(optional, https only)</em></span><input type="text" id="an-image" maxlength="500" value="${esc(row.image_url || "")}" placeholder="https://…"></label>
          <ul class="an-warn" id="an-warn" role="status" hidden></ul>
          <p id="an-err" role="alert" class="af-error" hidden></p>
          <div class="an-sched">
            <label class="an-field" style="margin:0"><span>Send later <em class="muted">(${esc(tz)})</em></span><input type="datetime-local" id="an-when" value="${esc(startWhen)}"></label>
            <button type="button" class="btn" data-act id="an-schedule">${row.status === "scheduled" ? "Change time" : "Schedule"}</button>
          </div>
          <div class="an-actions">
            <button type="button" class="btn" data-act id="an-save">Save draft</button>
            <button type="button" class="btn primary" data-act id="an-send">Send now</button>
            ${row.status === "scheduled" ? `<button type="button" class="btn" data-act id="an-unsched">Unschedule</button>` : ""}
            ${isNew ? "" : `<button type="button" class="btn danger" data-act id="an-del" ${row.status === "scheduled" ? "disabled data-lock title=\"Unschedule it first\"" : ""}>Delete</button>`}
          </div>
          <p class="muted an-note">At most ${esc(lim().scheduled)} announcements can wait on a schedule. If the bot is offline at the scheduled time and comes back more than an hour late, it won't post it and marks it Failed.</p>
        </form>
        <div class="an-panel an-sticky"><h3 class="an-h">Preview <span class="muted">(approximate)</span></h3><div id="an-preview"></div></div>
      </div>`;
    refreshLive();
  };

  const openRow = async (id) => {
    main.innerHTML = head(TITLE, INTRO) + `<div class="skeleton" aria-busy="true"><i></i><i></i></div>`;
    try {
      const row = await G(`/mod/announcements/${encodeURIComponent(id)}`);
      drawEditor(row);
    } catch (e) { if (e.message !== "Signed out") { toast(e.message, true); showList(); } }
  };

  /* ------------------------------------------------ actions */
  const errMsg = (e) => (e && e.message) || "Something went wrong.";
  const saveRow = async () => {           // create or update, returns the saved row
    const body = payload();
    const row = st.cur ? await send("PUT", `/mod/announcements/${st.cur.id}`, body) : await send("POST", "/mod/announcements", body);
    st.cur = row; st.dirty = false; return row;
  };
  const stay = (row) => { /* redraw the editor from a fresh server row, keeping the page */ drawEditor(row); };

  const doSave = async () => {
    setErr(null); busy(true);
    try { const row = await saveRow(); toast("Draft saved"); stay(row); }
    catch (e) { if (e.message !== "Signed out") setErr(errMsg(e)); }
    finally { busy(false); }
  };
  const doSchedule = async () => {
    setErr(null);
    const ts = anFromInput($("#an-when").value);
    if (!ts) return setErr("Pick the date and time to send it.");
    if (ts < Math.floor(Date.now() / 1000) + 60) return setErr("Pick a time at least a minute in the future.");
    const f = formState(), w = warnings(f);
    if (w.length) return setErr(w[0]);
    busy(true);
    let saved = null;
    try {
      saved = await saveRow();
      const row = await send("POST", `/mod/announcements/${saved.id}/schedule`, { scheduled_at: ts });
      toast("Scheduled for " + when(ts)); stay(row);
    } catch (e) {
      if (e.message === "Signed out") return;
      setErr(errMsg(e) + (saved ? " (Your changes were saved as a draft.)" : ""));
      if (saved) st.cur = saved;
    } finally { busy(false); }
  };
  const doSend = async () => {
    setErr(null);
    const f = formState(), w = warnings(f);
    if (w.length) return setErr(w[0]);
    const m = f.mention === "everyone" ? "@everyone" : f.mention === "here" ? "@here" : f.mention === "role" ? "@" + (f.roleName || "role") : "";
    const ok = await confirmDialog({ title: "Send this announcement now?", text: `It will be posted in ${f.channel_ids.length > 1 ? f.channel_ids.length + " channels (" + f.channelNames.map((n) => n ? "#" + n : "a channel").join(", ") + ")" : "#" + (f.channelName || "the chosen channel")} right away${m ? ` and will notify ${m}${f.channel_ids.length > 1 ? " in each" : ""}` : ""}. A sent announcement can't be edited or unsent from here.`, confirmLabel: "Send now", danger: !!m });
    if (!ok) return;
    busy(true);
    let saved = null;
    try {
      saved = await saveRow();
      const row = await send("POST", `/mod/announcements/${saved.id}/send`, { confirm: true });
      toast(row.targets && row.targets.length > 1 ? `Sent to ${row.targets.length} channels` : "Announcement sent"); stay(row);
    } catch (e) {
      if (e.message === "Signed out") return;
      /* The row may now be Failed (Discord refused): show the server's reason and reload the row so its status is honest. */
      setErr(errMsg(e));
      if (saved) { try { const fresh = await G(`/mod/announcements/${saved.id}`); const err = errMsg(e); drawEditor(fresh); setErr(err); } catch (_) { /* keep what we have */ } }
    } finally { busy(false); }
  };
  const doUnschedule = async () => {
    setErr(null); busy(true);
    try { const row = await send("POST", `/mod/announcements/${st.cur.id}/unschedule`, {}); toast("Back to draft"); stay(row); }
    catch (e) { if (e.message !== "Signed out") setErr(errMsg(e)); }
    finally { busy(false); }
  };
  const doDelete = async () => {
    setErr(null);
    const sent = st.cur.status === "sent";
    const ok = await confirmDialog({ title: "Delete this announcement?", text: sent ? "This removes it from this list only. The message already posted in Discord stays where it is." : "This can't be undone.", confirmLabel: "Delete", danger: true });
    if (!ok) return;
    busy(true);
    try { await send("POST", `/mod/announcements/${st.cur.id}/delete`, { confirm: true }); toast("Announcement deleted"); await showList(); }
    catch (e) { if (e.message !== "Signed out") setErr(errMsg(e)); }
    finally { busy(false); }
  };
  const doBack = async () => {
    if (st.dirty) {
      const ok = await confirmDialog({ title: "Discard your changes?", text: "You have changes that are not saved.", confirmLabel: "Discard", danger: true });
      if (!ok) return;
    }
    await showList();
  };

  /* ------------------------------------------------ events (delegated, one listener set per page render) */
  main.addEventListener("click", guard(async (e) => {
    const t = e.target;
    const chip = t.closest("[data-status]");
    if (chip && st.view === "list") { st.status = chip.dataset.status; st.page = 1; return showList(); }
    const open = t.closest("[data-open]");
    if (open) return openRow(open.dataset.open);
    if (t.closest("#an-new")) return drawEditor(blank());
    if (t.closest("#an-prev")) { st.page = Math.max(1, st.page - 1); return showList(); }
    if (t.closest("#an-next")) { st.page += 1; return showList(); }
    if (t.closest("#an-back")) return doBack();
    if (st.busy) return;
    if (t.closest("#an-save")) return doSave();
    if (t.closest("#an-schedule")) return doSchedule();
    if (t.closest("#an-send")) return doSend();
    if (t.closest("#an-unsched")) return doUnschedule();
    if (t.closest("#an-del")) return doDelete();
  }));
  main.addEventListener("input", (e) => {
    if (!e.target.closest("#an-form")) return;
    st.dirty = true;
    if (e.target.id === "an-color") $("#an-colorhex").value = e.target.value;
    refreshLive();
  });
  main.addEventListener("change", (e) => { if (e.target.closest("#an-form")) { st.dirty = true; refreshLive(); } });
  main.addEventListener("submit", (e) => e.preventDefault());
  main.addEventListener("error", (e) => { if (e.target && e.target.classList && e.target.classList.contains("an-embed-img")) e.target.style.display = "none"; }, true);

  await showList();
};
