/* ===================================================================
   Self-Service Panel (Feature 1). Loaded after app.js and mod.js; uses their helpers
   (PAGES, head, G, send, ico, ICONS, esc, when, empty, dataTable, confirmDialog, toast, guard, S).
   Member data comes only from /me/* endpoints (the server decides WHO you are); the staff queue uses /mod/requests.
   Every value is escaped. Nothing here is mock data.
   =================================================================== */
Object.assign(ICONS, {
  ssuser: '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0116 0"/>',
  sstag: '<path d="M3 12V4h8l10 10-8 8z"/><circle cx="7.5" cy="8.5" r="1.2"/>',
  ssinbox: '<path d="M3 13l3-8h12l3 8v6H3z"/><path d="M3 13h5l1 3h6l1-3h5"/>',
  sshist: '<path d="M3 12a9 9 0 109-9 9 9 0 00-6.4 2.6L3 8"/><path d="M3 3v5h5M12 7v5l3 2"/>',
  sssliders: '<path d="M4 7h10M18 7h2M4 17h2M10 17h10"/><circle cx="16" cy="7" r="2"/><circle cx="8" cy="17" r="2"/>',
});

const SS_STATUS = { pending: ["Pending", "warn"], approved: ["Approved", "unban"], completed: ["Completed", "unban"], rejected: ["Rejected", "ban"], cancelled: ["Cancelled", ""] };
const ssPill = (s) => { const [l, c] = SS_STATUS[s] || [s, ""]; return `<span class="pill ${c}">${esc(l)}</span>`; };
const ssSkip = (e) => e && e.message === "Signed out";
const ssFail = (main, title, e, icon = "ssuser") => { if (!ssSkip(e)) main.innerHTML = head(title, "") + `<div class="tablewrap">${empty("Couldn't load this page", e.message, icon)}</div>`; };

/* Dialog with one text box. Resolves to the text, or null on cancel. */
function ssDialog({ title, text = "", label, placeholder = "", min = 0, max = 500, confirmLabel = "Send", danger = false, required = true }) {
  return new Promise((resolve) => {
    const prev = document.activeElement, el = document.createElement("div");
    el.className = "modal";
    el.innerHTML = `<div class="dialog" role="dialog" aria-modal="true" aria-labelledby="dlg-t" style="max-width:520px">
      <div class="chipicon">${ico(danger ? "warns" : "note")}</div><h3 id="dlg-t">${esc(title)}</h3>${text ? `<p>${esc(text)}</p>` : ""}
      <label class="field"><span>${esc(label)}${required ? "" : " (optional)"}</span><textarea id="ss-t" rows="4" maxlength="${max}" placeholder="${esc(placeholder)}"></textarea></label>
      <p id="ss-err" role="alert" style="color:var(--danger);margin:8px 0 0" hidden></p>
      <div class="dialog-actions"><button class="btn ghost" data-r="0">Cancel</button><button class="btn ${danger ? "solid-danger" : "primary"}" data-r="1">${esc(confirmLabel)}</button></div></div>`;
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
      const v = el.querySelector("#ss-t").value.trim(), err = el.querySelector("#ss-err");
      const bad = required && !v ? "Please write something." : v.length && v.length < min ? `Please write at least ${min} characters.` : "";
      if (bad) { err.textContent = bad; err.hidden = false; return; }
      done(v);
    });
    document.addEventListener("keydown", onKey, true);
    document.body.appendChild(el);
    el.querySelector("#ss-t").focus();
  });
}

