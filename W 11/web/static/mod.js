/* ===================================================================
   Moderation V2 pages (loaded after app.js; uses its helpers: PAGES, head, G, ico, esc, who,
   dataTable, empty, when, countUp, S). Pages that are not built yet say so, with the phase
   that adds them. Nothing here invents data: values come from /mod/* endpoints.
   =================================================================== */
Object.assign(ICONS, {
  modhome: '<path d="M3 11l9-7 9 7"/><path d="M5 10v10h14V10"/><path d="M10 20v-6h4v6"/>',
  users: '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20a6.5 6.5 0 0113 0"/><path d="M16 4.6a3.5 3.5 0 010 6.8M18.5 14.2A6.5 6.5 0 0121.5 20"/>',
  bolt: '<path d="M13 3L5 13.5h6L10 21l8-10.5h-6z"/>',
  message: '<path d="M4 5h16v11H9l-5 4z"/>',
  flag: '<path d="M5 21V4M5 4h11l-1.5 4L16 12H5"/>',
  note: '<path d="M5 3h10l4 4v14H5z"/><path d="M15 3v4h4M8 12h8M8 16h5"/>',
  eye: '<path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
  lock: '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V8a4 4 0 018 0v3"/>',
});

const MOD_ACTION_EN = { warn: "Warning", warn_remove: "Warning removed", timeout: "Timeout", untimeout: "Timeout removed", kick: "Kick", ban: "Ban",
  unban: "Unban", tempban: "Temporary ban", softban: "Softban", permissions_change: "Permissions changed",
  quarantine: "Quarantine", unquarantine: "Quarantine removed", unwarn: "Warning removed", strip: "Roles removed", role_change: "Role change",
  nickname_change: "Nickname change", announcement_change: "Announcement change", panel_change: "Role panel change", onboarding_change: "Onboarding change", members_export: "Member list export", voice_disconnect: "Voice disconnect",
  message_delete: "Message deleted", bulk_delete: "Messages deleted", message_preserve: "Messages saved as evidence",
  message_release: "Evidence released", messages_settings: "Message log settings", join_import: "Join history imported",
  channel_lock: "Channel locked", channel_unlock: "Channel unlocked", server_lockdown: "Server locked down", server_unlock: "Server unlocked",
  slowmode_change: "Slowmode changed", request_handle: "Member request answered", newmember_restriction: "New-member restriction" };

/* Honest placeholder for pages of later phases: says what it will do and when, has no fake controls. */
function modSoon(main, title, intro, phase, items) {
  main.innerHTML = head(title, intro) + `
    <section class="group"><h3>Not implemented yet</h3>
      <div class="tablewrap">${empty(`Arrives in phase ${phase}`, "This page is part of the Moderation V2 roadmap and has no working features yet. Nothing here is fake data.", "overview")}</div>
      <div class="rows" style="margin-top:14px">${items.map((t) => `<div class="listrow"><span class="muted">${esc(t)}</span></div>`).join("")}</div>
    </section>`;
}

PAGES["mod-reports"] = async (main) => {
  let caps = [];
  try { caps = (await G("/mod/me")).caps || []; } catch (_) { /* controls stay hidden */ }
  const can = (c) => caps.includes(c);
  const preset = (location.hash.match(/mod-reports\/(\d{1,10})/) || [])[1];
  if (preset) return apDetail(main, Number(preset), can);
  main.innerHTML = head("Reports & Appeals", "Appeals against sanctions, with a staff workflow. Accepting an appeal undoes the sanction; every step is recorded in the audit log.") + `<div id="ap-counts"></div>`;
  const t = pagedTable(main, {
    url: "/mod/appeals", emptyTitle: "No appeals found", emptyIcon: "flag",
    emptyText: "No appeals match these filters. Members can only appeal if appeals are switched on for this server.",
    toolbar: `<select name="state" aria-label="State"><option value="">All states</option>${AP_STATES.map(([k, l]) => `<option value="${k}">${esc(l)}</option>`).join("")}</select>
      ${searchField("user", "Member ID", "Filter by member ID")}${searchField("case", "Case number", "Filter by case number")}`,
    onData: (d) => {
      main.querySelector("#ap-counts").innerHTML = `<div class="rows"><div class="listrow"><span class="muted">${AP_STATES.map(([k, l]) => `${esc(l)}: <b>${d.counts[k] || 0}</b>`).join(" · ")}${d.appeals_enabled ? "" : " · Appeals are currently switched off for members."}</span></div></div>`;
    },
    cols: [
      ["#", (a) => `<a class="linklike" href="#/${S.gid}/mod-reports/${a.id}">#${a.id}</a>`, "nw"],
      ["Filed", (a) => esc(when(a.created_at)), "nw"],
      ["Member", (a, d) => `<a class="linklike" href="#/${S.gid}/mod-members/${esc(a.user_id)}">${who(d.users, a.user_id)}</a>`],
      ["Case", (a) => `<a class="linklike" href="#/${S.gid}/cases/${a.case_number}">#${a.case_number}</a>`, "nw"],
      ["Appeal", (a) => `<div class="mm-text">${esc(a.reason.length > 160 ? a.reason.slice(0, 160) + "…" : a.reason)}</div>`],
      ["State", (a) => apPill(a)],
      ["Reviewer", (a, d) => a.assigned_to ? who(d.users, a.assigned_to) : `<span class="muted">—</span>`]],
  });
};
const AP_STATES = [["pending", "New"], ["under_review", "Under review"], ["awaiting_user", "Waiting for member"], ["accepted", "Accepted"], ["denied", "Denied"], ["closed", "Closed"]];
function apPill(a) {
  const cls = { accepted: "unban", denied: "ban", under_review: "warn", awaiting_user: "warn" }[a.state] || "";
  return `<span class="pill ${cls}">${esc(a.state_label)}</span>`;
}
async function apDetail(main, id, can) {
  let a;
  try { a = await G(`/mod/appeals/${id}`); } catch (e) { main.innerHTML = head("Appeal", "") + `<div class="tablewrap">${empty("Appeal not found", e.message || "It may have been removed.", "flag")}</div>`; return; }
  const handle = a.can["reports.handle"], decide = a.can["appeals.decide"], open_ = !["accepted", "denied"].includes(a.state);
  const ev = (e) => `<div class="listrow"><span>${e.kind === "note" ? "Note" : e.kind === "assign" ? "Assignment" : e.kind === "decision" ? "Decision" : "State change"}${e.to && e.kind !== "assign" ? `: <b>${esc(e.to)}</b>` : ""}
      ${e.note ? `<br><span class="mm-text">${esc(e.note)}</span>` : ""}<br><span class="cellsub">${who(a.users, e.actor_id)} · ${esc(when(e.created_at))}</span></span></div>`;
  main.innerHTML = head(`Appeal #${a.id}`, `Case #${a.case_number} · ${a.state_label}`) + `
    <p><a class="linklike" href="#/${S.gid}/mod-reports">← All appeals</a></p>
    <section class="group"><h3>Appeal ${apPill(a)}</h3><div class="rows">
      <div class="listrow"><span>Member: <a class="linklike" href="#/${S.gid}/mod-members/${esc(a.user_id)}">${who(a.users, a.user_id)}</a> · Filed ${esc(when(a.created_at))}</span></div>
      <div class="listrow"><span class="mm-text">${esc(a.reason)}</span></div>
      <div class="listrow"><span>Reviewer: ${a.assigned_to ? who(a.users, a.assigned_to) : '<span class="muted">nobody yet</span>'}</span></div>
      ${a.reviewed_at ? `<div class="listrow"><span>Decided by ${who(a.users, a.reviewed_by)} on ${esc(when(a.reviewed_at))}${a.review_note ? `<br><span class="mm-text">${esc(a.review_note)}</span>` : ""}${a.revert_note ? `<br><span class="cellsub">Sanction: ${esc(a.revert_note)}</span>` : ""}</span></div>` : ""}</div></section>
    <section class="group"><h3>Sanction appealed</h3><div class="rows">${a.case ? `<div class="listrow"><span><a class="linklike" href="#/${S.gid}/cases/${a.case.number}">Case #${a.case.number}</a> · ${esc(a.case.action)}<br><span class="mm-text">${esc(a.case.reason || "")}</span></span></div>` : `<div class="listrow"><span class="muted">The case is no longer available.</span></div>`}</div></section>
    ${open_ && handle ? `<section class="group"><h3>Workflow</h3><div class="addrow" id="ap-actions">
      ${AP_STATES.filter(([k]) => !["accepted", "denied"].includes(k) && k !== a.state).map(([k, l]) => `<button class="btn small" data-st="${k}">${k === "pending" ? "Reopen as New" : "Set: " + esc(l)}</button>`).join("")}
      <button class="btn small" data-asg="me">Assign to me</button>${a.assigned_to ? `<button class="btn small" data-asg="none">Unassign</button>` : ""}
      <button class="btn small" data-note="1">Add note</button>
      ${decide && a.state !== "closed" ? `<button class="btn primary" data-dec="accept">Accept…</button><button class="btn small danger" data-dec="deny">Deny…</button>` : ""}</div></section>` : ""}
    <section class="group"><h3>History</h3><div class="rows">${a.events.length ? a.events.map(ev).join("") : '<div class="listrow"><span class="muted">No staff activity yet.</span></div>'}</div></section>`;
  const reload = () => apDetail(main, id, can);
  const box = main.querySelector("#ap-actions");
  if (box) box.addEventListener("click", guard(async (e) => {
    const b = e.target.closest("[data-st],[data-asg],[data-note],[data-dec]");
    if (!b) return;
    const post = (p, body) => send("POST", `/mod/appeals/${id}/${p}`, body);
    if (b.dataset.st) {
      const k = b.dataset.st, need = k === "awaiting_user" || k === "closed";
      const ans = await mmDialog({ title: `Set to ${AP_STATES.find((s) => s[0] === k)[1]}?`, text: "The change is recorded in the appeal history and the audit log.", confirmLabel: "Confirm", reasonLabel: "Note", reasonRequired: need, withCase: false });
      if (!ans) return;
      await post("state", { state: k, note: ans.reason || null }); toast("Appeal updated."); reload();
    } else if (b.dataset.asg) {
      const me = (await G("/mod/me")).user_id;
      await post("assign", { assignee: b.dataset.asg === "none" ? null : me }); toast("Reviewer updated."); reload();
    } else if (b.dataset.note) {
      const ans = await mmDialog({ title: "Add a staff note", text: "Only staff can read it. The member is not told.", confirmLabel: "Add note", reasonLabel: "Note", withCase: false });
      if (!ans) return;
      await post("note", { note: ans.reason }); toast("Note added."); reload();
    } else if (b.dataset.dec) {
      const acc = b.dataset.dec === "accept";
      const ans = await mmDialog({ title: acc ? "Accept this appeal?" : "Deny this appeal?", text: acc ? "The sanction on the case will be undone and the member is told. This can't be reversed from here." : "The member is told. A decision is final for this case.", confirmLabel: acc ? "Accept appeal" : "Deny appeal", danger: !acc, reasonLabel: "Reason for the decision", withCase: false });
      if (!ans) return;
      const out = await post("decide", { decision: b.dataset.dec, note: ans.reason, confirm: true });
      toast(out.revert_note ? `Appeal accepted. ${out.revert_note}` : "Appeal decided."); reload();
    }
  }));
}
PAGES["mod-logs"] = async (main) => {
  let acts = [];
  main.innerHTML = head("Moderator Logs", "Everything staff did through the dashboard. Entries can't be edited or deleted by anyone, including administrators.");
  const t = pagedTable(main, {
    url: "/mod/audit", emptyTitle: "No log entries", emptyIcon: "logs",
    emptyText: "Nothing matches these filters. Only actions taken through the Moderation dashboard are recorded here; commands typed in Discord are in Cases.",
    toolbar: `${searchField("q", "Search reason or name", "Search reason or name")}${searchField("actor", "Staff member ID", "Filter by staff member ID")}${searchField("target", "Target member ID", "Filter by target member ID")}
      <select name="action" aria-label="Action"><option value="">All actions</option></select>${searchField("case", "Case number", "Filter by case number")}
      <label class="mm-date"><span class="muted">From</span><input type="date" name="fd" aria-label="From date"></label>
      <label class="mm-date"><span class="muted">To</span><input type="date" name="td" aria-label="To date"></label>`,
    extra: () => ({ from: mmTs(main.querySelector('[name="fd"]')?.value, false), to: mmTs(main.querySelector('[name="td"]')?.value, true) }),
    onData: (d) => {
      if (acts.length) return;
      acts = d.actions || [];
      main.querySelector('#tb [name="action"]').insertAdjacentHTML("beforeend", acts.map((a) => `<option value="${esc(a)}">${esc(MOD_ACTION_EN[a] || a.replace(/_/g, " "))}</option>`).join(""));
    },
    cols: [
      ["When", (e) => `<span title="${esc(when(e.created_at))}">${esc(when(e.created_at))}</span>`, "nw"],
      ["Staff", (e, d) => `<a class="linklike" href="#/${S.gid}/mod-members/${esc(e.actor_id)}">${who(d.users, e.actor_id)}</a>`],
      ["Action", (e) => `<span class="pill">${esc(MOD_ACTION_EN[e.action] || e.action.replace(/_/g, " "))}</span>${e.source && e.source !== "dashboard" ? ` <span class="cellsub">${esc(e.source)}</span>` : ""}`],
      ["Target", (e, d) => e.target_id ? `<a class="linklike" href="#/${S.gid}/mod-members/${esc(e.target_id)}">${who(d.users, e.target_id)}</a>` : `<span class="muted">—</span>`],
      ["Case", (e) => e.case_number ? `<a class="linklike" href="#/${S.gid}/cases/${e.case_number}">#${e.case_number}</a>` : `<span class="muted">—</span>`, "nw"],
      ["Reason / details", (e) => `<div class="mm-text">${e.reason ? esc(e.reason) : '<span class="muted">(no reason)</span>'}</div>${alDetails(e)}`]],
  });
};
function alDetails(e) {
  const has = (v) => v !== null && v !== undefined && v !== "";
  if (!has(e.previous_state) && !has(e.new_state)) return "";
  const show = (v) => esc(typeof v === "string" ? v : JSON.stringify(v, null, 1));
  return `<details class="mm-orig"><summary>Before / after</summary>${has(e.previous_state) ? `<div class="cellsub">Before</div><pre class="mm-text">${show(e.previous_state)}</pre>` : ""}${has(e.new_state) ? `<div class="cellsub">After</div><pre class="mm-text">${show(e.new_state)}</pre>` : ""}</details>`;
}
PAGES["mod-notes"] = async (main) => {
  const preset = (location.hash.match(/mod-notes\/(\d{1,20})/) || [])[1];
  main.innerHTML = head("Staff Notes", "Private notes about members, visible only to staff. Edits and deletions keep the old text in the audit trail.") + `<div id="sn-add"></div>`;
  let data = null;
  const drawAdd = () => {
    const box = main.querySelector("#sn-add");
    if (!data.can.write) { box.innerHTML = `<p class="muted" style="margin:0 4px 12px">Your staff level can read notes but not write them.</p>`; return; }
    box.innerHTML = `<section class="group"><h3>Add a note</h3><div class="addrow"><input id="sn-uid" type="text" inputmode="numeric" maxlength="20" placeholder="Member ID" aria-label="Member ID" style="max-width:220px" value="${esc(preset || "")}">
      <input id="sn-text" type="text" maxlength="${data.max_note}" placeholder="Note" aria-label="Note text" style="flex:1;min-width:180px"><button class="btn primary" id="sn-save">Add note</button></div></section>`;
  };
  const t = pagedTable(main, {
    url: "/mod/notes", emptyTitle: "No notes found", emptyIcon: "note",
    emptyText: "No staff notes match these filters.",
    toolbar: `${searchField("q", "Search note text", "Search note text")}${searchField("user", "Member ID", "Filter by member ID")}${searchField("author", "Author ID", "Filter by author ID")}`,
    onData: (d) => { const first = !data; data = d; if (first) drawAdd(); },
    cols: [
      ["When", (n) => `<span title="${esc(when(n.created_at))}">${esc(when(n.created_at))}</span>${n.edited_at ? ` <span class="pill warn" title="${esc(when(n.edited_at))}">Edited</span>` : ""}`, "nw"],
      ["Member", (n, d) => `<a class="linklike" href="#/${S.gid}/mod-members/${esc(n.user_id)}">${who(d.users, n.user_id)}</a>`],
      ["Note", (n) => `<div class="mm-text">${esc(n.content)}</div>`],
      ["Author", (n, d) => who(d.users, n.author_id)],
      ["", (n, d) => (d.can.write && (n.mine || d.can.manage)) ? `<button class="btn small" data-ed="${n.id}">Edit</button> <button class="btn small danger" data-del="${n.id}">Delete</button>` : "", "num"]],
    onClick: guard(async (e) => {
      const ed = e.target.closest("[data-ed]"), del = e.target.closest("[data-del]");
      if (!ed && !del) return;
      const id = Number((ed || del).dataset.ed || (del && del.dataset.del));
      const row = data.items.find((n) => n.id === id);
      if (!row) return;
      if (ed) {
        const ans = await noteDialog({ title: "Edit note", content: row.content, max: data.max_note, confirmLabel: "Save changes" });
        if (!ans) return;
        await send("POST", `/mod/notes/${id}/edit`, { content: ans.content, reason: ans.reason }); toast("Note updated."); t.reload();
      } else {
        const ans = await noteDialog({ title: "Delete this note?", text: "The note disappears from the list. Its text stays in the audit trail.", confirmLabel: "Delete note", danger: true, noContent: true });
        if (!ans) return;
        await send("POST", `/mod/notes/${id}/delete`, { reason: ans.reason, confirm: true }); toast("Note deleted."); t.reload();
      }
    }),
  });
  if (preset) { const u = main.querySelector('#tb [name="user"]'); u.value = preset; u.dispatchEvent(new Event("change", { bubbles: true })); }
  main.addEventListener("click", guard(async (e) => {
    if (e.target.id !== "sn-save") return;
    const uid = main.querySelector("#sn-uid").value.trim(), text = main.querySelector("#sn-text").value.trim();
    if (!/^\d{1,19}$/.test(uid)) { toast("Enter the member's numeric Discord ID.", true); return; }
    if (!text) { toast("Write the note first.", true); return; }
    await send("POST", "/mod/notes", { user_id: uid, content: text });
    main.querySelector("#sn-text").value = ""; toast("Note added."); t.reload();
  }));
};
/* Dialog with an optional note text and a required reason (edit / delete of staff notes). */
function noteDialog({ title, text = "", content = "", max = 900, confirmLabel, danger = false, noContent = false }) {
  return new Promise((resolve) => {
    const prev = document.activeElement, el = document.createElement("div");
    el.className = "modal";
    el.innerHTML = `<div class="dialog" role="dialog" aria-modal="true" aria-labelledby="dlg-t" style="max-width:520px">
      <div class="chipicon">${ico(danger ? "warns" : "note")}</div><h3 id="dlg-t">${esc(title)}</h3>${text ? `<p>${esc(text)}</p>` : ""}
      ${noContent ? "" : `<label class="field"><span>Note</span><textarea id="nd-c" rows="4" maxlength="${max}"></textarea></label>`}
      <label class="field"><span>Reason (required)</span><textarea id="nd-r" rows="2" maxlength="500"></textarea></label>
      <p id="nd-err" role="alert" style="color:var(--danger);margin:8px 0 0" hidden></p>
      <div class="dialog-actions"><button class="btn ghost" data-r="0">Cancel</button><button class="btn ${danger ? "solid-danger" : "primary"}" data-r="1">${esc(confirmLabel)}</button></div></div>`;
    if (!noContent) el.querySelector("#nd-c").value = content;
    const done = (v) => { document.removeEventListener("keydown", onKey, true); el.remove(); if (prev && prev.focus) prev.focus(); resolve(v); };
    const onKey = (e) => {
      if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); done(null); }
      if (e.key === "Tab") { const b = [...el.querySelectorAll("button, textarea")]; const i = b.indexOf(document.activeElement); e.preventDefault(); b[(i + (e.shiftKey ? -1 : 1) + b.length) % b.length].focus(); }
    };
    el.addEventListener("click", (e) => {
      if (e.target === el) return done(null);
      const b = e.target.closest("[data-r]");
      if (!b) return;
      if (b.dataset.r === "0") return done(null);
      const c = noContent ? "" : el.querySelector("#nd-c").value.trim(), r = el.querySelector("#nd-r").value.trim(), err = el.querySelector("#nd-err");
      const bad = !noContent && !c ? "The note can't be empty." : !noContent && c === content.trim() ? "Change the text first." : !r ? "Please give a reason." : "";
      if (bad) { err.textContent = bad; err.hidden = false; return; }
      done({ content: c, reason: r });
    });
    document.addEventListener("keydown", onKey, true);
    document.body.appendChild(el);
    (el.querySelector("#nd-c") || el.querySelector("#nd-r")).focus();
  });
}
/* ===================================================================
   Auto Moderation (phase 7a). Data: /mod/automod (+ PUT /mod/automod = master switch, PUT/DELETE /mod/automod/{rule}).
   One row per rule; a rule with no override follows the server-wide Anti-spam settings exactly. Everything is escaped.
   =================================================================== */