/* ---------- My Profile ---------- */
PAGES["ss-home"] = async (main) => {
  let p;
  try { p = await G("/me/profile"); } catch (e) { return ssFail(main, "My Profile", e); }
  const av = p.avatar ? `<img class="avatar" src="${esc(p.avatar)}" alt="" style="width:64px;height:64px">` : `<span class="avatar" style="width:64px;height:64px">${esc(p.display_name.slice(0, 1).toUpperCase())}</span>`;
  const lv = p.levels || {};
  const stat = (label, val) => `<div class="stat card"><span class="muted">${esc(label)}</span><b style="display:block;font-size:26px;margin-top:6px">${esc(val)}</b></div>`;
  main.innerHTML = head("My Profile", "What this server knows about you. Only you can see this page.") + `
    <section class="group"><div class="rows"><div class="listrow" style="gap:18px;align-items:center">${av}
      <div><b style="font-size:18px">${esc(p.display_name)}</b><div class="muted">${esc(p.name)} · ID ${esc(p.id)}</div>
      <div class="muted" style="margin-top:6px">Joined this server: ${esc(when(p.joined_at))} · Discord account created: ${esc(when(p.created_at))}</div></div></div></div></section>
    <div class="stats">${lv.enabled ? stat("Level", lv.level) + stat("XP", lv.xp.toLocaleString()) + stat("Server rank", lv.rank ? "#" + lv.rank : "—") : ""}
      ${stat("Open requests", `${p.open_requests} / ${p.max_open_requests}`)}</div>
    <section class="group"><h3>Your roles</h3><div class="rows"><div class="listrow"><div class="chips" id="ss-roles-list">${p.roles.length
      ? p.roles.map((r) => `<span class="chip">${esc(r.name)}</span>`).join("") : `<span class="muted">You have no special roles.</span>`}</div></div></div></section>
    <section class="group"><h3>What you can do here</h3><div class="rows">
      <a class="listrow" href="#/${S.gid}/ss-roles"><span><b>Choose your roles</b><div class="muted">Add or remove roles this server lets you pick.</div></span>${ico("arrow")}</a>
      <a class="listrow" href="#/${S.gid}/ss-requests"><span><b>Send a request to staff</b><div class="muted">Ask for a role or send a question, and follow the answer.</div></span>${ico("arrow")}</a>
      <a class="listrow" href="#/${S.gid}/ss-history"><span><b>My record</b><div class="muted">Your own warnings, sanctions and appeals.</div></span>${ico("arrow")}</a>
      <a class="listrow" href="#/${S.gid}/ss-prefs"><span><b>Preferences</b><div class="muted">Choose whether the bot may message you.</div></span>${ico("arrow")}</a></div></section>`;
  countUp(main);
};

/* ---------- Getting Started (Feature 4C): the member's own onboarding checklist, derived by the server from their current roles ---------- */
PAGES["ss-onboarding"] = async (main) => {
  const T = "Getting Started";
  let p;
  try { p = await G("/me/onboarding"); } catch (e) { return ssFail(main, T, e, "ssuser"); }
  if (!p || !Array.isArray(p.steps) || typeof p.done !== "number" || typeof p.total !== "number") return ssFail(main, T, new Error("The server sent an unexpected answer."), "ssuser");
  if (!p.configured) {
    main.innerHTML = head(T, "Your steps to get fully set up in this server.") + `<div class="tablewrap">${empty("Nothing to complete here", "This server hasn't set up welcome roles or verification, so there are no steps for you.", "ssuser")}</div>`;
    return;
  }
  const pct = Math.round((p.done / Math.max(1, p.total)) * 100);
  main.innerHTML = head(T, "Your steps to get fully set up in this server. Only you can see this page.") + `
    <section class="group"><div class="rows"><div class="listrow ss-ob-summary" style="display:block">
      <b id="ssob-title">${p.complete ? "You're all set" : `${esc(p.done)} of ${esc(p.total)} steps done`}</b>
      <div class="ss-ob-bar" role="progressbar" aria-label="Onboarding progress" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${pct}"><i style="width:${pct}%"></i></div>
      <div class="muted">${p.complete ? "You have finished every onboarding step." : "Finish the steps below. This page checks your roles as they are right now."}</div></div></div></section>
    <section class="group"><div class="rows" id="ssob-steps">${p.steps.map((s) => `<div class="listrow ss-step" data-step="${esc(s.key)}" data-done="${s.done ? "1" : "0"}">
      <span><b>${esc(s.label)}</b>${s.detail ? `<div class="muted">${esc(s.detail)}</div>` : ""}</span>
      <span class="pill ${s.done ? "unban" : "warn"}">${s.done ? "Done" : "To do"}</span></div>`).join("")}</div></section>
    <button class="btn ghost" id="ssob-refresh">Check again</button>`;
  main.querySelector("#ssob-refresh").onclick = guard(async () => { await PAGES["ss-onboarding"](main); });
};