const AM_ACTION_HINT = { escalate: "Adds points. The server-wide ladder (warn → mute → kick → ban) decides.", delete: "Deletes the message and logs it. No points, no case.",
  warn: "Deletes the message, records a warning and tells the member.", timeout: "Deletes the message and times the member out. Records a case." };
PAGES["mod-automod"] = async (main) => {
  main.innerHTML = head("Auto Moderation", "Choose how each automatic rule behaves: on or off, its limit, what it does, who is exempt and where it logs. A rule you never change keeps following the server-wide Anti-spam settings. Every change is recorded in the Moderator audit log.") + `<div id="am-out"></div>`;
  const out = main.querySelector("#am-out");
  let d;
  try { d = await G("/mod/automod"); }
  catch (e) { if (e.message !== "Signed out") out.innerHTML = `<div class="tablewrap">${empty("Can't open Auto Moderation", e.message, "shield")}</div>`; return; }
  const roles = (S.meta && S.meta.roles) || [], chans = (S.meta && S.meta.channels) || [], cats = (S.meta && S.meta.categories) || [];
  const rname = (id) => { const r = roles.find((x) => x.id === id); return r ? "@" + r.name : `Role ${id}`; };
  const cname = (id) => { const c = chans.find((x) => x.id === id); if (c) return "#" + c.name; const k = cats.find((x) => x.id === id); return k ? k.name + " (category)" : `Channel ${id}`; };
  let openKey = null, draft = null, busy = false;
  const TA = { escalate: "Add points", delete: "Delete only", warn: "Warn", timeout: "Time out" };
  const status = (r) => r.enabled ? `<span class="pill unban">On</span>` : `<span class="pill">Off</span>`;
  const summary = (r) => {
    const bits = [];
    if (r.kind === "threshold" && r.threshold) bits.push(`limit ${r.threshold} ${esc(r.unit)}`);
    bits.push(esc(TA[r.action] || r.action));
    if (r.points) bits.push(`${r.points} points`);
    if (r.exempt_roles.length || r.exempt_channels.length) bits.push(`${r.exempt_roles.length + r.exempt_channels.length} exemption${r.exempt_roles.length + r.exempt_channels.length === 1 ? "" : "s"}`);
    if (r.log_channel_id) bits.push(`logs to ${esc(cname(r.log_channel_id))}`);
    return bits.join(" · ");
  };
  const chips = (kind, ids) => ids.length ? ids.map((id) => `<span class="pill">${esc(kind === "role" ? rname(id) : cname(id))}${d.can_edit ? ` <button class="linklike" data-rm="${kind}:${esc(id)}" aria-label="Remove ${esc(kind === "role" ? rname(id) : cname(id))}">×</button>` : ""}</span>`).join(" ") : `<span class="muted">None</span>`;
  const panel = (r) => {
    const dis = d.can_edit ? "" : "disabled";
    const freeRoles = roles.filter((x) => !x.managed && !draft.exempt_roles.includes(x.id));
    const freeChans = chans.filter((x) => !draft.exempt_channels.includes(x.id)), freeCats = cats.filter((x) => !draft.exempt_channels.includes(x.id));
    return `<div class="am-panel" data-panel="${esc(r.key)}" style="padding:12px 4px 4px">
      <div class="rows">
        <div class="listrow"><span><b>Rule enabled</b><br><span class="muted">Server-wide setting: ${r.server_enabled ? "on" : "off"}${r.server_threshold ? `, limit ${r.server_threshold}` : ""}.</span></span>
          <label class="switch"><input type="checkbox" role="switch" id="am-en" ${draft.enabled ? "checked" : ""} ${dis} aria-label="Rule enabled"><i></i></label></div>
        ${r.kind === "threshold" ? `<div class="listrow"><span><b>Limit</b><br><span class="muted">${esc(r.unit)} (${r.min}–${r.max})</span></span>
          <input type="number" id="am-th" min="${r.min}" max="${r.max}" value="${draft.threshold ?? ""}" placeholder="${r.server_threshold ?? "off"}" style="max-width:120px" ${dis} aria-label="Limit"></div>` : ""}
        <div class="listrow"><span><b>When it triggers</b><br><span class="muted" id="am-hint">${esc(AM_ACTION_HINT[draft.action])}</span></span>
          <select id="am-act" ${dis} aria-label="Action">${d.actions.map((a) => `<option value="${esc(a.key)}" ${a.key === draft.action ? "selected" : ""}>${esc(TA[a.key] || a.label)}</option>`).join("")}</select></div>
        <div class="listrow"><span><b>Points</b><br><span class="muted">Only used when the action is “Add points”. Blank = default (${r.default_points}).</span></span>
          <input type="number" id="am-pt" min="${d.limits.points_min}" max="${d.limits.points_max}" value="${draft.points ?? ""}" placeholder="${r.default_points}" style="max-width:120px" ${dis} aria-label="Points"></div>
        <div class="listrow" style="align-items:flex-start"><span><b>Exempt roles</b><br>${chips("role", draft.exempt_roles)}</span>
          ${d.can_edit && freeRoles.length ? `<select id="am-addrole" aria-label="Add exempt role"><option value="">Add a role…</option>${freeRoles.map((x) => `<option value="${esc(x.id)}">${esc(x.name)}</option>`).join("")}</select>` : ""}</div>
        <div class="listrow" style="align-items:flex-start"><span><b>Exempt channels</b><br>${chips("channel", draft.exempt_channels)}</span>
          ${d.can_edit && (freeChans.length || freeCats.length) ? `<select id="am-addchan" aria-label="Add exempt channel"><option value="">Add a channel…</option>${freeCats.length ? `<optgroup label="Categories">${freeCats.map((x) => `<option value="${esc(x.id)}">${esc(x.name)}</option>`).join("")}</optgroup>` : ""}<optgroup label="Channels">${freeChans.map((x) => `<option value="${esc(x.id)}">#${esc(x.name)}</option>`).join("")}</optgroup></select>` : ""}</div>
        <div class="listrow"><span><b>Log channel</b><br><span class="muted">Where this rule's actions are logged. Blank = the normal Anti-spam log.</span></span>
          <select id="am-log" ${dis} aria-label="Log channel"><option value="">Default log</option>${chans.map((x) => `<option value="${esc(x.id)}" ${x.id === draft.log_channel_id ? "selected" : ""}>#${esc(x.name)}</option>`).join("")}${draft.log_channel_id && !chans.some((x) => x.id === draft.log_channel_id) ? `<option value="${esc(draft.log_channel_id)}" selected>${esc(cname(draft.log_channel_id))}</option>` : ""}</select></div>
      </div>
      <p class="am-err" role="alert" hidden style="color:var(--danger,#e5484d);margin:8px 2px"></p>
      <div class="addrow">${d.can_edit ? `<button class="btn primary" data-save="1">Save rule</button>${r.custom ? `<button class="btn small danger" data-reset="1">Reset to server-wide</button>` : ""}` : `<span class="muted">Only administrators can change these rules.</span>`}
        <button class="btn ghost" data-close="1">${d.can_edit ? "Cancel" : "Close"}</button></div></div>`;
  };
  const draw = () => {
    const m = d.master, lad = m.ladder;
    out.innerHTML = `
      <section class="group"><h3>Master switch</h3><div class="rows">
        <div class="listrow"><span><b>Automatic moderation</b><br><span class="muted">Turns every rule below on or off at once. This is the same switch as on the Anti-spam page.${m.enabled ? "" : " Rules do nothing while it is off."}</span></span>
          <label class="switch"><input type="checkbox" role="switch" id="am-master" ${m.enabled ? "checked" : ""} ${d.can_edit ? "" : "disabled"} aria-label="Automatic moderation"><i></i></label></div>
        <div class="listrow"><span class="muted">Server-wide ladder for rules set to “Add points”: warn at <b>${lad.warn_at}</b>, mute at <b>${lad.mute_at}</b> (${lad.mute_minutes} min), kick at <b>${lad.kick_at}</b>, ban at <b>${lad.ban_at}</b> points; points cool down over ${lad.decay}s. Messages are ${m.delete_message ? "deleted" : "not deleted"} by default. Flood window: ${m.window_seconds}s. ${d.banned_words} banned word${d.banned_words === 1 ? "" : "s"}. Automatic actions in the last 7 days: <b>${d.cases_7d}</b>.</span></div>
      </div></section>
      <section class="group"><h3>Rules</h3><div class="rows">${d.rules.map((r) => `
        <div class="am-rule" data-key="${esc(r.key)}"><div class="listrow"><span><b>${esc(r.label)}</b> ${status(r)} ${r.custom ? `<span class="pill warn" title="This rule has its own settings">Customised</span>` : ""}<br><span class="muted">${esc(r.desc)}</span><br><span class="cellsub">${summary(r)}</span></span>
          <button class="btn small" data-open="${esc(r.key)}" aria-expanded="${openKey === r.key}">${openKey === r.key ? "Close" : d.can_edit ? "Edit" : "View"}</button></div>
          ${openKey === r.key ? panel(r) : ""}</div>`).join("")}</div>
        <p class="muted" style="margin:10px 2px 0">Banned words and the flood time window are edited on the Anti-spam page. Lockdown, slowmode and the new-member restriction are on the Lockdown page.</p></section>`;
  };
  const open_ = (key) => { const r = d.rules.find((x) => x.key === key); openKey = key; draft = { enabled: r.enabled, threshold: r.kind === "threshold" ? r.threshold : null, points: r.points, action: r.action, exempt_roles: [...r.exempt_roles], exempt_channels: [...r.exempt_channels], log_channel_id: r.log_channel_id }; };
  const sync = () => {
    const el = out.querySelector(".am-panel"); if (!el) return;
    const g = (id) => el.querySelector(id), num = (id) => { const v = g(id) && g(id).value.trim(); return v ? Number(v) : null; };
    draft.enabled = g("#am-en").checked; if (g("#am-th")) draft.threshold = num("#am-th");
    draft.points = num("#am-pt"); draft.action = g("#am-act").value; draft.log_channel_id = g("#am-log").value || null;
  };
  const showErr = (msg) => { const e = out.querySelector(".am-err"); if (e) { e.textContent = msg; e.hidden = false; } else toast(msg, true); };
  draw();
  out.addEventListener("change", async (e) => {
    const t = e.target;
    if (t.id === "am-master") {
      if (busy) return; busy = true; const on = t.checked;
      try { d = await send("PUT", "/mod/automod", { enabled: on }); toast(on ? "Automatic moderation is on." : "Automatic moderation is off."); }
      catch (err) { if (err.message !== "Signed out") toast(err.message, true); }
      finally { busy = false; draw(); }
    } else if (t.id === "am-act") { draft.action = t.value; const h = out.querySelector("#am-hint"); if (h) h.textContent = AM_ACTION_HINT[t.value]; }
    else if (t.id === "am-addrole" && t.value) { sync(); draft.exempt_roles.push(t.value); draw(); }
    else if (t.id === "am-addchan" && t.value) { sync(); draft.exempt_channels.push(t.value); draw(); }
  });
  out.addEventListener("click", async (e) => {
    const b = e.target.closest("button"); if (!b) return;
    if (b.dataset.open) { if (openKey === b.dataset.open) { openKey = null; draft = null; } else open_(b.dataset.open); draw(); return; }
    if (b.dataset.close) { openKey = null; draft = null; draw(); return; }
    if (b.dataset.rm) { sync(); const [k, id] = b.dataset.rm.split(":"); const list = k === "role" ? draft.exempt_roles : draft.exempt_channels; list.splice(list.indexOf(id), 1); draw(); return; }
    if (b.dataset.save && !busy) {
      sync(); busy = true; b.disabled = true;
      try { d = await send("PUT", `/mod/automod/${openKey}`, draft); toast("Rule saved."); openKey = null; draft = null; }
      catch (err) { if (err.message !== "Signed out") showErr(err.message); b.disabled = false; }
      finally { busy = false; }
      if (!openKey) draw();
    } else if (b.dataset.reset && !busy) {
      const r = d.rules.find((x) => x.key === openKey);
      if (!(await confirmDialog({ title: `Reset “${r.label}”?`, text: "This rule goes back to following the server-wide Anti-spam settings. Its own limit, action, exemptions and log channel are removed. The change is recorded in the audit log.", confirmLabel: "Reset rule", danger: true }))) return;
      busy = true;
      try { d = await send("DELETE", `/mod/automod/${openKey}`); toast("Rule reset."); openKey = null; draft = null; }
      catch (err) { if (err.message !== "Signed out") showErr(err.message); }
      finally { busy = false; draw(); }
    }
  });
};

/* ===================================================================
   Lockdown (phase 7b). Data: GET /mod/lockdown; POST /mod/lockdown/lock|unlock {scope, channel_id?, reason?, confirm?};
   PUT /mod/lockdown/slowmode {channel_id, seconds}; PUT /mod/lockdown/newmember {enabled, minutes}.
   Locking remembers what @everyone could do in each channel and unlock puts exactly that back. Everything is escaped.
   =================================================================== */
const LK_PRIOR = { allow: "allowed to write", deny: "read-only", neutral: "default permissions" };
const LK_SLOW = [[0, "Off"], [5, "5 s"], [10, "10 s"], [30, "30 s"], [60, "1 min"], [300, "5 min"], [900, "15 min"], [3600, "1 h"], [21600, "6 h"]];
const lkSlowLabel = (s) => { const f = LK_SLOW.find((x) => x[0] === s); if (f) return f[1]; return s % 60 === 0 ? `${s / 60} min` : `${s} s`; };
PAGES["mod-lockdown"] = async (main) => {
  main.innerHTML = head("Lockdown", "Close channels in an emergency and open them again without losing anything: before a channel is locked the bot saves what @everyone could do there, and unlocking puts exactly that back. Every action is recorded in the Moderator audit log.") + `<div id="lk-out"></div>`;
  const out = main.querySelector("#lk-out");
  let d;
  try { d = await G("/mod/lockdown"); }
  catch (e) { if (e.message !== "Signed out") out.innerHTML = `<div class="tablewrap">${empty("Can't open Lockdown", e.message, "shield")}</div>`; return; }
  let busy = false, q = "", nm = null;
  const staffOnly = !!(S.session.guilds.find((x) => x.id === S.gid) || {}).staff_only;
  const live = () => out.contains(document.activeElement) ? document.activeElement.id : null;
  const act = async (fn) => {
    if (busy) return; busy = true; draw();
    try { const r = await fn(); d = r.view; nm = null; toast(r.message); }
    catch (err) { if (err.message !== "Signed out") toast(err.message, true); }
    finally { busy = false; draw(); }
  };
  const channelRows = () => {
    const needle = q.trim().toLowerCase();
    const all = d.channels.filter((c) => !needle || c.name.toLowerCase().includes(needle));
    const rows = all.slice(0, 50);
    const dis = busy ? "disabled" : "";
    return { more: all.length - rows.length, html: rows.map((c) => {
      const pill = c.locked ? `<span class="pill ban">Locked</span>` : c.read_only ? `<span class="pill">Read-only</span>` : `<span class="pill unban">Open</span>`;
      const slow = d.can_use
        ? `<select data-slow="${esc(c.id)}" aria-label="Slowmode for #${esc(c.name)}" ${dis} ${c.can_slowmode ? "" : "disabled title=\"The bot is missing Manage Channels here\""}>${[...LK_SLOW, ...(LK_SLOW.some((x) => x[0] === c.slowmode) ? [] : [[c.slowmode, lkSlowLabel(c.slowmode)]])].map(([v, l]) => `<option value="${v}" ${v === c.slowmode ? "selected" : ""}>${esc(l)}</option>`).join("")}</select>`
        : esc(c.slowmode ? lkSlowLabel(c.slowmode) : "Off");
      const btn = !d.can_use ? "" : c.locked ? `<button class="btn small" data-unlock="${esc(c.id)}" ${dis}>Unlock</button>`
        : c.read_only ? `<span class="muted">—</span>` : `<button class="btn small" data-lock="${esc(c.id)}" ${dis} ${c.can_lock ? "" : "disabled title=\"The bot is missing Manage Roles here\""}>Lock</button>`;
      return `<tr><td>#${esc(c.name)}</td><td>${pill}</td><td>${slow}</td><td>${btn}</td></tr>`;
    }).join("") };
  };
  const draw = () => {
    const keep = live(), L = d.lockdown, dis = busy ? "disabled" : "";
    const who = L.by ? `<b>${esc(d.users[L.by] ? (d.users[L.by].name || d.users[L.by].username || L.by) : L.by)}</b>` : "the bot (automatic)";
    const SRC = { command: "a Discord command", dashboard: "the dashboard", antiraid: "anti-raid", panic: "panic mode" };
    const raid = d.raid, nmv = nm || { ...d.newmember };
    const cr = channelRows();
    out.innerHTML = `
      <section class="group"><h3>Server lockdown</h3><div class="rows">
        <div class="listrow lk-head"><span><b>${L.active ? `Active: ${L.locked_count} channel${L.locked_count === 1 ? "" : "s"} locked` : "Not active"}</b> ${L.active ? `<span class="pill ban">Locked</span>` : `<span class="pill unban">Open</span>`}<br>
          <span class="muted">${L.active ? `Since ${esc(when(L.since))} by ${who} via ${esc(SRC[L.source] || L.source || "—")}${L.reason ? ` · “${esc(L.reason)}”` : ""}.${L.missing_channels ? ` ${L.missing_channels} locked channel${L.missing_channels === 1 ? " was" : "s were"} deleted since.` : ""}` : "Locking stops @everyone from writing in every text channel the bot can manage. Channels that are already read-only are left exactly as they are."}</span></span>
          ${d.can_use ? `<span class="addrow" style="margin:0">${L.active ? `<button class="btn primary" id="lk-unlock-all" ${dis}>Unlock server</button>` : ""}<button class="btn ${L.active ? "" : "danger"}" id="lk-lock-all" ${dis}>${L.active ? "Lock the rest" : "Lock server"}</button></span>` : `<span class="muted">Needs a Senior moderator or higher to change.</span>`}</div>
        ${L.active ? d.locked.map((r) => `<div class="listrow"><span>${r.name ? "#" + esc(r.name) : `<span class="muted">Deleted channel ${esc(r.id)}</span>`}<br><span class="cellsub">Before the lockdown: ${esc(LK_PRIOR[r.prior] || r.prior)} · locked ${esc(when(r.locked_at))}</span></span></div>`).join("") : ""}
        <div class="listrow"><span class="muted">Anti-raid: ${raid.enabled ? "<b>on</b>" : "off"}${raid.enabled ? `; closes the server for ${raid.lockdown_minutes} min on a raid: <b>${raid.lockdown_on_raid ? "yes" : "no"}</b>` : ""}${raid.panic ? "; <b>panic mode is on</b>" : ""}${raid.active_now ? "; <b>defensive mode is active right now</b>" : ""}. ${staffOnly ? "" : `Raid detection is set up on the <a class="linklike" href="#/${esc(S.gid)}/antiraid">Anti-raid page</a>.`}</span></div>
      </div></section>
      <section class="group"><h3>Channels</h3>
        <div class="addrow"><label class="search">${ico("search")}<input type="search" id="lk-q" placeholder="Find a channel" autocomplete="off" aria-label="Find a channel" value="${esc(q)}"></label></div>
        <div class="tablewrap"><table class="tbl"><thead><tr><th>Channel</th><th>State</th><th>Slowmode</th><th></th></tr></thead><tbody>${cr.html || `<tr><td colspan="4" class="muted">No channel matches.</td></tr>`}</tbody></table></div>
        ${cr.more > 0 ? `<p class="muted" style="margin:8px 2px 0">${cr.more} more channel${cr.more === 1 ? "" : "s"}: type in the search box to narrow the list.</p>` : ""}
        <p class="muted" style="margin:8px 2px 0">Slowmode changes apply straight away. “Read-only” channels already deny @everyone; the lockdown never touches them.</p></section>
      <section class="group"><h3>New-member restriction</h3><div class="rows">
        <div class="listrow"><span><b>Restrict new members</b><br><span class="muted">Every member who joins gets the server's quarantine role (${d.newmember.role_name ? "@" + esc(d.newmember.role_name) : "not set"}) for the time below, then it is removed automatically. Bots are skipped. A staff quarantine replaces the timer.${d.newmember.problem ? ` <b>${esc(d.newmember.problem)}</b>` : ""}</span></span>
          <label class="switch"><input type="checkbox" role="switch" id="lk-nm-on" ${nmv.enabled ? "checked" : ""} ${d.can_manage && !busy ? "" : "disabled"} aria-label="Restrict new members"><i></i></label></div>
        <div class="listrow"><span><b>Minutes</b><br><span class="muted">${d.limits.minutes_min}–${d.limits.minutes_max}</span></span>
          <input type="number" id="lk-nm-min" min="${d.limits.minutes_min}" max="${d.limits.minutes_max}" value="${esc(nmv.minutes)}" style="max-width:120px" ${d.can_manage && !busy ? "" : "disabled"} aria-label="Minutes of restriction"></div>
        <div class="addrow">${d.can_manage ? `<button class="btn primary" id="lk-nm-save" ${dis}>Save</button>` : `<span class="muted">Only administrators can change this.</span>`}</div>
      </div></section>`;
    if (keep) { const el = out.querySelector("#" + keep); if (el) { el.focus(); if (el.setSelectionRange && el.type === "search") { const n = el.value.length; el.setSelectionRange(n, n); } } }
  };
  draw();
  const ask = (title, text, label, danger) => confirmDialog({ title, text, confirmLabel: label, danger, reason: { label: "Reason (optional)", placeholder: "Saved in the audit log", max: d.limits.reason_max } });
  out.addEventListener("input", (e) => { if (e.target.id === "lk-q") { q = e.target.value; draw(); } });
  out.addEventListener("change", async (e) => {
    const t = e.target;
    if (t.dataset.slow) {
      await act(() => send("PUT", "/mod/lockdown/slowmode", { channel_id: t.dataset.slow, seconds: Number(t.value) }));   // redrawn from the server's answer, or the old value on failure
    } else if (t.id === "lk-nm-on" || t.id === "lk-nm-min") {
      nm = { ...d.newmember, enabled: out.querySelector("#lk-nm-on").checked, minutes: out.querySelector("#lk-nm-min").value };
    }
  });
  out.addEventListener("click", async (e) => {
    const b = e.target.closest("button"); if (!b || busy) return;
    if (b.id === "lk-lock-all") {
      const r = await ask("Lock the whole server?", "@everyone will not be able to write in any text channel the bot can manage until you unlock. Channels that are already read-only stay as they are. The current permissions are saved first so unlocking restores them.", "Lock server", true);
      if (r) await act(() => send("POST", "/mod/lockdown/lock", { scope: "server", confirm: true, reason: r.reason || undefined }));
    } else if (b.id === "lk-unlock-all") {
      const r = await ask("Unlock the server?", `Restores the saved permissions in ${d.lockdown.locked_count} channel${d.lockdown.locked_count === 1 ? "" : "s"}. A channel someone changed by hand during the lockdown is left as it is.`, "Unlock server", false);
      if (r) await act(() => send("POST", "/mod/lockdown/unlock", { scope: "server", confirm: true, reason: r.reason || undefined }));
    } else if (b.dataset.lock) {
      const c = d.channels.find((x) => x.id === b.dataset.lock);
      const r = await ask(`Lock #${c.name}?`, "@everyone will not be able to write here until it is unlocked. The current permission is saved first.", "Lock channel", true);
      if (r) await act(() => send("POST", "/mod/lockdown/lock", { scope: "channel", channel_id: c.id, reason: r.reason || undefined }));
    } else if (b.dataset.unlock) {
      const c = d.channels.find((x) => x.id === b.dataset.unlock);
      const r = await ask(`Unlock #${c.name}?`, "The permission saved when it was locked is put back.", "Unlock channel", false);
      if (r) await act(() => send("POST", "/mod/lockdown/unlock", { scope: "channel", channel_id: c.id, reason: r.reason || undefined }));
    } else if (b.id === "lk-nm-save") {
      const on = out.querySelector("#lk-nm-on").checked, raw = out.querySelector("#lk-nm-min").value.trim();
      const minutes = /^\d+$/.test(raw) ? Number(raw) : NaN;
      if (!Number.isInteger(minutes) || minutes < d.limits.minutes_min || minutes > d.limits.minutes_max) { toast(`Minutes must be a whole number from ${d.limits.minutes_min} to ${d.limits.minutes_max}.`, true); return; }
      await act(() => send("PUT", "/mod/lockdown/newmember", { enabled: on, minutes }));
    }
  });
};