/* ---------- My Roles ---------- */
PAGES["ss-roles"] = async (main) => {
  let d;
  try { d = await G("/me/roles"); } catch (e) { return ssFail(main, "My Roles", e, "sstag"); }
  main.innerHTML = head("My Roles", "Pick the roles this server lets members choose for themselves. Staff and protected roles never appear here.") + `<div id="ss-menus"></div>`;
  const box = main.querySelector("#ss-menus");
  if (!d.menus.length) { box.innerHTML = `<div class="tablewrap">${empty("No self-service roles yet", "The server administrators haven't set up any roles you can choose. They can add them with the /rolemenu command.", "sstag")}</div>`; return; }
  box.innerHTML = d.menus.map((m) => `<section class="group"><h3>${esc(m.title)}</h3>
    ${m.description ? `<p class="muted" style="margin:-4px 4px 10px">${esc(m.description)}</p>` : ""}
    ${m.max_roles ? `<p class="muted" style="margin:-4px 4px 10px">You can have at most ${m.max_roles} role(s) from this group.</p>` : ""}
    <div class="rows">${m.options.map((o) => `<div class="listrow"><span><b>${o.emoji ? esc(o.emoji) + " " : ""}${esc(o.label)}</b>${o.description ? `<div class="muted">${esc(o.description)}</div>` : ""}</span>
      ${o.has ? `<span class="pill unban">You have it</span>` : ""}
      <button class="btn small ${o.has ? "ghost" : "primary"}" data-role="${esc(o.role_id)}" data-add="${o.has ? "0" : "1"}" aria-label="${o.has ? "Remove" : "Get"} ${esc(o.label)}">${o.has ? "Remove" : "Get role"}</button></div>`).join("")}</div></section>`).join("");
  box.onclick = guard(async (e) => {
    const b = e.target.closest("[data-role]");
    if (!b || b.disabled) return;
    b.disabled = true;
    try {
      const add = b.dataset.add === "1";
      await send("POST", "/me/roles", { role_id: b.dataset.role, add });
      toast(add ? "Role added." : "Role removed.");
      await PAGES["ss-roles"](main);
    } catch (err) { b.disabled = false; throw err; }
  });
};