PAGES["mod-overview"] = async (main) => {
  const [d, me] = await Promise.all([G(`/mod/overview?tz=${new Date().getTimezoneOffset()}`), G("/mod/me")]);
  const st = d.stats;
  const stat = (icon, value, label, sub) => `<div class="stat"><div class="chipicon">${ico(icon)}</div>
    <b ${typeof value === "number" ? `data-n="${value}"` : ""}>${value == null ? "—" : esc(value)}</b><span>${esc(label)}</span>${sub ? `<span class="dim" style="font-size:12px">${esc(sub)}</span>` : ""}</div>`;
  const soon = (k) => `Arrives in phase ${d.not_yet[k]}`;
  const max = Math.max(1, ...d.chart.map((c) => c.count));
  const total14 = d.chart.reduce((a, c) => a + c.count, 0);
  const bw = 560 / d.chart.length;
  const day = (ts) => new Date(ts * 1000).toLocaleDateString(undefined, { month: "short", day: "numeric" });
  const bars = d.chart.map((c, i) => {
    const h = Math.round((c.count / max) * 96);
    return `<g><title>${esc(day(c.day))}: ${c.count} case${c.count === 1 ? "" : "s"}</title>
      <rect x="${(i * bw + 4).toFixed(1)}" y="${108 - h}" width="${(bw - 8).toFixed(1)}" height="${Math.max(h, c.count ? 2 : 0)}" rx="3" fill="currentColor" opacity=".85"/></g>`;
  }).join("");
  const staffMax = Math.max(1, ...d.staff.map((s) => s.count));
  main.innerHTML = head("Moderation Overview", `Real numbers from your cases, warnings and appeals. Your staff level: ${me.tier_label}.`) + `
    <div class="stats">
      ${stat("cases", st.cases_total, "total cases")}
      ${stat("cases", st.cases_today, "cases today")}
      ${stat("cases", st.cases_week, "cases this week")}
      ${stat("shield", st.active_punishments, "active punishments", `${st.active_bans} ban${st.active_bans === 1 ? "" : "s"} · ${st.active_timeouts} timeout${st.active_timeouts === 1 ? "" : "s"} · ${st.active_quarantines} timed quarantine${st.active_quarantines === 1 ? "" : "s"}`)}
      ${stat("blocked", st.active_bans, "active bans")}
      ${stat("warns", st.active_timeouts, "active timeouts")}
      ${stat("warns", st.warnings_issued, "warnings issued", `${st.warnings_active} still active`)}
      ${stat("flag", st.open_reports, "open reports", st.open_reports == null ? soon("open_reports") : "")}
      ${stat("tickets", st.pending_appeals, "pending appeals")}
    </div>
    <section class="group"><h3>Moderation activity · last ${d.chart.length} days</h3>
      <div class="tablewrap" style="padding:18px 20px">
        ${total14 ? `<svg viewBox="0 0 560 130" role="img" aria-label="Cases per day, last ${d.chart.length} days" style="width:100%;height:auto;color:var(--ink-2)">${bars}
          <line x1="0" y1="108.5" x2="560" y2="108.5" stroke="var(--line-2)"/>
          <text x="2" y="125" fill="var(--muted)" font-size="11">${esc(day(d.chart[0].day))}</text>
          <text x="558" y="125" fill="var(--muted)" font-size="11" text-anchor="end">${esc(day(d.chart[d.chart.length - 1].day))}</text></svg>`
          : empty("No cases in this period", "The chart fills in as cases are recorded.", "cases")}
      </div></section>
    <section class="group"><h3>Staff activity · last ${d.staff_days} days</h3>
      <div class="tablewrap" style="padding:6px 0">${d.staff.length || d.staff_unknown ? `<div class="rows">${d.staff.map((s) => `
        <div class="listrow"><span>${who(d.users, s.moderator_id)}</span>
        <span style="flex:1;margin:0 16px;height:6px;border-radius:3px;background:var(--line);overflow:hidden"><i style="display:block;height:100%;width:${Math.round(s.count / staffMax * 100)}%;background:var(--ink-2)"></i></span>
        <b class="mono">${s.count}</b></div>`).join("")}
        ${d.staff_unknown ? `<div class="listrow"><span class="unknown">Unknown / unavailable moderator</span><span style="flex:1"></span><b class="mono">${d.staff_unknown}</b></div>` : ""}</div>`
        : empty("No staff activity", "Cases with a known moderator in the last 30 days will appear here.", "trusted")}</div></section>
    <section class="group"><h3>Recent moderator actions</h3>
      ${d.recent_actions.length ? dataTable([
        ["Action", (a) => `<span class="pill">${esc(MOD_ACTION_EN[a.action] || a.action)}</span>`],
        ["Moderator", (a, x) => who(x.users, a.actor_id)],
        ["Target", (a, x) => a.target_id ? who(x.users, a.target_id) : (a.target_name ? esc(a.target_name) : `<span class="muted">—</span>`)],
        ["Reason", (a) => `<div class="reason">${esc(a.reason || "—")}</div>`],
        ["When", (a) => when(a.created_at), "nw"],
      ], d.recent_actions, d) : `<div class="tablewrap">${empty("Nothing recorded yet", "Actions taken from this dashboard (unban, timeout removal, warning removal, permission changes) are logged here from this version on. Older activity is in Cases.", "logs")}</div>`}
    </section>
    <section class="group"><h3>Recent cases</h3>
      ${d.recent_cases.length ? dataTable([
        ["Case", (c) => `<a href="#/${S.gid}/cases">#${c.number}</a>`, "mono"],
        ["Action", (c) => `<span class="pill ${esc(c.action)}">${esc(c.action)}</span>`],
        ["Member", (c, x) => who(x.users, c.user_id)],
        ["Moderator", (c, x) => c.moderator_id ? who(x.users, c.moderator_id) : `<span class="unknown">Unknown / unavailable</span>`],
        ["When", (c) => when(c.created_at), "nw"],
      ], d.recent_cases, d) : `<div class="tablewrap">${empty("No cases yet", "Bans, kicks, timeouts and warnings show up here as they happen.", "cases")}</div>`}
    </section>`;
  countUp(main);
};


/* ===================================================================
   Member Intelligence (phase 2b): search + profile with 7 tabs.
   Data: GET /mod/members and GET /mod/members/{id}. The profile route is #/<guild>/mod-members/<user id>[/<tab>].
   Honest by design: what the bot never recorded is shown as "not recorded", never as zero or a guess.
   =================================================================== */
const MI_FILTERS = [["all", "Everyone"], ["in_server", "In the server now"], ["left", "Left the server"], ["recent", "Joined in the last 7 days"],
  ["new_accounts", "Accounts under 7 days old"], ["punished", "With punishments"], ["multiple_cases", "2 or more cases"],
  ["invited_by", "Invited by…"], ["no_roles", "No roles (not bots)"], ["no_avatar", "Default avatar (not bots)"], ["unverified", "Not verified (not bots)"]];
const MI_TABS = [["overview", "Overview"], ["activity", "Activity"], ["moderation", "Moderation"], ["messages", "Messages"],
  ["invites", "Invites"], ["notes", "Notes"], ["reports", "Reports"]];
const MI_CONF = { exact: ["Exact", "The use counter of exactly one invite went up."], likely: ["Likely", "Inferred; see the reason."],
  ambiguous: ["Ambiguous", "Several invites could match."], unknown: ["Unknown", "The bot could not tell."] };

function miLong(sec) {
  if (sec == null) return "—";
  if (sec < 60) return "under a minute";
  const y = Math.floor(sec / 31536000), rest = sec - y * 31536000;
  return y ? `${y}y ${Math.floor(rest / 86400)}d` : span(sec);
}
function miChan(id) {
  const c = S.meta && S.meta.channels && S.meta.channels.find((x) => x.id === String(id));
  return c ? "#" + c.name : "a channel";
}
function miConf(c) { const [l, t] = MI_CONF[c] || MI_CONF.unknown; return `<span class="pill" title="${esc(t)}">${esc(l)}</span>`; }
const miOpen = (id, inner) => `<button class="linklike mi-open" data-open="${esc(id)}" title="Open this member">${inner}</button>`;

PAGES["mod-members"] = (main) => {
  const m = location.hash.match(/^#\/\d+\/mod-members\/(\d{1,20})(?:\/([a-z]+))?/);
  return m ? miProfile(main, m[1], m[2]) : miSearch(main);
};

function miSearch(main) {
  main.innerHTML = head("Member Intelligence", "Search by name or ID, then open a member to see their profile, invite data, timeline and moderation history.");
  const opts = MI_FILTERS.map(([k, v]) => `<option value="${esc(k)}">${esc(v)}</option>`).join("");
  let last = null;
  pagedTable(main, {
    url: "/mod/members", emptyTitle: "No members found", emptyText: "Nothing matches. Members who already left can only be found by their ID or by a name saved in one of their cases.", emptyIcon: "users",
    toolbar: `<label class="search">${ico("search")}<input type="search" name="q" placeholder="Username, display name or user ID" autocomplete="off" aria-label="Search members"></label>
      <select name="filter" aria-label="Filter members">${opts}</select>
      <input type="text" name="inviter" placeholder="Inviter's user ID" autocomplete="off" aria-label="Inviter user ID" hidden>`,
    onData: (d, tb) => {
      last = d;
      let n = tb.querySelector("[data-note]");
      if (d.note) { if (!n) { n = document.createElement("span"); n.dataset.note = "1"; n.className = "muted"; tb.append(n); } n.textContent = d.note; }
      else if (n) n.remove();
    },
    cols: [
      ["Select", (r) => (r.in_server && !r.bot) ? `<input type="checkbox" class="mb-cb" data-sel="${esc(r.id)}" data-name="${esc(r.name)}" aria-label="Select ${esc(r.name)}" ${MB.picked.has(String(r.id)) ? "checked" : ""}>` : "", "mb-col"],
      ["Member", (r) => miOpen(r.id, `<span class="who">${avatar(r)}${esc(r.name)}${r.bot ? ` <span class="pill">Bot</span>` : ""}</span>`)],
      ["Status", (r) => r.in_server ? `<span class="pill unban">In server</span>` : `<span class="pill">${r.left_at ? "Left" : "Not in server"}</span>`],
      ["Joined", (r) => r.joined_at ? when(r.joined_at) : (r.left_at ? `<span class="muted">left ${esc(when(r.left_at))}</span>` : `<span class="muted">—</span>`), "nw"],
      ["Account created", (r) => when(r.created_at), "nw"],
      ["Cases", (r) => `<span class="mono">${r.cases}</span>${r.active_punishment ? ` <span class="pill ban">Active punishment</span>` : ""}`],
      ["Last case", (r) => r.last_case_at ? when(r.last_case_at) : `<span class="muted">—</span>`, "nw"],
    ],
    onClick: (e) => { const b = e.target.closest("[data-open]"); if (b) location.hash = `#/${S.gid}/mod-members/${b.dataset.open}`; },
  });
  const tb = main.querySelector("#tb"), inv = tb.querySelector('input[name="inviter"]');
  tb.addEventListener("change", (e) => { if (e.target.name === "filter") inv.hidden = e.target.value !== "invited_by"; });
  miImport(main);
  miExport(main);
  miBulk(main);
}

/* Bulk selection (Feature 4, stage 4E). Pure convenience: ticking members only builds a link to Moderation Actions (#/<guild>/mod-actions?ids=a,b,c).
   Nothing is sent from here. Preview, hierarchy / permission checks, confirmation and audit all happen in the existing Moderation Actions flow, which
   re-validates every id on the server (bulk needs the actions.high capability; at most 25 members). Only people in the server now, never bots. */
const MB = { picked: new Map(), max: 25 };
async function miBulk(main) {
  MB.picked = new Map();
  let caps = [];
  try { caps = (await G("/mod/me")).caps || []; } catch (_) { return; }
  const tb = main.querySelector("#tb"), tbl = main.querySelector("#tbl");
  if (!caps.includes("actions.high") || !tb || !tbl || tb.querySelector("#mb-toggle")) return;
  const btn = document.createElement("button");
  btn.type = "button"; btn.className = "btn ghost"; btn.id = "mb-toggle"; btn.textContent = "Select members"; btn.setAttribute("aria-pressed", "false");
  tb.append(btn);
  const bar = document.createElement("div");
  bar.className = "mb-bar"; bar.id = "mb-bar"; bar.hidden = true; bar.setAttribute("aria-live", "polite");
  tb.after(bar);
  const render = () => {
    const n = MB.picked.size;
    bar.innerHTML = `<span><b id="mb-count">${n}</b> selected (up to ${MB.max}, people in the server now)</span>
      <a class="btn small ${n ? "" : "disabled"}" id="mb-go" ${n ? `href="#/${esc(S.gid)}/mod-actions?ids=${[...MB.picked.keys()].join(",")}"` : `aria-disabled="true"`}>Take action on ${n} selected</a>
      <button type="button" class="btn small ghost" id="mb-clear" ${n ? "" : "disabled"}>Clear</button>
      <span class="muted">Nothing happens yet: you will see a preview and confirm in Moderation Actions.</span>`;
  };
  const saveNames = () => { try { sessionStorage.setItem("zyn-bulk-names", JSON.stringify(Object.fromEntries(MB.picked))); } catch (_) { /* optional */ } };
  btn.addEventListener("click", () => {
    const on = !tbl.classList.contains("mb-on");
    tbl.classList.toggle("mb-on", on); bar.hidden = !on; btn.setAttribute("aria-pressed", String(on));
    btn.textContent = on ? "Stop selecting" : "Select members"; render();
  });
  tbl.addEventListener("change", (e) => {
    const c = e.target.closest(".mb-cb"); if (!c) return;
    const id = c.dataset.sel;
    if (c.checked) {
      if (MB.picked.size >= MB.max) { c.checked = false; toast(`At most ${MB.max} members at a time.`, true); return; }
      MB.picked.set(id, c.dataset.name);
    } else MB.picked.delete(id);
    saveNames(); render();
  });
  bar.addEventListener("click", (e) => {
    if (e.target.closest("#mb-go.disabled")) { e.preventDefault(); return; }
    if (e.target.closest("#mb-clear")) { MB.picked.clear(); tbl.querySelectorAll(".mb-cb").forEach((c) => { c.checked = false; }); saveNames(); render(); }
  });
}

/* CSV export of a read-only member list (Feature 4, stage 4D-b). Admin only (cap members.export). The server decides what is exported; the button only
   offers the lists the server accepts (people in the server now, bots excluded). The search text and the "Everyone" list are not exported. */
const MI_EXPORTABLE = new Set(["in_server", "recent", "new_accounts", "no_roles", "no_avatar", "unverified"]);
async function miExport(main) {
  let caps = [];
  try { caps = (await G("/mod/me")).caps || []; } catch (_) { return; }
  const tb = main.querySelector("#tb");
  if (!caps.includes("members.export") || !tb || tb.querySelector("#mi-export")) return;
  const btn = document.createElement("button");
  btn.type = "button"; btn.className = "btn ghost"; btn.id = "mi-export"; btn.textContent = "Download CSV";
  const hint = document.createElement("span");
  hint.className = "muted"; hint.id = "mi-export-hint";
  tb.append(btn, hint);
  const flt = () => (tb.querySelector('select[name="filter"]') || {}).value || "all";
  const sync = () => {
    const ok = MI_EXPORTABLE.has(flt());
    btn.disabled = !ok;
    hint.textContent = ok ? "People in the server now, bots excluded. The search text is not used." : "Choose a list of people in the server now (not Everyone, Left, punishments or invites) to download it.";
    btn.title = hint.textContent;
  };
  tb.addEventListener("change", (e) => { if (e.target.name === "filter") sync(); });
  sync();
  btn.addEventListener("click", guard(async () => {
    const f = flt();
    if (!MI_EXPORTABLE.has(f)) return;
    btn.disabled = true;
    try {
      const res = await fetch(`/api/guilds/${S.gid}/mod/members/export?filter=${encodeURIComponent(f)}`, { credentials: "same-origin", headers: { "X-Requested-With": "zyn-dashboard" } });
      if (!res.ok) { let msg = `Export failed (${res.status})`; try { msg = (await res.json()).error || msg; } catch (_) { /* keep */ } throw new Error(msg); }
      const url = URL.createObjectURL(await res.blob());
      const a = document.createElement("a"); a.href = url; a.download = `members-${f}.csv`; document.body.append(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 4000);
      toast(res.headers.get("X-Export-Truncated") ? "Downloaded the newest 20,000 members (there are more)" : "Member list downloaded");
    } finally { sync(); }
  }));
}

/* Import of OLD join history from a join-log channel (admin only, cap members.import). Preview first, then confirm. */
async function miImport(main) {
  let caps = [];
  try { caps = (await G("/mod/me")).caps || []; } catch (_) { return; }
  const tb = main.querySelector("#tb");
  if (!caps.includes("members.import") || !tb) return;
  const chans = S.meta && S.meta.channels;
  const chanField = chans && chans.length
    ? `<select name="ji-chan" aria-label="Join-log channel"><option value="">Choose the join-log channel…</option>${chans.map((c) => `<option value="${esc(c.id)}">#${esc(c.name)}</option>`).join("")}</select>`
    : `<input type="text" name="ji-chan" inputmode="numeric" placeholder="Join-log channel ID" autocomplete="off" aria-label="Join-log channel ID">`;
  const sec = document.createElement("section");
  sec.className = "group"; sec.id = "ji";
  sec.innerHTML = `<h3>Import old join history</h3><div class="tablewrap" style="padding:18px 20px">
    <p class="muted" style="margin:0 0 12px">Joins before tracking started are not stored. If your join-log channel has the bot's old "Miembro nuevo" messages, they can be read back so each member's profile shows when they joined and which invite the log named. Imported invites are labelled <b>Likely</b>, never <b>Exact</b>. Nothing existing is changed or overwritten, and only messages posted by this bot are read.</p>
    <div class="toolbar">${chanField}
      <select name="ji-limit" aria-label="Messages to scan"><option value="1000">Scan last 1,000 messages</option><option value="5000" selected>Scan last 5,000 messages</option><option value="20000">Scan last 20,000 messages</option></select>
      <button class="btn ghost" id="ji-scan">Scan channel</button></div>
    <div id="ji-out" aria-live="polite" style="margin-top:14px"></div></div>`;
  tb.before(sec);
  const out = sec.querySelector("#ji-out"), scanBtn = sec.querySelector("#ji-scan");
  let req = null, found = 0;
  const val = (n) => sec.querySelector(`[name="${n}"]`).value.trim();
  const clear = () => { req = null; found = 0; out.innerHTML = ""; };
  sec.addEventListener("change", (e) => { if (e.target.name === "ji-chan" || e.target.name === "ji-limit") clear(); });
  scanBtn.addEventListener("click", guard(async () => {
    const channel_id = val("ji-chan");
    if (!channel_id) { toast("Choose the channel that holds the join log first.", true); return; }
    const body = { channel_id, limit: Number(val("ji-limit")) };
    scanBtn.disabled = true; scanBtn.textContent = "Scanning…"; out.innerHTML = `<span class="muted">Reading the channel history. This can take a little while…</span>`;
    let d;
    try { d = await send("POST", "/mod/joinimport/preview", body); }
    catch (e) { out.innerHTML = ""; throw e; }
    finally { scanBtn.disabled = false; scanBtn.textContent = "Scan channel"; }
    req = body; found = d.importable;
    const bc = d.by_confidence || {};
    const lines = [
      `Read <b>${d.scanned}</b> messages in <b>#${esc(d.channel.name)}</b> and found <b>${d.found}</b> join entries.`,
      d.importable ? `<b>${d.importable}</b> new to import (${bc.likely || 0} with a named invite, ${bc.ambiguous || 0} not conclusive, ${bc.unknown || 0} with no invite named).` : `<b>Nothing new to import.</b>`,
      `${d.skipped_existing} already recorded · ${d.skipped_duplicate} duplicates skipped.`,
    ];
    if (d.reached_limit) lines.push(`<b>Stopped at the scan limit.</b> Older joins may exist; choose a larger scan and scan again.`);
    let html = `<div class="rows">${lines.map((l) => `<div class="listrow"><span>${l}</span></div>`).join("")}</div>`;
    if (d.importable) {
      html += `<div style="margin-top:12px">${dataTable([
        ["Member", (r) => miOpen(r.user_id, `<span class="mono">${esc(r.user_id)}</span>`)],
        ["Joined", (r) => when(r.joined_at), "nw"],
        ["Invite", (r) => r.code ? `<span class="mono">${esc(r.code)}</span>` : `<span class="muted">—</span>`],
        ["Invited by", (r) => r.inviter_id ? `<span class="mono">${esc(r.inviter_id)}</span>` : `<span class="muted">—</span>`],
        ["Confidence", (r) => miConf(r.confidence)],
      ], d.sample, d)}</div>
      ${d.importable > d.sample_size ? `<p class="muted" style="margin:8px 0 0">Showing the first ${d.sample_size} of ${d.importable}.</p>` : ""}
      <div style="margin-top:14px"><button class="btn primary" id="ji-run">Import ${d.importable} joins</button></div>`;
    }
    out.innerHTML = html;
  }));
  out.addEventListener("click", guard(async (e) => {
    const o = e.target.closest("[data-open]");
    if (o) { location.hash = `#/${S.gid}/mod-members/${o.dataset.open}`; return; }
    if (!e.target.closest("#ji-run") || !req) return;
    const n = found;
    if (!(await confirmDialog({ title: `Import ${n} joins?`, text: "This adds join and invite records from the old join log. Existing records are not changed. Imported invites are labelled as coming from the old log, and the import is written to the Moderator audit log.", confirmLabel: `Import ${n}` }))) return;
    const r = await send("POST", "/mod/joinimport/run", { ...req, confirm: true, confirm_count: n });
    toast(`Imported ${r.imported} joins.`);
    out.innerHTML = `<div class="rows"><div class="listrow"><span>Imported <b>${r.imported}</b> joins from ${r.scanned} scanned messages. Open a member's profile to see them.</span></div></div>`;
    req = null; found = 0;
  }));
}

function miTimeline(items, d) {
  if (!items.length) return `<div class="tablewrap">${empty("Nothing recorded yet", "Events appear here as the bot sees them. Nothing from before tracking started is available.", "logs")}</div>`;
  const text = (t) => {
    const x = t.data || {};
    if (t.source === "case") {
      const who_ = t.moderator_id ? who(d.users, t.moderator_id) : `<span class="unknown">Unknown / unavailable</span>`;
      return `<b>Case #${t.number}</b>${t.voided ? ` <span class="pill">Voided</span>` : ""} · ${who_}${t.reason ? `<div class="reason">${esc(t.reason)}</div>` : ""}`;
    }
    if (t.source === "appeal") return `Appeal for case #${t.number}: <b>${esc(t.status)}</b>`;
    switch (t.kind) {
      case "join": return "Joined the server";
      case "leave": return "Left the server";
      case "nickname": return `Nickname: ${esc(x.old || "(none)")} → ${esc(x.new || "(none)")}`;
      case "role_add": return `Role added: ${esc(x.role || x.role_id)}`;
      case "role_remove": return `Role removed: ${esc(x.role || x.role_id)}`;
      case "verified": return "Verified (verification role given)";
      case "voice_join": return `Joined voice in ${esc(miChan(t.channel_id))}`;
      case "voice_leave": return `Left voice in ${esc(miChan(t.channel_id))}`;
      case "voice_move": return `Moved to voice in ${esc(miChan(t.channel_id))}`;
      default: return esc(t.kind);
    }
  };
  const label = (t) => t.source === "case" ? (MOD_ACTION_EN[t.kind] || t.kind) : t.source === "appeal" ? "Appeal" : t.kind.replace("_", " ");
  return `<div class="rows">${items.map((t) => `<div class="listrow"><span style="flex:0 0 150px"><span class="pill ${esc(t.source === "case" ? t.kind : "")}">${esc(label(t))}</span></span>
    <span style="flex:1;min-width:0">${text(t)}</span><span class="muted nw mono" style="font-size:13px">${esc(when(t.at))}</span></div>`).join("")}</div>`;
}