/* ---------- My Requests ---------- */
PAGES["ss-requests"] = async (main) => {
  let reqs, rr;
  try { [reqs, rr] = await Promise.all([G("/me/requests"), G("/me/requestable-roles")]); } catch (e) { return ssFail(main, "My Requests", e, "ssinbox"); }
  const open = reqs.requests.filter((r) => r.status === "pending" || r.status === "approved").length;
  main.innerHTML = head("My Requests", "Ask staff for a role or send them a question. Staff answer here, and you can DM updates on or off in Preferences.") + `
    <section class="group"><h3>New request</h3><div class="rows"><div class="listrow" style="display:block">
      <div class="ss-field"><span>Type</span><select id="rq-kind" aria-label="Request type"><option value="role">I want a role</option><option value="other">Something else</option></select></div>
      <div class="ss-field" id="rq-role-wrap"><span>Role</span><select id="rq-role" aria-label="Role">${rr.roles.length ? rr.roles.map((r) => `<option value="${esc(r.id)}">${esc(r.name)}</option>`).join("") : `<option value="">No roles can be requested</option>`}</select></div>
      <label class="ss-field"><span>Subject</span><input type="text" id="rq-subject" maxlength="100" placeholder="Short title"></label>
      <label class="ss-field"><span id="rq-det-l">Why do you want it? (optional)</span><textarea id="rq-details" rows="4" maxlength="1000"></textarea></label>
      <p id="rq-err" role="alert" style="color:var(--danger);margin:6px 0" hidden></p>
      <div style="display:flex;gap:12px;align-items:center;flex-wrap:wrap"><button class="btn primary" id="rq-send" ${open >= reqs.max_open ? "disabled" : ""}>Send request</button>
      <span class="muted">${open} of ${reqs.max_open} open requests used.</span></div></div></div></section>
    <section class="group"><h3>Your requests</h3><div id="rq-list"></div></section>`;
  const kind = main.querySelector("#rq-kind"), roleWrap = main.querySelector("#rq-role-wrap"), err = main.querySelector("#rq-err");
  const sync = () => { const role = kind.value === "role"; roleWrap.hidden = !role;
    main.querySelector("#rq-det-l").textContent = role ? "Why do you want it? (optional)" : "Explain your request (at least 10 characters)"; };
  kind.onchange = sync; sync();
  const list = main.querySelector("#rq-list");
  list.innerHTML = reqs.requests.length ? `<div class="rows">${reqs.requests.map((r) => `<div class="listrow" style="align-items:flex-start;flex-wrap:wrap"><span>
      <b>${esc(r.subject)}</b> ${ssPill(r.status)}
      <div class="muted">Sent ${esc(when(r.created_at))}${r.role_name ? ` · Role: ${esc(r.role_name)}` : ""}${r.handled_at ? ` · Answered ${esc(when(r.handled_at))}` : ""}</div>
      ${r.details ? `<div style="margin-top:6px;white-space:pre-wrap">${esc(r.details)}</div>` : ""}
      ${r.response ? `<div style="margin-top:6px"><b>Staff:</b> ${esc(r.response)}</div>` : ""}</span>
      ${r.status === "pending" ? `<button class="btn small ghost" data-cancel="${r.id}">Cancel request</button>` : ""}</div>`).join("")}</div>`
    : `<div class="tablewrap">${empty("No requests yet", "When you send a request it will show up here with its status.", "ssinbox")}</div>`;
  main.querySelector("#rq-send").onclick = guard(async (ev) => {
    const btn = ev.currentTarget; err.hidden = true;
    const body = { kind: kind.value, subject: main.querySelector("#rq-subject").value.trim(), details: main.querySelector("#rq-details").value.trim() };
    if (body.kind === "role") { body.role_id = main.querySelector("#rq-role").value; if (!body.role_id) return void (err.textContent = "Choose a role.", err.hidden = false); }
    else if (!body.subject) { err.textContent = "Write a short subject."; err.hidden = false; return; }
    else if (body.details.length < 10) { err.textContent = "Explain your request in at least 10 characters."; err.hidden = false; return; }
    btn.disabled = true;
    try { await send("POST", "/me/requests", body); toast("Request sent."); await PAGES["ss-requests"](main); }
    catch (e) { btn.disabled = false; err.textContent = e.message; err.hidden = false; }
  });
  list.onclick = guard(async (e) => {
    const b = e.target.closest("[data-cancel]");
    if (!b) return;
    if (!(await confirmDialog({ title: "Cancel this request?", text: "Staff will no longer see it as pending.", confirmLabel: "Cancel request", cancelLabel: "Keep it", danger: true }))) return;
    await send("POST", `/me/requests/${b.dataset.cancel}/cancel`, {});
    toast("Request cancelled."); await PAGES["ss-requests"](main);
  });
};