async function miProfile(main, uid, tab) {
  let d;
  try { d = await G(`/mod/members/${encodeURIComponent(uid)}`); }
  catch (e) {
    main.innerHTML = head("Member not found", "") + `<div class="tablewrap">${empty("Can't open this member", e.message, "users")}</div>
      <p><a class="btn small" href="#/${S.gid}/mod-members">Back to search</a></p>`;
    return;
  }
  const m = d.member, ms = d.membership, mod = d.moderation;
  const live = (a) => a.filter((c) => !c.voided);
  const stat = (icon, value, label, sub) => `<div class="stat"><div class="chipicon">${ico(icon)}</div><b>${value == null ? "—" : esc(value)}</b><span>${esc(label)}</span>${sub ? `<span class="dim" style="font-size:12px">${esc(sub)}</span>` : ""}</div>`;
  const kv = (k, v) => `<div class="listrow"><span class="muted" style="flex:0 0 190px">${esc(k)}</span><span style="flex:1;min-width:0;overflow-wrap:anywhere">${v}</span></div>`;
  const inv = d.invite, nyet = d.not_yet;

  /* ---- overview ---- */
  const identity = [
    kv("User ID", `<span class="mono">${esc(m.id)}</span>`),
    kv("Username", esc(m.username || "—") + (m.global_name && m.global_name !== m.username ? ` <span class="muted">(${esc(m.global_name)})</span>` : "")),
    kv("Account created", `${esc(when(ms.created_at))} <span class="muted">· ${esc(miLong(ms.account_age_seconds))} ago</span>`),
    kv("Joined this server", ms.joined_at ? `${esc(when(ms.joined_at))} <span class="muted">· member for ${esc(miLong(ms.duration_seconds))}</span>` :
      (ms.in_server ? `<span class="muted">Discord didn't report a join date</span>` : `<span class="muted">Not in the server</span>`)),
    !ms.in_server ? kv("Left", ms.left_at ? `${esc(when(ms.left_at))}${ms.last_stay_seconds != null ? ` <span class="muted">· stayed ${esc(miLong(ms.last_stay_seconds))}</span>` : ""}` : `<span class="muted">Not recorded (they left before tracking started)</span>`) : "",
    kv("Joins recorded", ms.joins_recorded ? `${ms.joins_recorded}${ms.joins_recorded > 1 ? " (has rejoined)" : ""}` : `<span class="muted">None — joined before tracking started</span>`),
    d.timed_out_until ? kv("Timed out until", esc(when(d.timed_out_until))) : "",
  ].join("");
  const rolesHtml = d.roles.length ? d.roles.map((r) => `<span class="pill">${esc(r.name)}</span>`).join(" ") : `<span class="muted">No roles</span>`;
  const ovTab = `
    <div class="stats">
      ${stat("users", miLong(ms.account_age_seconds), "account age")}
      ${stat("users", ms.in_server ? miLong(ms.duration_seconds) : "—", "in this server", ms.in_server ? "" : "not in the server")}
      ${stat("cases", mod ? mod.cases_total : null, "cases", mod ? "" : "hidden at your staff level")}
      ${stat("warns", mod ? mod.warns.active : null, "active warnings", mod ? `${mod.warns.total} issued` : "")}
      ${stat("shield", mod ? mod.active.length : null, "active punishments")}
    </div>
    <section class="group"><h3>Identity &amp; membership</h3><div class="rows">${identity}</div></section>
    <section class="group"><h3>Roles</h3><div class="tablewrap" style="padding:16px 20px">${rolesHtml}${d.roles_note ? `<div class="muted" style="margin-top:10px;font-size:13px">${esc(d.roles_note)}</div>` : ""}</div></section>
    <section class="group"><h3>Recent timeline</h3>${miTimeline(d.timeline.slice(0, 8), d)}
      ${d.timeline.length > 8 ? `<p class="muted" style="margin:10px 4px 0"><button class="btn small ghost" data-tab="activity">See the full timeline</button></p>` : ""}</section>
    <section class="group"><h3>What this profile can't know</h3><div class="rows">
      <div class="listrow"><span class="muted">History from before this version started recording is not available: joins, leaves, role and nickname changes, voice activity and invite data exist only from the day tracking began.</span></div>
      <div class="listrow"><span class="muted">Role changes show no moderator because Discord doesn't tell the bot who made them.</span></div></div></section>`;

  /* ---- activity ---- */
  const c30 = d.activity.counts_30d;
  const roleChanges = (c30.role_add || 0) + (c30.role_remove || 0), voiceN = (c30.voice_join || 0) + (c30.voice_move || 0);
  const actTab = `
    <div class="stats">
      ${stat("users", voiceN, "voice sessions · 30 days")}
      ${stat("users", c30.nickname || 0, "nickname changes · 30 days")}
      ${stat("users", roleChanges, "role changes · 30 days")}
    </div>
    <section class="group"><h3>Timeline</h3>${miTimeline(d.timeline, d)}
      ${d.timeline_truncated ? `<p class="muted" style="margin:10px 4px 0">Showing the newest ${d.timeline.length} entries.</p>` : ""}</section>`;

  /* ---- moderation ---- */
  let modTab;
  if (!mod) modTab = `<div class="tablewrap">${empty("Hidden at your staff level", "Your staff level can't view cases.", "shield")}</div>`;
  else {
    const stt = (c) => c.voided ? `<span class="pill">Voided</span>` : (c.status ? `<span class="pill ${c.status === "active" ? "ban" : ""}">${esc(c.status)}</span>` : "");
    const cols = [
      ["Case", (c) => "#" + c.number, "mono"],
      ["Action", (c) => `<span class="pill ${esc(c.action)}">${esc(MOD_ACTION_EN[c.action] || c.action)}</span> ${stt(c)}`],
      ["Reason", (c) => `<div class="reason">${esc(c.reason || "—")}</div>`],
      ["Moderator", (c, x) => c.moderator_id ? who(x.users, c.moderator_id) : `<span class="unknown">Unknown / unavailable</span>`],
      ["Appeal", (c) => c.appeal ? `<span class="pill">${esc(c.appeal.status)}</span>` : `<span class="muted">—</span>`],
      ["Evidence", (c) => c.evidence_count == null ? `<span class="muted">hidden</span>` : (c.evidence_count ? `${c.evidence_count} file${c.evidence_count === 1 ? "" : "s"}` : `<span class="muted">none</span>`)],
      ["When", (c) => when(c.created_at), "nw"],
    ];
    modTab = `
      <div class="stats">
        ${stat("cases", mod.cases_total, "cases (not voided)")}
        ${stat("warns", mod.warns.active, "active warnings", `${mod.warns.expired} expired · ${mod.warns.total} issued`)}
        ${stat("shield", mod.active.length, "active bans / timeouts")}
      </div>
      ${mod.active.length ? `<section class="group"><h3>Active now</h3><div class="rows">${mod.active.map((c) => `<div class="listrow"><span><span class="pill ${esc(c.action)}">${esc(MOD_ACTION_EN[c.action] || c.action)}</span> case #${c.number}</span>
        <span class="muted">${c.ends_at ? "until " + esc(when(c.ends_at)) : "no end date"}</span></div>`).join("")}</div></section>` : ""}
      <section class="group"><h3>Case history</h3>${mod.cases.length ? dataTable(cols, mod.cases, d) : `<div class="tablewrap">${empty("No cases", "This member has no recorded moderation actions.", "cases")}</div>`}</section>`;
  }

  /* ---- messages ---- */
  const ml = d.message_log;
  const msgRows = ml && ml.recent.length ? dataTable([
    ["When", (m) => when(m.created_at), "nw"],
    ["Channel", (m) => esc(ml.channels && ml.channels[m.channel_id] ? "#" + ml.channels[m.channel_id] : "a channel")],
    ["Message", (m) => mmCell(m)],
    ["Status", (m) => mmStatus(m, d.users)]], ml.recent, d) : "";
  const msgTab = `<section class="group"><h3>Messages</h3>` + (!ml
    ? `<div class="tablewrap">${empty("Hidden at your staff level", "Your staff level can't read recorded messages.", "message")}</div>`
    : ml.total ? `${msgRows}<p class="muted" style="margin:10px 2px 0">Showing the latest ${ml.recent.length} of ${ml.total} recorded message${ml.total === 1 ? "" : "s"}. Kept for ${ml.retention_days} days unless saved as evidence. <a class="linklike" href="#/${S.gid}/mod-messages/${esc(d.member.id)}">Open in Message Manager</a></p>`
    : `<div class="tablewrap">${empty(ml.enabled ? "No messages recorded for this member" : "The message log is off", ml.enabled ? `Messages are recorded from the moment the log was switched on, for ${ml.retention_days} days.` : "Nothing is recorded in this server until an administrator turns the message log on (Message Manager).", "message")}</div>`)
    + (d.messages ? `<div class="rows" style="margin-top:14px"><div class="listrow"><span class="muted">The bot has noted ${d.messages.deleted} deleted and ${d.messages.edited} edited message event${d.messages.deleted + d.messages.edited === 1 ? "" : "s"} for this member (message IDs only).</span></div></div>` : "") + `</section>`;

  /* ---- invites ---- */
  let invTab;
  const latest = inv.latest, sum = inv.invited;
  const joinedVia = !inv.tracked
    ? `<div class="tablewrap">${empty("Not tracked", "The bot didn't see this member join, so there is no invite data (they joined before tracking started, or the bot couldn't read invites).", "users")}</div>`
    : `<div class="rows">${kv("Confidence", miConf(latest.confidence) + (latest.reason ? ` <span class="muted">${esc(latest.reason)}</span>` : ""))}
        ${kv("Invite code", latest.code ? `<span class="mono">${esc(latest.code)}</span>` : `<span class="muted">—</span>`)}
        ${kv("Invited by", latest.inviter_id ? miOpen(latest.inviter_id, who(d.users, latest.inviter_id)) : `<span class="muted">Not known</span>`)}
        ${latest.candidates.length ? kv("Possible codes", latest.candidates.map((c) => `<span class="mono">${esc(c)}</span>`).join(", ")) : ""}
        ${kv("Joined", esc(when(latest.joined_at)))}</div>`;
  const invitedRows = sum.recent.length ? dataTable([
    ["Member", (r) => miOpen(r.user_id, who(d.users, r.user_id))],
    ["Status", (r) => r.banned ? `<span class="pill ban">Banned</span>` : (r.in_server ? `<span class="pill unban">In server</span>` : `<span class="pill">Left</span>`)],
    ["Match", (r) => miConf(r.confidence)],
    ["Joined", (r) => when(r.joined_at), "nw"],
  ], sum.recent, d) : `<div class="tablewrap">${empty("Nobody attributed", "No member has been attributed to this person's invites.", "users")}</div>`;
  const codes = inv.codes_created.length ? dataTable([
    ["Code", (c) => `<span class="mono">${esc(c.code)}</span>`], ["Uses", (c) => `${c.uses}${c.max_uses ? " / " + c.max_uses : ""}`, "mono"],
    ["Created", (c) => c.created_at ? when(c.created_at) : "—", "nw"], ["State", (c) => c.deleted_at ? `<span class="pill">Gone ${esc(when(c.deleted_at))}</span>` : `<span class="pill unban">Active</span>`],
  ], inv.codes_created, d) : `<div class="tablewrap">${empty("No invites seen", "The bot has not seen this member create an invite.", "tickets")}</div>`;
  invTab = `<section class="group"><h3>How they joined</h3>${joinedVia}</section>
    ${inv.history.length > 1 ? `<section class="group"><h3>Join history</h3>${dataTable([["Joined", (h) => when(h.joined_at), "nw"], ["Code", (h) => h.code ? `<span class="mono">${esc(h.code)}</span>` : "—"],
      ["Invited by", (h) => h.inviter_id ? who(d.users, h.inviter_id) : "—"], ["Match", (h) => miConf(h.confidence)]], inv.history, d)}</section>` : ""}
    <section class="group"><h3>Members they invited</h3>
      <div class="stats">${stat("users", sum.total, "invited")}${stat("users", sum.remaining, "still in the server")}${stat("users", sum.left, "left")}${stat("blocked", sum.banned, "banned")}</div>
      ${sum.total ? `<p class="muted" style="margin:-18px 4px 14px;font-size:13px">${sum.exact} exact · ${sum.likely} likely. Attribution is inferred from invite counters, never certain.</p>` : ""}
      ${invitedRows}</section>
    <section class="group"><h3>Invites they created</h3>${codes}</section>`;

  /* ---- notes ---- */
  const notesTab = d.notes == null ? `<div class="tablewrap">${empty("Hidden at your staff level", "Your staff level can't read staff notes.", "note")}</div>`
    : `<section class="group"><h3>Staff notes</h3>${d.notes.length ? `<div class="rows">${d.notes.map((n) => `<div class="listrow" style="align-items:flex-start"><span>${who(d.users, n.author_id)}<div class="reason" style="margin-top:6px;max-width:none">${esc(n.content || "")}</div></span><span class="muted nw mono" style="font-size:13px">${esc(when(n.created_at))}</span></div>`).join("")}</div>`
      : `<div class="tablewrap">${empty("No notes", "Nobody has written a note about this member.", "note")}</div>`}
      <p class="muted" style="margin:10px 4px 0;font-size:13px">Add, edit or delete notes in <a class="linklike" href="#/${S.gid}/mod-notes/${esc(d.member.id)}">Staff Notes</a>.</p></section>`;
  const repTab = `<section class="group"><h3>Reports</h3><div class="tablewrap">${empty(`Reports arrive in phase ${nyet.reports}`, "There is no report system yet, so nothing is listed here.", "flag")}</div></section>`;

  const panels = { overview: ovTab, activity: actTab, moderation: modTab, messages: msgTab, invites: invTab, notes: notesTab, reports: repTab };
  const start = panels[tab] ? tab : "overview";
  main.innerHTML = head("Member Intelligence", "") + `
    <p style="margin:-6px 0 18px"><a class="btn small ghost" href="#/${S.gid}/mod-members">← Back to search</a></p>
    <div class="mi-head">
      ${m.avatar ? `<img class="avatar round mi-av" src="${esc(m.avatar)}" alt="">` : `<span class="avatar round mi-av">${esc((m.name || "?").slice(0, 1).toUpperCase())}</span>`}
      <div class="mi-id"><h2>${esc(m.name)}${m.bot ? ` <span class="pill">Bot</span>` : ""}</h2>
        <span class="muted mono">${esc(m.id)}</span>
        ${ms.in_server ? `<span class="pill unban">In server</span>` : `<span class="pill">Not in server</span>`}
        ${mod && mod.active.length ? `<span class="pill ban">Active punishment</span>` : ""}
        ${d.timed_out_until ? `<span class="pill timeout">Timed out</span>` : ""}
        <a class="btn small" href="#/${S.gid}/mod-actions/${esc(m.id)}">Take action</a></div></div>
    <div class="mi-tabs" role="tablist" aria-label="Member sections">${MI_TABS.map(([k, l]) =>
      `<button role="tab" id="mt-${k}" data-tab="${k}" aria-controls="mp-${k}" aria-selected="${k === start}" tabindex="${k === start ? 0 : -1}">${esc(l)}</button>`).join("")}</div>
    ${MI_TABS.map(([k]) => `<div role="tabpanel" id="mp-${k}" aria-labelledby="mt-${k}" ${k === start ? "" : "hidden"}>${panels[k]}</div>`).join("")}`;
  const show = (k) => {
    main.querySelectorAll("[role=tab]").forEach((b) => { const on = b.dataset.tab === k; b.setAttribute("aria-selected", String(on)); b.tabIndex = on ? 0 : -1; });
    main.querySelectorAll("[role=tabpanel]").forEach((p) => { p.hidden = p.id !== "mp-" + k; });
    history.replaceState(null, "", `#/${S.gid}/mod-members/${uid}/${k}`); S.lastHash = location.hash;
  };
  main.addEventListener("click", (e) => {
    const t = e.target.closest("[data-tab]"); if (t) { show(t.dataset.tab); return; }
    const o = e.target.closest("[data-open]"); if (o) location.hash = `#/${S.gid}/mod-members/${o.dataset.open}`;
  });
  main.querySelector("[role=tablist]").addEventListener("keydown", (e) => {
    const tabs = [...main.querySelectorAll("[role=tab]")], i = tabs.indexOf(document.activeElement);
    if (i < 0 || !["ArrowRight", "ArrowLeft"].includes(e.key)) return;
    const n = tabs[(i + (e.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length]; n.focus(); show(n.dataset.tab);
  });
  countUp(main);
}


/* ===================================================================
   Moderation Actions (phase 3a). The browser only sends {action, targets, params, reason, dm}.
   Every rule (tier, bulk, hierarchy, bot permissions, state) is enforced by the server again at execute time;
   "Preview" is a dry run that writes nothing, and the run button only appears after a preview of the current form.
   =================================================================== */
PAGES["mod-actions"] = async (main) => {
  let cat;
  try { cat = await G("/mod/actions"); }
  catch (e) {
    main.innerHTML = head("Moderation Actions", "") + `<div class="tablewrap">${empty("Not available at your staff level", e.message, "shield")}</div>`;
    return;
  }
  const bykey = Object.fromEntries(cat.actions.map((a) => [a.key, a]));
  const groups = [...new Set(cat.actions.map((a) => a.group))];
  const preset = (location.hash.match(/mod-actions\/(\d{1,20})/) || [])[1];
  /* Link from Roles (5C-link): #/<guild>/mod-actions?action=role_add|role_remove&role=<id> only PRE-FILLS the form; nothing is sent until the usual Preview + confirm. */
  const hq = new URLSearchParams(location.hash.split("?")[1] || "");
  const presetAction = ["role_add", "role_remove"].includes(hq.get("action")) && bykey[hq.get("action")] ? hq.get("action") : null;
  const presetRole = /^\d{1,20}$/.test(hq.get("role") || "") ? hq.get("role") : null;
  const st = { targets: [], ctx: null, plan: null, busy: false };
  const opt = (v, l) => `<option value="${esc(v)}">${esc(l)}</option>`;
  main.innerHTML = head("Moderation Actions", "Warn, time out, remove or restrict members. Preview first: nothing happens until you confirm.") + `
    <div class="ma-banner muted" ${Object.values(cat.bot_perms).every(Boolean) ? "hidden" : ""}>The bot is missing some Discord permissions in this server, so some actions will be refused: ${esc(Object.entries(cat.bot_perms).filter(([, v]) => !v).map(([k]) => k.replace(/_/g, " ")).join(", "))}.</div>
    <form class="ma-form" id="maf" autocomplete="off" novalidate>
      <label class="fld"><span>Action</span><select name="action" aria-label="Action">${groups.map((g) => `<optgroup label="${esc(g)}">${cat.actions.filter((a) => a.group === g).map((a) => opt(a.key, a.label)).join("")}</optgroup>`).join("")}</select>
        <small class="muted" id="ma-help"></small></label>
      <div class="fld"><span>Members</span>
        <div class="ma-chips" id="ma-chips" aria-live="polite"></div>
        <input type="search" id="ma-q" placeholder="Search by name or paste a user ID, then press Enter" aria-label="Find a member to add">
        <div class="ma-pick" id="ma-pick" hidden role="listbox" aria-label="Matching members"></div>
        <small class="muted" id="ma-bulk"></small></div>
      <div class="row2" id="ma-extra"></div>
      <label class="fld"><span id="ma-rl">Reason</span><textarea name="reason" rows="3" maxlength="500" placeholder="Saved in the case and the audit log"></textarea></label>
      <label class="ma-check"><input type="checkbox" name="dm" ${cat.dm_default ? "checked" : ""}><span>Send the member a DM about this
        <small class="muted" style="display:block">Starts from the server's setting. A member who has left, or has DMs closed, can't be messaged.</small></span></label>
      <div class="ma-btns"><button type="button" class="btn" id="ma-prev">Preview</button></div>
    </form>
    <section id="ma-out" class="group" hidden></section>`;
  const f = main.querySelector("#maf"), out = main.querySelector("#ma-out"), chips = main.querySelector("#ma-chips");
  const spec = () => bykey[f.action.value];

  const renderExtra = () => {
    const s = spec(); let h = "";
    if (s.duration !== "none") h += `<label class="fld"><span>Duration ${s.duration === "optional" ? "(optional)" : ""}</span><input type="text" name="duration" placeholder="30m, 12h, 7d" maxlength="12"><small class="muted">${s.key === "timeout" ? "Up to 28 days." : "Up to 365 days."}</small></label>`;
    if (s.params.includes("delete_hours")) h += `<label class="fld"><span>Delete their messages from the last</span><select name="delete_hours">${[[0, "Don't delete any"], [1, "1 hour"], [24, "24 hours"], [72, "3 days"], [168, "7 days"]].map(([v, l]) => opt(v, l)).join("")}</select></label>`;
    if (s.params.includes("role")) h += `<label class="fld"><span>Role</span><select name="role">${cat.roles.length ? cat.roles.map((r) => opt(r.id, r.name)).join("") : opt("", "No role the bot can manage")}</select></label>`;
    if (s.params.includes("nickname")) h += `<label class="fld"><span>New nickname</span><input type="text" name="nickname" maxlength="32"></label>`;
    if (s.params.includes("warn_id")) h += `<label class="fld"><span>Warning to remove</span><select name="warn_id" id="ma-warns">${opt("", st.targets.length === 1 ? "Loading…" : "Pick exactly one member first")}</select></label>`;
    main.querySelector("#ma-extra").innerHTML = h;
    main.querySelector("#ma-help").textContent = s.help + (s.key.startsWith("quarantine") && !cat.quarantine_role ? " No quarantine role is set for this server yet." : "");
    main.querySelector("#ma-rl").textContent = s.reason === "required" ? "Reason (required)" : "Reason (optional)";
    main.querySelector("#ma-bulk").textContent = s.bulk ? (cat.bulk ? `Up to ${cat.max_targets} members at a time; you'll see every one in the preview.` : "Your staff level can act on one member at a time.") : "This action works on one member at a time.";
    if (s.params.includes("warn_id")) loadWarns();
  };
  const invalidate = () => { st.plan = null; out.hidden = true; out.innerHTML = ""; };
  const renderChips = () => {
    chips.innerHTML = st.targets.map((t) => `<span class="ma-chip">${esc(t.name)} <span class="muted mono">${esc(t.id)}</span><button type="button" data-rm="${esc(t.id)}" aria-label="Remove ${esc(t.name)}">×</button></span>`).join("")
      || `<span class="muted">No member selected yet.</span>`;
  };
  async function loadWarns() {
    const sel = main.querySelector("#ma-warns"); if (!sel) return;
    if (st.targets.length !== 1) { sel.innerHTML = opt("", "Pick exactly one member first"); return; }
    try {
      const c = await G(`/mod/actions/context?user=${encodeURIComponent(st.targets[0].id)}`);
      sel.innerHTML = c.warnings.length ? c.warnings.map((w) => opt(w.id, `#${w.id} · ${when(w.created_at)} · ${(w.reason || "").slice(0, 60)}`)).join("") : opt("", "This member has no active warnings");
    } catch (e) { sel.innerHTML = opt("", e.message); }
  }
  const addTarget = (id, name) => {
    if (st.targets.some((t) => t.id === id)) return;
    if (st.targets.length >= cat.max_targets) { toast(`At most ${cat.max_targets} members at a time.`, true); return; }
    if (st.targets.length >= 1 && (!cat.bulk || !spec().bulk)) { toast(spec().bulk ? "Your staff level can act on one member at a time." : "This action works on one member at a time.", true); return; }
    st.targets.push({ id, name: name || id }); renderChips(); invalidate(); loadWarns();
  };
  chips.addEventListener("click", (e) => { const b = e.target.closest("[data-rm]"); if (!b) return; st.targets = st.targets.filter((t) => t.id !== b.dataset.rm); renderChips(); invalidate(); loadWarns(); });

  const q = main.querySelector("#ma-q"), pick = main.querySelector("#ma-pick"); let timer = 0, seq = 0;
  const search = async () => {
    const text = q.value.trim(); const my = ++seq;
    if (text.length < 2) { pick.hidden = true; return; }
    try {
      const d = await G(`/mod/members?q=${encodeURIComponent(text)}`); if (my !== seq) return;
      pick.innerHTML = d.items.length ? d.items.slice(0, 8).map((m) => `<button type="button" role="option" data-add="${esc(m.id)}" data-name="${esc(m.name)}"><span>${esc(m.name)}</span><span class="muted mono">${esc(m.id)}</span><span class="pill">${m.in_server ? "In server" : "Not in server"}</span></button>`).join("")
        : `<div class="muted" style="padding:12px 14px">No match. To act on someone who left, paste their user ID and press Enter.</div>`;
      pick.hidden = false;
    } catch (e) { pick.innerHTML = `<div class="muted" style="padding:12px 14px">${esc(e.message)}</div>`; pick.hidden = false; }
  };
  q.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(search, 250); });
  q.addEventListener("keydown", (e) => { if (e.key !== "Enter") return; e.preventDefault(); const v = q.value.trim(); if (/^\d{15,20}$/.test(v)) { addTarget(v, null); q.value = ""; pick.hidden = true; } else search(); });
  pick.addEventListener("click", (e) => { const b = e.target.closest("[data-add]"); if (!b) return; addTarget(b.dataset.add, b.dataset.name); q.value = ""; pick.hidden = true; q.focus(); });

  f.action.addEventListener("change", () => { if (!spec().bulk && st.targets.length > 1) st.targets = st.targets.slice(0, 1); renderChips(); renderExtra(); invalidate(); });
  f.addEventListener("input", (e) => { if (e.target.id !== "ma-q") invalidate(); });
  f.addEventListener("change", (e) => { if (e.target.id !== "ma-q") invalidate(); });

  const payload = () => {
    const s = spec(), params = {};
    for (const n of s.params) params[n] = f.elements[n] ? f.elements[n].value : "";
    if (s.duration !== "none" && f.elements.duration) params.duration = f.elements.duration.value;
    return { action: s.key, targets: st.targets.map((t) => t.id), params, reason: f.reason.value, dm: f.dm.checked };
  };

  async function preview() {
    if (st.busy) return;
    if (!st.targets.length) { toast("Pick at least one member.", true); return; }
    st.busy = true; const btn = main.querySelector("#ma-prev"); btn.disabled = true;
    try {
      const plan = await send("POST", "/mod/actions/preview", payload());
      if (!plan.ok) { out.hidden = false; out.innerHTML = `<h3>Can't preview</h3><div class="tablewrap">${empty("Check the form", plan.error, "warns")}</div>`; st.plan = null; return; }
      st.plan = plan; out.hidden = false;
      const rows = dataTable([["Member", (t) => `<span class="who">${esc(t.name)}</span> <span class="muted mono">${esc(t.user_id)}</span>`],
        ["Result", (t) => t.ok ? `<span class="pill unban">Will apply</span>` : `<span class="pill">Will skip</span>`],
        ["Details", (t) => esc(t.ok ? t.summary : t.problem)]], plan.targets, {});
      out.innerHTML = `<h3>Preview · ${esc(plan.label)}</h3>${rows}
        <p class="muted" style="margin:12px 4px">${plan.eligible} will apply · ${plan.skipped} will be skipped. Nothing has happened yet.</p>
        ${plan.eligible ? `<div class="ma-btns"><button type="button" class="btn ${plan.danger ? "solid-danger" : "primary"}" id="ma-run">${esc(plan.label)}${plan.eligible > 1 ? ` · ${plan.eligible} members` : ""}</button></div>` : ""}`;
      const run = out.querySelector("#ma-run"); if (run) run.addEventListener("click", execute);
    } catch (e) { toast(e.message, true); } finally { st.busy = false; btn.disabled = false; }
  }
  async function execute() {
    const plan = st.plan; if (!plan || st.busy) return;
    const names = plan.targets.filter((t) => t.ok).map((t) => t.name);
    const ok = await confirmDialog({ title: `${plan.label}: ${plan.eligible === 1 ? names[0] : plan.eligible + " members"}?`,
      text: plan.eligible === 1 ? "This takes effect immediately and is recorded in the moderator audit log." : `This takes effect immediately for: ${names.slice(0, 8).join(", ")}${names.length > 8 ? ` and ${names.length - 8} more` : ""}. It is recorded in the moderator audit log.`,
      confirmLabel: plan.label, danger: plan.danger });
    if (!ok) return;
    st.busy = true; const run = out.querySelector("#ma-run"); if (run) run.disabled = true;
    try {
      const res = await send("POST", "/mod/actions/execute", { ...payload(), confirm: true, confirm_count: plan.eligible });
      st.plan = null;
      const rows = dataTable([["Member", (r) => `<span class="who">${esc(r.name)}</span> <span class="muted mono">${esc(r.user_id)}</span>`],
        ["Result", (r) => r.applied ? `<span class="pill unban">Applied</span>` : (r.problem ? `<span class="pill">Skipped</span>` : `<span class="pill ban">Failed</span>`)],
        ["Details", (r) => esc(r.message || r.problem || "") + (r.warnings || []).map((w) => `<div class="muted">${esc(w)}</div>`).join("")]], res.results, {});
      out.innerHTML = `<h3>Result</h3>${rows}<p class="muted" style="margin:12px 4px">${res.summary.applied} applied · ${res.summary.failed} failed · ${res.summary.skipped} skipped.</p>`;
      toast(res.ok ? "Done." : "Finished with some failures.", !res.ok);
    } catch (e) {
      toast(e.message, true);
      out.innerHTML = `<h3>Not executed</h3><div class="tablewrap">${empty("Nothing was done", e.message, "warns")}</div>`;
    } finally { st.busy = false; }
  }
  main.querySelector("#ma-prev").addEventListener("click", preview);
  f.addEventListener("submit", (e) => { e.preventDefault(); preview(); });
  if (presetAction) f.action.value = presetAction;
  renderChips(); renderExtra();
  if (presetAction && presetRole) {
    const rs = f.elements.role;
    if (rs && [...rs.options].some((o) => o.value === presetRole)) rs.value = presetRole;
    else toast("The bot can't manage that role, so it can't be picked here.", true);
  }
  if (preset) { try { const c = await G(`/mod/actions/context?user=${preset}`); addTarget(preset, c.member.name); } catch (e) { toast(e.message, true); } }
  /* Link from Member Intelligence (4E): ?ids=a,b,c only PRE-FILLS the member list. The server checks every id again at Preview and at Execute. */
  const ids = [...new Set((hq.get("ids") || "").split(",").filter((x) => /^\d{15,20}$/.test(x)))].slice(0, cat.max_targets);
  if (ids.length) {
    let names = {}; try { names = JSON.parse(sessionStorage.getItem("zyn-bulk-names") || "{}") || {}; } catch (_) { /* optional */ }
    if (ids.length > 1 && !(cat.bulk && spec().bulk)) toast(cat.bulk ? "The chosen action works on one member at a time: pick a bulk action, then add the members again." : "Your staff level can act on one member at a time.", true);
    else for (const id of ids) addTarget(id, typeof names[id] === "string" ? names[id] : null);
  }
};

/* ===================================================================
   Phase 3b: Cases v2 (detail page + export) and Warnings v2 (+ escalation / expiry settings)
   The Cases list itself stays in app.js (PAGES.cases); here it is wrapped so `#/<guild>/cases/<n>` shows one case.
   Every button is shown only if /mod/me says the tier has the capability; the server checks again on every call.
   =================================================================== */
const CASE_STATUS_EN = { active: "Active", expired: "Expired", reverted: "Reverted", ended: "Ended" };
const APPEAL_EN = { pending: "Pending", accepted: "Accepted", denied: "Denied", approved: "Accepted", rejected: "Denied", cancelled: "Cancelled" };
const AUDIT_EN = { edit: "Reason edited", void: "Voided", restore: "Restored" };
const bytes = (n) => (n < 1024 ? `${n} B` : n < 1048576 ? `${(n / 1024).toFixed(1)} KB` : `${(n / 1048576).toFixed(1)} MB`);

const casesListPage = PAGES.cases;
PAGES.cases = async (main) => {
  const m = location.hash.match(/\/cases\/(\d{1,10})(?:[/?#]|$)/);
  if (m) return caseDetail(main, Number(m[1]));
  casesListPage(main);
  let caps = [];
  try { caps = (await G("/mod/me")).caps || []; } catch (_) { /* export stays hidden */ }
  const box = main.querySelector("#exp");
  if (!box || !caps.includes("cases.export")) return;
  box.hidden = false;
  box.title = "The export uses the search text, member ID, action and From date filters. Other filters are not applied.";
  box.addEventListener("click", guard(async (e) => {
    const fmt = e.target.closest("[data-export]")?.dataset.export;
    if (!fmt) return;
    const v = (n) => (main.querySelector(`#tb [name="${n}"]`)?.value || "").trim();
    const qs = new URLSearchParams({ format: fmt, state: "all" });
    if (v("q")) qs.set("q", v("q"));
    if (v("action")) qs.set("action", v("action"));
    if (/^\d{1,19}$/.test(v("member"))) qs.set("user", v("member"));
    if (v("from")) { const days = Math.ceil((Date.now() - new Date(v("from") + "T00:00:00").getTime()) / 86400000); if (days > 0) qs.set("days", Math.min(days, 3650)); }
    const res = await fetch(`/api/guilds/${S.gid}/mod/cases/export?${qs}`, { credentials: "same-origin", headers: { "X-Requested-With": "zyn-dashboard" } });
    if (!res.ok) { let msg = `Export failed (${res.status})`; try { msg = (await res.json()).error || msg; } catch (_) { /* keep */ } throw new Error(msg); }
    const url = URL.createObjectURL(await res.blob());
    const a = document.createElement("a"); a.href = url; a.download = `cases-${S.gid}.${fmt}`; document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 4000);
    toast(res.headers.get("X-Export-Truncated") ? "Exported the newest 5,000 cases (there are more)" : "Export downloaded");
  }));
};

async function caseDetail(main, n) {
  const back = `<p><a class="linklike" href="#/${S.gid}/cases">← All cases</a></p>`;
  let d;
  try { d = await G(`/mod/cases/${n}`); if (!d || !d.case) throw new Error("That case doesn't exist."); } catch (e) {
    if (e.message === "Signed out") throw e;
    main.innerHTML = head(`Case #${n}`, "") + back + `<div class="tablewrap">${empty("Can't show this case", e.message, "cases")}</div>`;
    return;
  }
  const c = d.case, can = d.can, U = d.users || {};
  const kv = (k, v) => `<div class="listrow"><span class="muted" style="flex:0 0 170px">${esc(k)}</span><span style="flex:1;min-width:0;overflow-wrap:anywhere">${v}</span></div>`;
  const person = (id, fallback) => id ? `<a class="linklike" href="#/${S.gid}/mod-members/${esc(id)}">${who(U, id)}</a>` : `<span class="unknown">${esc(fallback || "Unknown / unavailable")}</span>`;
  const dur = c.duration ? span(c.duration) : "—";
  const ap = d.appeal ? `<span class="pill">${esc(APPEAL_EN[d.appeal.status] || d.appeal.status)}</span> <span class="muted">filed ${esc(when(d.appeal.created_at))}${d.appeal.reviewed_at ? ` · reviewed ${esc(when(d.appeal.reviewed_at))}` : ""}</span>` : `<span class="muted">No appeal</span>`;
  const buttons = [
    can["cases.edit"] && !c.voided ? `<button class="btn small" data-do="edit">Edit reason</button>` : "",
    can["cases.void"] && !c.voided ? `<button class="btn small danger" data-do="void">Void case</button>` : "",
    can["cases.void"] && c.voided ? `<button class="btn small" data-do="restore">Restore case</button>` : "",
    can["actions.low"] ? `<a class="btn small ghost" href="#/${S.gid}/mod-actions/${esc(c.user_id)}">Take action on this member</a>` : "",
  ].join("");
  const noteRows = d.notes.length ? d.notes.map((x) => `<div class="listrow"><span style="flex:1;min-width:0;overflow-wrap:anywhere;white-space:pre-wrap">${esc(x.content)}</span>
      <span class="muted nowrap">${esc(x.author_name || (U[x.author_id] || {}).name || x.author_id)} · ${esc(when(x.created_at))}</span></div>`).join("")
    : `<div class="listrow"><span class="muted">No notes on this case yet.</span></div>`;
  const evRows = d.evidence === null ? `<div class="listrow"><span class="muted">Hidden at your staff level.</span></div>`
    : d.evidence.length ? d.evidence.map((x) => `<div class="listrow"><a href="/api/guilds/${esc(S.gid)}/mod/cases/${n}/evidence/${x.id}" download>${esc(x.filename)}</a>
        <span class="muted">${esc(bytes(x.size))}${x.note ? ` · ${esc(x.note)}` : ""} · added ${esc(when(x.added_at))}</span></div>`).join("")
    : `<div class="listrow"><span class="muted">No evidence attached. Add it with the evidence command in Discord.</span></div>`;
  const relRows = d.related.length ? d.related.map((r) => `<div class="listrow"><a class="linklike mono" href="#/${S.gid}/cases/${r.number}">#${r.number}</a>
      <span class="pill ${esc(r.action)}">${esc(ACTION_EN[r.action] || r.action)}</span>${r.voided_at ? `<span class="pill">Voided</span>` : ""}
      <span style="flex:1;min-width:0;overflow-wrap:anywhere" class="muted">${esc(r.reason || "No reason given")}</span><span class="muted nowrap">${esc(when(r.created_at))}</span></div>`).join("")
    : `<div class="listrow"><span class="muted">No other cases for this member.</span></div>`;
  const val = (x) => (x == null || x === "" ? "—" : esc(String(x).slice(0, 300)));
  const auditRows = d.audit.length ? d.audit.map((a) => `<div class="listrow"><span><b>${esc(AUDIT_EN[a.action] || a.action)}</b> by ${esc((U[a.actor_id] || {}).name || a.actor_id)}
      ${a.action === "edit" ? `<span class="muted"> — from “${val(a.old_value)}” to “${val(a.new_value)}”</span>` : a.new_value ? `<span class="muted"> — ${val(a.new_value)}</span>` : ""}</span>
      <span class="muted nowrap">${esc(when(a.created_at))}</span></div>`).join("")
    : `<div class="listrow"><span class="muted">This case has never been changed.</span></div>`;
  main.innerHTML = head(`Case #${n}`, "Everything recorded about this case.") + back + `
    <section class="group"><h3>Summary ${c.voided ? `<span class="pill">Voided</span>` : ""}</h3>
      <div class="rows">
        ${kv("Action", `<span class="pill ${esc(c.action)}">${esc(ACTION_EN[c.action] || c.action)}</span>${c.status ? ` <span class="muted">${esc(CASE_STATUS_EN[c.status] || c.status)}</span>` : ""}`)}
        ${kv("Member", person(c.user_id, c.target_name))}
        ${kv("Moderator", person(c.moderator_id, null))}
        ${kv("Reason", `<span style="white-space:pre-wrap">${esc(c.reason || "No reason given")}</span>${c.edited_at ? ` <span class="muted">(edited ${esc(when(c.edited_at))})</span>` : ""}`)}
        ${kv("Duration", esc(dur))}${c.ends_at ? kv("Ends", esc(when(c.ends_at))) : ""}
        ${kv("Created", esc(when(c.created_at)))}${c.source ? kv("Source", esc(c.source)) : ""}
        ${kv("Appeal", ap)}
        ${c.voided ? kv("Voided", `${esc(when(c.voided_at))} by ${esc((U[c.voided_by] || {}).name || c.voided_by || "unknown")} — ${esc(c.void_reason || "no reason")}<br><span class="muted">Voiding is administrative: the punishment itself was not undone.</span>`) : ""}
      </div>
      ${buttons ? `<div class="addrow" id="case-actions">${buttons}</div>` : ""}
    </section>
    <section class="group"><h3>Staff notes on this case</h3><div class="rows" id="case-notes">${noteRows}</div>
      ${can["cases.edit"] ? `<div class="addrow"><textarea id="case-note" rows="2" maxlength="${d.max_note}" placeholder="Add a note (can't be edited or deleted afterwards)" aria-label="New note" style="flex:1;min-height:60px"></textarea><button class="btn primary" id="case-note-add">Add note</button></div>` : ""}
    </section>
    <section class="group"><h3>Evidence</h3><div class="rows">${evRows}</div></section>
    <section class="group"><h3>Other cases for this member</h3><div class="rows">${relRows}</div></section>
    <section class="group"><h3>Change history</h3><div class="rows">${auditRows}</div></section>`;
  let busy = false;
  const run = guard(async (fn) => { if (busy) return; busy = true; try { await fn(); } finally { busy = false; } });
  main.addEventListener("click", (e) => run(async () => {
    const act = e.target.closest("[data-do]")?.dataset.do;
    if (act === "edit" || act === "void") {
      const ans = await confirmDialog({
        title: act === "edit" ? `Edit the reason of case #${n}?` : `Void case #${n}?`,
        text: act === "edit" ? "Only the reason changes. The old reason is kept in the change history." : "The case stays on record but is marked voided. The punishment itself is NOT undone.",
        confirmLabel: act === "edit" ? "Save reason" : "Void case", danger: act === "void",
        reason: { label: act === "edit" ? "New reason" : "Reason for voiding", placeholder: "", max: act === "edit" ? d.max_reason : d.max_void_reason } });
      if (!ans) return;
      const out = await send("POST", `/mod/cases/${n}/${act}`, { reason: ans.reason });
      toast(out.message); route();
    } else if (act === "restore") {
      if (!(await confirmDialog({ title: `Restore case #${n}?`, text: "The case will count as a normal case again.", confirmLabel: "Restore" }))) return;
      const out = await send("POST", `/mod/cases/${n}/restore`, {});
      toast(out.message); route();
    } else if (e.target.id === "case-note-add") {
      const box = main.querySelector("#case-note");
      const out = await send("POST", `/mod/cases/${n}/notes`, { content: box.value });
      toast(out.message); route();
    }
  }));
}

PAGES.warns = async (main) => {
  main.innerHTML = head("Warnings", "Every warning, with when it expires. Removing one needs a reason and is recorded in the audit log.");
  const caps = (await G("/mod/me")).caps || [];
  const canRemove = caps.includes("warnings.remove");
  const panel = document.createElement("div");
  main.append(panel);
  const t = pagedTable(main, {
    url: "/mod/warnings", emptyTitle: "No warnings", emptyText: "Nothing matches these filters.", emptyIcon: "warns",
    toolbar: `<select name="state" aria-label="Filter by state"><option value="active">Active</option><option value="expired">Expired</option><option value="all">All</option></select>
      ${searchField("user", "Member user ID", "Filter by member user ID")}${searchField("moderator", "Moderator user ID", "Filter by moderator user ID")}`,
    cols: [
      ["Member", (r, d) => `<a class="linklike" href="#/${S.gid}/mod-members/${esc(r.user_id)}">${who(d.users, r.user_id)}</a>`],
      ["Moderator", (r, d) => who(d.users, r.moderator_id)],
      ["Reason", (r) => `<div class="reason">${esc(r.reason || "No reason given")}</div>`],
      ["Issued", (r) => when(r.created_at), "nw"],
      ["Expiry", (r) => r.expired_at ? `<span class="pill">Expired</span> <span class="cellsub">${esc(when(r.expired_at))}</span>` : r.expires_at ? esc(`Expires ${when(r.expires_at)}`) : `<span class="muted">Never</span>`, "nw"],
      ["", (r) => canRemove ? `<button class="btn small danger" data-w="${r.id}">Remove</button>` : "", "num"]],
    onClick: guard(async (e) => {
      const id = e.target.dataset.w;
      if (!id) return;
      const ans = await confirmDialog({ title: "Remove this warning?", text: "It is taken off the member's record and escalation is re-armed. This can't be undone, but the removal and its reason stay in the audit log.",
        confirmLabel: "Remove warning", danger: true, reason: { label: "Reason (required)", placeholder: "Why is this warning being removed?", max: 500 } });
      if (!ans) return;
      const out = await send("DELETE", `/mod/warnings/${id}`, { reason: ans.reason });
      toast(out.message); t.reload();
    }),
  });
  escalationPanel(panel);
}

async function escalationPanel(el) {
  let s;
  const draw = () => {
    const lim = s.limits, can = s.can_edit, ex = s.expiry;
    const dis = can ? "" : "disabled";
    el.innerHTML = `<section class="group"><h3>Automatic escalation and warning expiry</h3>
      <div class="rows">
        <div class="listrow"><span><b>Automatic escalation</b><br><span class="muted">When a member's active warnings reach a threshold, the bot applies that punishment.</span></span>
          <label class="switch"><input type="checkbox" role="switch" id="esc-on" ${s.enabled ? "checked" : ""} ${dis} aria-label="Automatic escalation"><i></i></label></div>
        ${s.rules.length ? s.rules.map((r) => `<div class="listrow"><span><b class="mono">${r.threshold}</b> active warnings → ${esc(r.description)}</span>${can ? `<button class="btn small danger" data-rm="${r.threshold}">Remove</button>` : ""}</div>`).join("")
          : `<div class="listrow"><span class="muted">No thresholds set. Add one below.</span></div>`}
        ${can ? `<div class="addrow"><input type="number" id="esc-th" min="1" max="${lim.max_threshold}" placeholder="Warnings" style="max-width:120px" aria-label="Warning threshold">
          <select id="esc-act" aria-label="Punishment">${lim.actions.map((a) => `<option value="${esc(a)}">${esc(MOD_ACTION_EN[a] || a)}</option>`).join("")}</select>
          <input type="text" id="esc-dur" placeholder="Duration, e.g. 1h or 7d" aria-label="Duration" style="max-width:190px"><button class="btn primary" id="esc-add">Add / update threshold</button></div>` : `<div class="listrow"><span class="muted">Only admins can change these settings.</span></div>`}
        <div class="listrow"><span><b>Warning expiry</b><br><span class="muted">${ex.days ? `Warnings expire after ${ex.days} day(s).${ex.pending ? ` ${ex.pending} will expire at the next sweep.` : ""}` : "Warnings never expire."}</span></span></div>
        ${can ? `<div class="addrow"><input type="number" id="exp-days" min="0" max="${lim.max_expiry_days}" value="${ex.days}" style="max-width:120px" aria-label="Days until warnings expire (0 = never)">
          <label><input type="checkbox" id="exp-notify" ${ex.notify ? "checked" : ""}> Log expiries</label><button class="btn primary" id="exp-save">Save expiry</button></div>` : ""}
      </div>
      <p class="muted" style="margin:10px 2px 0">To warn or punish a member now, use <a class="linklike" href="#/${S.gid}/mod-actions">Moderation Actions</a>.</p></section>`;
  };
  try { s = await G("/mod/escalation"); } catch (e) { el.innerHTML = ""; return; }
  draw();
  let busy = false;
  const put = async (body) => { if (busy) return; busy = true; try { const out = await send("PUT", "/mod/escalation", body); toast(out.message); s = out; } catch (e) { if (e.message !== "Signed out") toast(e.message, true); } finally { busy = false; try { draw(); } catch (_) { /* noop */ } } };
  el.addEventListener("change", (e) => { if (e.target.id === "esc-on") { const on = e.target.checked; put({ op: "enable", enabled: on }); } });
  el.addEventListener("click", (e) => {
    const g = (id) => el.querySelector(id);
    if (e.target.dataset.rm) put({ op: "remove_rule", threshold: Number(e.target.dataset.rm) });
    else if (e.target.id === "esc-add") put({ op: "add_rule", threshold: parseInt(g("#esc-th").value, 10), action: g("#esc-act").value, duration: g("#esc-dur").value.trim() || null });
    else if (e.target.id === "exp-save") put({ op: "expiry", days: parseInt(g("#exp-days").value, 10), notify: g("#exp-notify").checked });
  });
}


/* ===================================================================
   Message Manager (phase 4). Data: /mod/messages (+ settings, preview, delete, preserve, release, clear).
   Only messages the bot recorded while the opt-in log was ON can be listed. Everything is escaped; message
   text is shown as text, never as HTML. Deleting always saves the text as evidence first (server side).
   =================================================================== */
const MM_STATES = [["all", "All messages"], ["deleted", "Deleted"], ["staff_deleted", "Deleted by staff"], ["edited", "Edited"], ["preserved", "Saved as evidence"]];

function mmCell(m) {
  const names = (m.attachments || []).map((a) => a.name).join(", ");
  return `<div class="mm-text">${m.content ? esc(m.content) : `<span class="muted">(no text)</span>`}</div>
    ${m.original ? `<details class="mm-orig"><summary>Original version</summary><div class="mm-text">${esc(m.original)}</div></details>` : ""}
    ${names ? `<div class="cellsub">Attachments: ${esc(names)} (the files themselves are not stored)</div>` : ""}`;
}
function mmStatus(m, users) {
  const out = [];
  if (m.deleted_at) out.push(`<span class="pill ban" title="${esc(when(m.deleted_at))}">${m.deleted_by ? "Deleted by staff" : "Deleted"}</span>${m.deleted_by ? ` <span class="cellsub">${who(users, m.deleted_by)}</span>` : ""}`);
  if (m.edited_at) out.push(`<span class="pill warn" title="${esc(when(m.edited_at))}">Edited</span>`);
  if (m.preserved) out.push(`<span class="pill unban" title="${esc(m.reason || "Saved as evidence")}">Evidence</span>${m.case_number ? ` <a class="linklike" href="#/${S.gid}/cases/${m.case_number}">case #${m.case_number}</a>` : ""}`);
  else if (m.case_number) out.push(`<a class="linklike" href="#/${S.gid}/cases/${m.case_number}">case #${m.case_number}</a>`);
  return out.join("<br>") || `<span class="muted">—</span>`;
}

/* Modal with a required reason and an optional case number. Resolves {reason, case_number} or null. */
function mmDialog({ title, text, lines = [], confirmLabel, danger = false, reasonLabel = "Reason", reasonRequired = true, withCase = true }) {
  return new Promise((resolve) => {
    const prev = document.activeElement;
    const el = document.createElement("div");
    el.className = "modal";
    el.innerHTML = `<div class="dialog" role="dialog" aria-modal="true" aria-labelledby="dlg-t" style="max-width:520px">
      <div class="chipicon">${ico(danger ? "warns" : "shield")}</div><h3 id="dlg-t">${esc(title)}</h3><p>${esc(text)}</p>
      ${lines.length ? `<div class="rows mm-lines">${lines.map((l) => `<div class="listrow"><span>${l}</span></div>`).join("")}</div>` : ""}
      <label class="field"><span>${esc(reasonLabel)}${reasonRequired ? " (required)" : " (optional)"}</span><textarea id="mm-r" rows="3" maxlength="500"></textarea></label>
      ${withCase ? `<label class="field"><span>Link to a case (optional)</span><input id="mm-c" type="text" inputmode="numeric" placeholder="Case number, e.g. 42" maxlength="10"></label>` : ""}
      <p id="mm-err" class="muted" role="alert" style="color:var(--danger);margin:8px 0 0" hidden></p>
      <div class="dialog-actions"><button class="btn ghost" data-r="0">Cancel</button><button class="btn ${danger ? "solid-danger" : "primary"}" data-r="1">${esc(confirmLabel)}</button></div></div>`;
    const done = (v) => { document.removeEventListener("keydown", onKey, true); el.remove(); if (prev && prev.focus) prev.focus(); resolve(v); };
    const onKey = (e) => {
      if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); done(null); }
      if (e.key === "Tab") {
        const b = [...el.querySelectorAll("button, textarea, input")]; const i = b.indexOf(document.activeElement);
        e.preventDefault(); b[(i + (e.shiftKey ? -1 : 1) + b.length) % b.length].focus();
      }
    };
    el.addEventListener("click", (e) => {
      if (e.target === el) return done(null);
      const b = e.target.closest("[data-r]");
      if (!b) return;
      if (b.dataset.r === "0") return done(null);
      const reason = el.querySelector("#mm-r").value.trim();
      const cv = withCase ? el.querySelector("#mm-c").value.trim() : "";
      const err = el.querySelector("#mm-err");
      const bad = reasonRequired && !reason ? "Please give a reason." : cv && !/^\d{1,10}$/.test(cv) ? "The case number must be a number." : "";
      if (bad) { err.textContent = bad; err.hidden = false; return; }
      done({ reason, case_number: cv ? Number(cv) : null });
    });
    document.addEventListener("keydown", onKey, true);
    document.body.append(el);
    el.querySelector("#mm-r").focus();
  });
}

PAGES["mod-messages"] = async (main) => {
  let caps = [];
  try { caps = (await G("/mod/me")).caps || []; } catch (_) { /* controls stay hidden */ }
  const can = (c) => caps.includes(c);
  const preset = (location.hash.match(/mod-messages\/(\d{1,20})/) || [])[1];
  main.innerHTML = head("Message Manager", "Search the messages the bot recorded, save them as evidence, and delete or purge them. Deleting always saves the text first.") + `<div id="mm-settings"></div>`;
  const panel = main.querySelector("#mm-settings");
  const sel = new Set();
  let data = null, t = null, busy = false;
  const rowOf = (id) => (data ? data.items.find((m) => m.message_id === id) : null);

  const chanField = S.meta && S.meta.channels
    ? `<select name="channel" aria-label="Channel"><option value="">All channels</option>${S.meta.channels.map((c) => `<option value="${esc(c.id)}">#${esc(c.name)}</option>`).join("")}</select>`
    : searchField("channel", "Channel ID", "Filter by channel ID");

  const drawPanel = () => {
    const s = data.settings, st = data.stats, on = s.enabled, adm = can("messages.settings");
    panel.innerHTML = `<section class="group"><h3>Message log <span class="pill ${on ? "unban" : ""}">${on ? "On" : "Off"}</span></h3><div class="rows">
      <div class="listrow"><span>${on ? `Recording messages. Each one is kept for <b>${s.retention_days}</b> days, unless saved as evidence.` : "Not recording. Nothing is stored while this is off."}<br>
        <span class="muted">Stores message text and attachment names (never the files). Bots and ignored channels, roles and members are skipped. Staff can read it only at the levels set in Permissions.</span></span>
        ${adm ? `<label class="switch"><input type="checkbox" role="switch" id="mm-on" aria-label="Record messages" ${on ? "checked" : ""}><i></i></label>` : ""}</div>
      <div class="listrow"><span class="muted">${st.total} recorded${st.oldest ? ` since ${esc(when(st.oldest))}` : ""} · ${st.deleted} deleted · ${st.preserved} saved as evidence${adm ? "" : " · only an administrator can change these settings"}</span></div>
      ${adm ? `<div class="addrow"><input type="number" id="mm-days" min="1" max="90" value="${s.retention_days}" style="max-width:120px" aria-label="Days to keep messages"><button class="btn primary" id="mm-save">Save retention</button><button class="btn small danger" id="mm-clear">Erase the log</button></div>` : ""}
    </div></section>`;
  };

  const syncBar = () => {
    const n = sel.size, bar = main.querySelector("#mm-bar");
    if (!bar) return;
    bar.querySelector("#mm-sel").textContent = n ? `${n} selected` : "Select messages to save or delete them.";
    for (const b of bar.querySelectorAll("[data-needsel]")) b.disabled = !n;
  };

  t = pagedTable(main, {
    url: "/mod/messages", emptyTitle: "No messages found", emptyIcon: "message",
    emptyText: "Nothing recorded matches these filters. Only messages sent while the message log was on are available; if it is off, nothing is recorded.",
    toolbar: `${searchField("q", "Search text", "Search message text")}${searchField("user", "Member ID", "Filter by member ID")}${chanField}
      <select name="state" aria-label="Status">${MM_STATES.map(([v, l]) => `<option value="${v}">${esc(l)}</option>`).join("")}</select>
      ${searchField("case", "Case number", "Filter by case number")}
      <label class="mm-date"><span class="muted">From</span><input type="date" name="fd" aria-label="From date"></label>
      <label class="mm-date"><span class="muted">To</span><input type="date" name="td" aria-label="To date"></label>`,
    extra: () => ({ from: mmTs(main.querySelector('[name="fd"]')?.value, false), to: mmTs(main.querySelector('[name="td"]')?.value, true) }),
    onData: (d) => { data = d; sel.clear(); drawPanel(); syncBar(); },
    cols: [
      ["", (m) => `<input type="checkbox" data-sel="${esc(m.message_id)}" aria-label="Select this message">`, "mm-chk"],
      ["When", (m) => `<span title="${esc(when(m.created_at))}">${esc(when(m.created_at))}</span>`, "nw"],
      ["Member", (m, d) => `<a class="linklike" href="#/${S.gid}/mod-members/${esc(m.user_id)}">${who(d.users, m.user_id)}</a>`],
      ["Channel", (m, d) => esc(d.channels[m.channel_id] ? "#" + d.channels[m.channel_id] : "deleted channel")],
      ["Message", (m) => mmCell(m)],
      ["Status", (m, d) => mmStatus(m, d.users)],
      ["", (m) => m.preserved && can("messages.delete") ? `<button class="btn small" data-rel="${esc(m.message_id)}">Release</button>` : "", "num"]],
    onClick: guard(async (e) => {
      const c = e.target.closest("[data-sel]");
      if (c) { c.checked ? sel.add(c.dataset.sel) : sel.delete(c.dataset.sel); syncBar(); return; }
      const r = e.target.closest("[data-rel]");
      if (!r) return;
      const ans = await mmDialog({ title: "Release this evidence?", text: "The saved message goes back to normal retention and is removed once it is older than the retention period. The case link stays.", confirmLabel: "Release", withCase: false });
      if (!ans) return;
      const out = await send("POST", "/mod/messages/release", { ids: [r.dataset.rel], reason: ans.reason });
      toast(out.message); t.reload();
    }),
  });
  main.querySelector("#tb").insertAdjacentHTML("afterend", `<div class="mm-bar" id="mm-bar"><span id="mm-sel" class="muted" aria-live="polite"></span>
    <button class="btn small" id="mm-all">Select this page</button>
    ${can("messages.preserve") ? `<button class="btn small" data-needsel id="mm-pres">Save as evidence</button>` : ""}
    ${can("messages.delete") ? `<button class="btn small danger" data-needsel id="mm-del">Delete selected…</button><button class="btn small danger" id="mm-purge" title="Deletes every recorded message that matches the current filters">Purge all matching…</button>` : ""}</div>`);
  syncBar();
  if (preset) { const u = main.querySelector('#tb [name="user"]'); u.value = preset; u.dispatchEvent(new Event("change", { bubbles: true })); }

  const doDelete = async (selection, what) => {
    const plan = await send("POST", "/mod/messages/preview", selection);
    if (!plan.count) { toast("No recorded messages match.", true); return; }
    if (!plan.deletable) { toast(`None of these ${plan.count} can be deleted: ${(plan.skipped[0] || {}).reason || "unknown reason"}`, true); return; }
    const lines = [`<b>${plan.deletable}</b> of ${plan.count} message${plan.count === 1 ? "" : "s"} will be deleted from Discord.`,
      ...(plan.skipped_count ? [`<b>${plan.skipped_count}</b> can't be deleted: ${[...new Set(plan.skipped.map((s) => s.reason))].map(esc).join("; ")}`] : []),
      ...(plan.truncated ? [`Only the newest ${plan.limit} are included. Run it again for the rest.`] : []),
      `Members: ${Object.entries(plan.by_user).slice(0, 6).map(([id, n]) => `${esc((plan.users[id] || {}).name || id)} (${n})`).join(", ")}`,
      `The text of every deleted message is saved as evidence first.`];
    const ans = await mmDialog({ title: `${what} — delete ${plan.deletable} message${plan.deletable === 1 ? "" : "s"}?`, text: "This can't be undone in Discord. The deletion is recorded in the audit log.", lines, confirmLabel: `Delete ${plan.deletable}`, danger: true });
    if (!ans) return;
    if (busy) return;
    busy = true;
    try {
      const out = await send("POST", "/mod/messages/delete", { ...selection, reason: ans.reason, case_number: ans.case_number, confirm: true, confirm_count: plan.count });
      toast(out.message, out.code === "partial");
    } finally { busy = false; }
    t.reload();
  };

  main.addEventListener("change", guard(async (e) => {
    if (e.target.id !== "mm-on") return;
    const on = e.target.checked;
    if (on && !(await confirmDialog({ title: "Start recording messages?", text: "The bot will store the text of members' messages in this server for the retention period so staff can review deleted or edited messages. Make sure your members know. You can switch this off at any time.", confirmLabel: "Start recording" }))) { e.target.checked = false; return; }
    await send("PUT", "/mod/messages/settings", { enabled: on });
    toast(on ? "Message log is on." : "Message log is off. Existing messages are kept until they expire."); t.reload();
  }));
  main.addEventListener("click", guard(async (e) => {
    const id = e.target.id;
    if (id === "mm-all") { main.querySelectorAll("[data-sel]").forEach((c) => { c.checked = true; sel.add(c.dataset.sel); }); syncBar(); }
    else if (id === "mm-pres") {
      const ans = await mmDialog({ title: `Save ${sel.size} message${sel.size === 1 ? "" : "s"} as evidence?`, text: "They are kept past the retention period until someone releases them.", confirmLabel: "Save as evidence", reasonLabel: "Note", reasonRequired: false });
      if (!ans) return;
      const out = await send("POST", "/mod/messages/preserve", { ids: [...sel], reason: ans.reason || null, case_number: ans.case_number });
      toast(out.message); t.reload();
    }
    else if (id === "mm-del") {
      const ids = [...sel].filter((m) => { const r = rowOf(m); return r && !r.deleted_at; });
      if (!ids.length) { toast("The selected messages are already deleted.", true); return; }
      await doDelete({ ids }, "Selected messages");
    }
    else if (id === "mm-purge") {
      const v = (n) => (main.querySelector(`#tb [name="${n}"]`)?.value || "").trim();
      const f = { q: v("q"), user: v("user"), channel: v("channel"), case: v("case"), state: v("state") || "all", from: mmTs(v("fd"), false), to: mmTs(v("td"), true) };
      if (!f.q && !f.user && !f.channel && !f.case && !f.from && !f.to) { toast("Set at least one filter (text, member, channel, case or dates) before purging.", true); return; }
      await doDelete({ filter: f }, "Purge");
    }
    else if (id === "mm-save") {
      const n = parseInt(main.querySelector("#mm-days").value, 10);
      const out = await send("PUT", "/mod/messages/settings", { retention_days: n });
      toast(`Messages are now kept for ${out.settings.retention_days} days.`); t.reload();
    }
    else if (id === "mm-clear") {
      if (!(await confirmDialog({ title: "Erase the message log?", text: "Every recorded message that is not saved as evidence is permanently removed from the bot's database. Messages in Discord are not touched.", confirmLabel: "Erase", danger: true }))) return;
      const out = await send("POST", "/mod/messages/clear", { confirm: true });
      toast(`${out.removed} recorded message${out.removed === 1 ? "" : "s"} erased.`); t.reload();
    }
  }));
};
function mmTs(v, end) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(v || "")) return "";
  const ms = new Date(v + (end ? "T23:59:59" : "T00:00:00")).getTime();
  return Number.isNaN(ms) ? "" : String(Math.floor(ms / 1000));
}