/* ---------- My Record ---------- */
PAGES["ss-history"] = async (main) => {
  let d;
  try { d = await G("/me/history"); } catch (e) { return ssFail(main, "My Record", e, "sshist"); }
  const tabs = [["cases", "Sanctions", d.cases.length], ["warnings", "Warnings", d.warnings.length], ["appeals", "Appeals", d.appeals.length]];
  let tab = (location.hash.match(/ss-history\/(\w+)/) || [])[1];
  if (!tabs.some((t) => t[0] === tab)) tab = "cases";
  main.innerHTML = head("My Record", "Your own moderation history. Other members' records and staff notes are never shown here.") + `
    <div class="chips" role="tablist" style="margin-bottom:16px">${tabs.map(([k, l, n]) => `<button class="btn small ${k === tab ? "primary" : "ghost"}" role="tab" aria-selected="${k === tab}" data-tab="${k}">${esc(l)} (${n})</button>`).join("")}</div><div id="hs-body"></div>`;
  const body = main.querySelector("#hs-body");
  const stateL = { pending: ["Pending", "warn"], accepted: ["Accepted", "unban"], denied: ["Denied", "ban"] };
  if (tab === "cases") body.innerHTML = d.cases.length ? dataTable([
    ["Case", (c) => `#${c.number}`, "nw"], ["Date", (c) => esc(when(c.created_at)), "nw"], ["Action", (c) => `<span class="pill ${esc(c.action)}">${esc(c.label)}</span>`],
    ["Reason", (c) => esc(c.reason || "—")],
    ["", (c) => c.can_appeal ? `<button class="btn small" data-appeal="${c.number}">Appeal</button>` : ""]], d.cases)
    + (d.appeals_enabled ? "" : `<p class="muted" style="margin:10px 4px">Appeals are switched off on this server.</p>`)
    : empty("Nothing on your record", "You have no sanctions in this server.", "sshist");
  else if (tab === "warnings") body.innerHTML = d.warnings.length ? dataTable([
    ["Date", (w) => esc(when(w.created_at)), "nw"], ["Reason", (w) => esc(w.reason || "—")],
    ["Status", (w) => w.active ? `<span class="pill warn">Active</span>` : `<span class="pill">Expired</span>`]], d.warnings)
    : empty("No warnings", "You have no warnings in this server.", "sshist");
  else body.innerHTML = d.appeals.length ? dataTable([
    ["Appeal", (a) => `#${a.id}`, "nw"], ["Case", (a) => `#${a.case_number}`, "nw"], ["Filed", (a) => esc(when(a.created_at)), "nw"],
    ["Status", (a) => { const [l, c] = stateL[a.status] || [a.status, ""]; return `<span class="pill ${c}">${esc(l)}</span>`; }],
    ["Staff answer", (a) => esc(a.review_note || (a.reviewed_at ? "—" : "Waiting for review"))]], d.appeals)
    : empty("No appeals", "You haven't appealed any case.", "sshist");
  main.querySelector("[role=tablist]").onclick = (e) => { const b = e.target.closest("[data-tab]"); if (b) location.hash = `#/${S.gid}/ss-history/${b.dataset.tab}`; };
  body.onclick = guard(async (e) => {
    const b = e.target.closest("[data-appeal]");
    if (!b) return;
    const text = await ssDialog({ title: `Appeal case #${b.dataset.appeal}`, text: "Explain why this sanction should be reviewed. Staff will see your message.", label: "Your appeal", min: 10, max: 1000, confirmLabel: "Send appeal" });
    if (!text) return;
    await send("POST", "/me/appeals", { case_number: Number(b.dataset.appeal), reason: text });
    toast("Appeal sent."); await PAGES["ss-history"](main);
  });
};

/* ---------- Preferences ---------- */
PAGES["ss-prefs"] = async (main) => {
  let d;
  try { d = await G("/me/prefs"); } catch (e) { return ssFail(main, "Preferences", e, "sssliders"); }
  main.innerHTML = head("Preferences", "Settings that only affect you in this server.") + `
    <section class="group"><div class="rows"><div class="listrow"><span><b>Direct messages about my requests</b>
      <div class="muted">When staff answer a request, the bot may send you a DM. Turn this off to check the answer here instead.</div></span>
      <label class="switch"><input type="checkbox" role="switch" id="pf-dm" ${d.dm_updates ? "checked" : ""} aria-label="Direct messages about my requests"><i></i></label></div></div></section>
    <button class="btn ghost" id="pf-reset">Reset to defaults</button>`;
  const sw = main.querySelector("#pf-dm");
  sw.onchange = guard(async () => {
    sw.disabled = true;
    try { await send("PUT", "/me/prefs", { dm_updates: sw.checked }); toast("Preference saved."); }
    catch (e) { sw.checked = !sw.checked; throw e; } finally { sw.disabled = false; }
  });
  main.querySelector("#pf-reset").onclick = guard(async () => {
    if (!(await confirmDialog({ title: "Reset your preferences?", text: "Your settings go back to the server defaults.", confirmLabel: "Reset" }))) return;
    await send("DELETE", "/me/prefs"); toast("Preferences reset."); await PAGES["ss-prefs"](main);
  });
};