/* ---------------------------------------------------------------- Staff Activity (phase 6d, read-only) */
const TIER_EN = { readonly: "Read-only", trial: "Trial", moderator: "Moderator", senior: "Senior", admin: "Administrator", owner: "Owner" };
PAGES["mod-staff"] = async (main) => {
  main.innerHTML = head("Staff Activity", "What each staff member did in the chosen period: cases, appeals decided, evidence added, notes written and actions taken from this dashboard. Automatic bot sanctions are counted separately.") +
    `<div class="toolbar"><select id="sa-days" aria-label="Period"><option value="7">Last 7 days</option><option value="30" selected>Last 30 days</option><option value="90">Last 90 days</option></select></div><div id="sa-out" aria-live="polite"></div>`;
  const out = main.querySelector("#sa-out");
  const load = async () => {
    out.innerHTML = `<span class="muted">Loading…</span>`;
    let d;
    try { d = await G(`/mod/staff?days=${main.querySelector("#sa-days").value}`); }
    catch (e) { if (e.message !== "Signed out") out.innerHTML = `<div class="tablewrap">${empty("Can't show staff activity", e.message, "users")}</div>`; return; }
    const tier = (r) => r.in_staff ? `<span class="pill">${esc(TIER_EN[r.tier] || r.tier)}</span>` : `<span class="pill" title="This person has activity but no staff role is mapped to them (for example an Administrator or someone who lost their role).">Not in staff roles</span>`;
    const t = d.totals, ap = d.appeals;
    const lines = [
      `<b>${t.sanctions}</b> sanctions and <b>${t.reversals}</b> reversals recorded in ${d.days} days (${t.total} cases of all kinds).`,
      `Appeals: <b>${ap.submitted}</b> submitted, <b>${ap.accepted}</b> accepted, <b>${ap.denied}</b> denied, <b>${ap.pending_now}</b> pending now.`,
      `<b>${d.staff_count}</b> people hold a staff role. Administrators and the server owner are not listed unless they were active.`,
    ];
    let html = `<div class="rows">${lines.map((l) => `<div class="listrow"><span>${l}</span></div>`).join("")}</div>`;
    html += d.moderators.length
      ? `<section class="group"><h3>Activity · last ${d.days} days</h3>${dataTable([
          ["Staff member", (r, c) => `<span class="sa-cell">${who(c.users, r.id)}${tier(r)}</span>`],
          ["Sanctions", (r) => `<span class="mono">${r.sanctions}</span>`],
          ["Reversals", (r) => `<span class="mono">${r.reversals}</span>`],
          ["Cases", (r) => `<span class="mono">${r.cases}</span>`],
          ["Appeals ✓ / ✗", (r) => `<span class="mono">${r.appeals_accepted} / ${r.appeals_denied}</span>`],
          ["Evidence", (r) => `<span class="mono">${r.evidence}</span>`],
          ["Notes", (r) => `<span class="mono">${r.notes}</span>`],
          ["Dashboard actions", (r) => `<span class="mono">${r.dashboard_actions}</span>`],
          ["Last case", (r) => r.last ? when(r.last) : `<span class="muted">—</span>`, "nw"],
        ], d.moderators, d)}</section>${d.truncated ? `<p class="muted">Showing the 200 most active people.</p>` : ""}`
      : `<section class="group"><h3>Activity · last ${d.days} days</h3><div class="tablewrap">${empty("No staff activity", "Nothing was recorded in this period.", "users")}</div></section>`;
    if (d.automated) {
      const a = d.automated;
      html += `<section class="group"><h3>Automatic actions by the bot</h3><div class="rows"><div class="listrow"><span><b>${a.sanctions}</b> sanctions and <b>${a.reversals}</b> reversals (anti-spam, anti-raid, escalation and similar). Not counted as staff.</span></div></div></section>`;
    }
    html += `<section class="group"><h3>Staff with no activity · last ${d.days} days</h3>${d.inactive.length
      ? `<div class="rows">${d.inactive.map((r) => `<div class="listrow"><span class="sa-cell">${who(d.users, r.id)}</span><span class="pill">${esc(TIER_EN[r.tier] || r.tier)}</span></div>`).join("")}</div>`
      : `<div class="tablewrap">${empty("Everyone was active", d.staff_count ? "Every staff member has at least one recorded action." : "No staff roles are set up yet. Set them in Permissions.", "users")}</div>`}</section>`;
    out.innerHTML = html;
  };
  main.querySelector("#sa-days").addEventListener("change", load);
  await load();
};

/* ---------------------------------------------------------------- Permissions (phase 6d, admin only) */
PAGES["mod-permissions"] = async (main) => {
  main.innerHTML = head("Permissions", "Choose which Discord roles count as staff and the lowest staff level that can use each feature. The server owner and Discord Administrators always have full access. Every change is written to the Moderator audit log.") + `<div id="pm-out"></div>`;
  const out = main.querySelector("#pm-out");
  let d;
  try { d = await G("/mod/permissions"); }
  catch (e) { if (e.message !== "Signed out") out.innerHTML = `<div class="tablewrap">${empty("Can't open permissions", e.message, "shield")}</div>`; return; }
  const RANK = { readonly: 0, trial: 1, moderator: 2, senior: 3, admin: 4 };
  const ASSIGN = [["senior", "Senior moderator"], ["moderator", "Moderator"], ["trial", "Trial moderator"], ["readonly", "Read-only staff"]];
  const CAP_TIERS = [["readonly", "Read-only staff"], ["trial", "Trial moderator"], ["moderator", "Moderator"], ["senior", "Senior moderator"], ["admin", "Administrator"]];
  const guildRoles = (S.meta && S.meta.roles) || [];
  const rname = (id) => { const r = guildRoles.find((x) => x.id === id); return r ? r.name : null; };
  let roles0, roles, caps0, caps;
  const init = () => {
    roles0 = new Map(d.roles.map((r) => [r.role_id, r.tier])); roles = new Map(roles0);
    caps0 = Object.fromEntries(d.caps.map((c) => [c.cap, c.min_tier])); caps = { ...caps0 };
  };
  init();
  const diff = () => {
    const rb = {}, cb = {};
    for (const id of new Set([...roles0.keys(), ...roles.keys()])) {
      const a = roles0.get(id) || null, b = roles.get(id) || null;
      if (a !== b) rb[id] = b;
    }
    for (const c of d.caps) if (!c.locked && caps[c.cap] !== caps0[c.cap]) cb[c.cap] = caps[c.cap];
    return { roles: rb, caps: cb };
  };
  const render = () => {
    const df = diff(), n = Object.keys(df.roles).length + Object.keys(df.caps).length;
    const tierSel = (id, v) => `<select data-role="${esc(id)}" aria-label="Staff level">${ASSIGN.map(([k, l]) => `<option value="${k}" ${k === v ? "selected" : ""}>${esc(l)}</option>`).join("")}<option value="">Not staff (remove)</option></select>`;
    const rows = [...roles.entries()].map(([id, tier]) => {
      const nm = rname(id) || (d.roles.find((r) => r.role_id === id) || {}).name;
      return `<div class="listrow pm-row" data-row="${esc(id)}"><span>${nm ? esc(nm) : `<span class="muted">Deleted role ${esc(id)}</span>`}${roles0.get(id) !== tier ? ` <span class="pill">Changed</span>` : ""}${roles0.has(id) ? "" : ` <span class="pill">New</span>`}</span>${tierSel(id, tier)}</div>`;
    }).join("");
    const free = guildRoles.filter((r) => !roles.has(r.id) && !r.managed);
    const add = free.length ? `<div class="toolbar" style="margin-top:12px"><select id="pm-newrole" aria-label="Role to add"><option value="">Add a role…</option>${free.map((r) => `<option value="${esc(r.id)}">${esc(r.name)}</option>`).join("")}</select>
      <select id="pm-newtier" aria-label="Level for the new role">${ASSIGN.map(([k, l]) => `<option value="${k}" ${k === "moderator" ? "selected" : ""}>${esc(l)}</option>`).join("")}</select><button class="btn ghost" id="pm-add">Add role</button></div>` : "";
    const capRows = d.caps.map((c) => {
      const changed = caps[c.cap] !== caps0[c.cap], off = caps[c.cap] !== c.default;
      const ctl = c.locked ? `<span class="muted">Administrator only (locked)</span>`
        : `<select data-cap="${esc(c.cap)}" aria-label="${esc(c.label)}">${CAP_TIERS.map(([k, l]) => `<option value="${k}" ${k === caps[c.cap] ? "selected" : ""}>${esc(l)}</option>`).join("")}</select>`;
      return `<div class="listrow pm-row"><span>${esc(c.label)}${off ? ` <span class="pill" title="Default: ${esc(TIER_EN[c.default])}">Not default</span>` : ""}${changed ? ` <span class="pill">Changed</span>` : ""}</span>${ctl}</div>`;
    }).join("");
    out.innerHTML = `
      <section class="group"><h3>Staff roles</h3><div class="tablewrap" style="padding:14px 18px">
        <p class="muted" style="margin:0 0 10px">Everyone with one of these Discord roles gets that staff level in the dashboard. A member with several roles gets the highest level.</p>
        ${rows ? `<div class="rows">${rows}</div>` : `<p class="muted">No staff roles yet. Add one below.</p>`}${add}</div></section>
      <section class="group"><h3>What each level can do</h3><div class="tablewrap" style="padding:14px 18px">
        <p class="muted" style="margin:0 0 10px">The lowest staff level allowed to use each feature. Higher levels can always do what lower ones can.</p><div class="rows">${capRows}</div></div></section>
      <div class="toolbar" id="pm-bar"><span class="muted" id="pm-n">${n ? `${n} unsaved change${n === 1 ? "" : "s"}` : "No changes"}</span>
        <button class="btn primary" id="pm-save" ${n ? "" : "disabled"}>Save changes</button><button class="btn ghost" id="pm-reset" ${n ? "" : "disabled"}>Discard</button></div>`;
  };
  render();
  out.addEventListener("change", (e) => {
    const t = e.target;
    if (t.dataset.role !== undefined) { if (t.value) roles.set(t.dataset.role, t.value); else if (roles0.has(t.dataset.role)) roles.set(t.dataset.role, null); else roles.delete(t.dataset.role); render(); }
    else if (t.dataset.cap) { caps[t.dataset.cap] = t.value; render(); }
  });
  out.addEventListener("click", guard(async (e) => {
    const b = e.target.closest("button"); if (!b) return;
    if (b.id === "pm-add") {
      const id = out.querySelector("#pm-newrole").value;
      if (!id) { toast("Choose a role to add first.", true); return; }
      roles.set(id, out.querySelector("#pm-newtier").value); render();
    } else if (b.id === "pm-reset") { init(); render(); }
    else if (b.id === "pm-save") {
      const df = diff(), lines = [];
      for (const [id, t] of Object.entries(df.roles)) lines.push(`${rname(id) || "Role " + id}: ${t ? TIER_EN[t] : "removed from staff"}`);
      let lowered = 0;
      for (const [c, t] of Object.entries(df.caps)) { const cap = d.caps.find((x) => x.cap === c); lines.push(`${cap.label}: ${TIER_EN[t]} and above`); if (RANK[t] < RANK[caps0[c]]) lowered++; }
      const warn = lowered ? ` ${lowered} feature${lowered === 1 ? " is" : "s are"} being opened to LOWER staff levels.` : "";
      if (!(await confirmDialog({ title: "Save permission changes?", text: lines.slice(0, 8).join(" · ") + (lines.length > 8 ? ` · and ${lines.length - 8} more` : "") + "." + warn + " This takes effect immediately and is recorded in the audit log.", confirmLabel: "Save changes" }))) return;
      const sendRoles = Object.fromEntries(Object.entries(df.roles));
      await send("PUT", "/mod/permissions", { roles: sendRoles, caps: df.caps });
      d = await G("/mod/permissions"); init(); render(); toast("Permissions saved.");
    }
  }));
};