/* ---------- Request Queue (staff) ---------- */
PAGES["ss-queue"] = async (main) => {
  let caps = [];
  try { caps = (await G("/mod/me")).caps || []; } catch (e) { return ssFail(main, "Request Queue", e, "ssinbox"); }
  if (!caps.includes("requests.handle")) { main.innerHTML = head("Request Queue", "Requests that members send from their Self-Service panel.") + `<div class="tablewrap">${empty("You can't answer requests", "Your staff level doesn't include answering member requests.", "ssinbox")}</div>`; return; }
  let status = "pending", page = 1;
  main.innerHTML = head("Request Queue", "Answer requests that members sent. Approving a role request gives the member the role. Every answer is recorded in the Moderator audit log.") + `
    <div class="toolbar" style="margin-bottom:12px"><select id="q-status" aria-label="Status"><option value="">All</option>${Object.entries(SS_STATUS).map(([k, [l]]) => `<option value="${k}" ${k === status ? "selected" : ""}>${esc(l)}</option>`).join("")}</select></div>
    <div id="q-counts" class="muted" style="margin:0 4px 10px"></div><div id="q-body"></div><div id="q-pager" class="chips" style="margin-top:12px"></div>`;
  const body = main.querySelector("#q-body");
  async function load() {
    let d;
    try { d = await G(`/mod/requests?page=${page}${status ? "&status=" + status : ""}`); } catch (e) { body.innerHTML = empty("Couldn't load requests", e.message, "ssinbox"); return; }
    main.querySelector("#q-counts").innerHTML = Object.entries(SS_STATUS).map(([k, [l]]) => `${esc(l)}: <b>${d.counts[k] || 0}</b>`).join(" · ");
    body.innerHTML = d.requests.length ? dataTable([
      ["#", (r) => `#${r.id}`, "nw"], ["Sent", (r) => esc(when(r.created_at)), "nw"],
      ["Member", (r, c) => `<a class="linklike" href="#/${S.gid}/mod-members/${esc(r.user_id)}">${who(c.users, r.user_id)}</a>`],
      ["Request", (r) => `<b>${esc(r.subject)}</b>${r.role_name ? `<div class="muted">Role: ${esc(r.role_name)}</div>` : ""}${r.details ? `<div class="mm-text">${esc(r.details)}</div>` : ""}${r.response ? `<div class="muted">Answer: ${esc(r.response)}</div>` : ""}`],
      ["Status", (r) => ssPill(r.status)],
      ["", (r) => r.status === "pending" ? `<button class="btn small primary" data-act="approved" data-id="${r.id}" data-role="${r.role_name ? 1 : 0}">Approve</button> <button class="btn small ghost" data-act="rejected" data-id="${r.id}">Reject</button>`
        : r.status === "approved" ? `<button class="btn small" data-act="completed" data-id="${r.id}">Mark completed</button>` : ""]], d.requests, d)
      : empty("No requests", "There are no requests with this status.", "ssinbox");
    const pages = Math.max(1, Math.ceil(d.total / d.page_size));
    main.querySelector("#q-pager").innerHTML = pages > 1 ? `<button class="btn small ghost" id="q-prev" ${page <= 1 ? "disabled" : ""}>Previous</button><span class="muted">Page ${page} of ${pages}</span><button class="btn small ghost" id="q-next" ${page >= pages ? "disabled" : ""}>Next</button>` : "";
    const pv = main.querySelector("#q-prev"), nx = main.querySelector("#q-next");
    if (pv) pv.onclick = () => { page--; load(); };
    if (nx) nx.onclick = () => { page++; load(); };
  }
  main.querySelector("#q-status").onchange = (e) => { status = e.target.value; page = 1; load(); };
  body.onclick = guard(async (e) => {
    const b = e.target.closest("[data-act]");
    if (!b || b.disabled) return;
    const act = b.dataset.act, id = b.dataset.id;
    const cfg = { approved: { title: `Approve request #${id}`, text: b.dataset.role === "1" ? "The member will receive the role now." : "The member will see it as approved.", label: "Note for the member", confirmLabel: "Approve", required: false },
      rejected: { title: `Reject request #${id}`, text: "Tell the member why. They will see this message.", label: "Reason", confirmLabel: "Reject", danger: true, required: true },
      completed: { title: `Complete request #${id}`, text: "Mark this request as done.", label: "Note for the member", confirmLabel: "Mark completed", required: false } }[act];
    const text = await ssDialog({ ...cfg, max: 500 });
    if (text === null) return;
    b.disabled = true;
    try {
      const r = await send("POST", `/mod/requests/${id}/handle`, { decision: act, response: text });
      toast(r.note || "Answer saved." + (r.dm_sent ? " The member was messaged." : "")); await load();
    } catch (err) { b.disabled = false; throw err; }
  });
  await load();
};
