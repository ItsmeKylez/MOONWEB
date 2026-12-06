/* ===================================================================
   Automations builder (Feature 6, Stage 6C). Loaded after onboarding.js; uses app.js helpers (PAGES, head, G, send, esc, empty, toast, guard, confirmDialog).
   Staff only. Needs automations.view (read + preview) / automations.manage (create, edit, turn on/off, delete: Administrator, locked).
   Form-based: no JSON, no free-form code. A rule is saved OFF; turning it on is a separate, confirmed step. The server validates everything
   (vocabulary, role safety, channel permissions, limits); this page mirrors the limits only for early feedback. Every value is escaped.
   Run history lives on its own page (automation-runs.js, stage 6D).
   =================================================================== */
const AU_TRIG = { member_joined: "Someone joins the server", member_verified: "Someone passes verification", role_added: "A member is given a role", role_removed: "A member loses a role" };
const AU_COND = { has_role: "Member has the role", lacks_role: "Member does not have the role", account_older_than_days: "Account is older than (days)",
  joined_within_days: "Joined within the last (days)", invite_code_is: "Joined with the invite code" };
const AU_ACT = { add_role: "Give a role", remove_role: "Take a role away", send_dm: "Send a direct message", post_message: "Post a message in a channel", add_note: "Add a staff note" };
const AU_UNITS = [["minutes", 60], ["hours", 3600], ["days", 86400]];

PAGES["automations"] = async (main) => {
  const TITLE = "Automations";
  const INTRO = "Do something automatically when a member joins, verifies, or gets or loses a role.";
  main.innerHTML = head(TITLE, INTRO) + `<div class="skeleton" aria-busy="true"><i></i><i></i><i></i></div>`;
  let caps = [];
  try { caps = (await G("/mod/me")).caps || []; } catch (e) { if (e.message !== "Signed out") main.innerHTML = head(TITLE, "") + `<div class="tablewrap">${empty("Couldn't load this page", e.message, "bolt")}</div>`; return; }
  if (!caps.includes("automations.view")) {
    main.innerHTML = head(TITLE, "") + `<div class="tablewrap">${empty("No access", "Your staff level can't open automations. Ask an administrator.", "bolt")}</div>`;
    return;
  }

  const st = { data: null, form: null, editId: null, prev: null, prevFor: null, busy: false, err: null };
  const $ = (s) => main.querySelector(s);
  const can = () => !!(st.data && st.data.can && st.data.can.manage);
  const lim = () => (st.data && st.data.limits) || {};
  const pick = () => (st.data && st.data.picker) || { roles: [], channels: [] };
  const errMsg = (e) => (e && e.message) || "Something went wrong.";
  const vocab = (k) => ((st.data && st.data.vocabulary && st.data.vocabulary[k]) || []);
  const roleName = (id) => { if (!id) return "(choose a role)"; const n = (st.data.names && st.data.names.roles && st.data.names.roles[String(id)]) || (pick().roles.find((r) => r.id === String(id)) || {}).name; return n || "a deleted role"; };
  const chanName = (id) => { if (!id) return "(choose a channel)"; const n = (st.data.names && st.data.names.channels && st.data.names.channels[String(id)]) || (pick().channels.find((c) => c.id === String(id)) || {}).name; return n ? "#" + n : "a deleted channel"; };

  const durText = (s) => { for (const [u, m] of [["day", 86400], ["hour", 3600], ["minute", 60]]) if (s % m === 0 || m === 60) { const n = Math.round(s / m); return `${n} ${u}${n === 1 ? "" : "s"}`; } return `${s} seconds`; };
  const trigText = (t) => ({ member_joined: "someone joins", member_verified: "someone passes verification", role_added: t.role_id ? `a member is given ${roleName(t.role_id)}` : "a member is given any role",
    role_removed: t.role_id ? `a member loses ${roleName(t.role_id)}` : "a member loses any role" }[t.type] || "?");
  const condText = (c) => ({ has_role: `they have ${roleName(c.role_id)}`, lacks_role: `they don't have ${roleName(c.role_id)}`, account_older_than_days: `their account is older than ${c.days} days`,
    joined_within_days: `they joined within the last ${c.days} days`, invite_code_is: `they joined with invite ${c.code}` }[c.type] || "?");
  const actText = (a) => ({ add_role: `give ${roleName(a.role_id)}${a.duration_seconds ? " for " + durText(a.duration_seconds) : ""}`, remove_role: `take away ${roleName(a.role_id)}`,
    send_dm: "send them a direct message", post_message: `post a message in ${chanName(a.channel_id)}`, add_note: "add a staff note" }[a.type] || "?");
  const sentence = (d) => `When ${trigText(d.trigger)}${(d.conditions || []).length ? ", and " + d.conditions.map(condText).join(" and ") : ""}: ${d.actions.map(actText).join(", then ")}.`;

  /* ---------- form model <-> rule definition ---------- */
  const blank = () => ({ name: "", trigger: { type: "member_joined", role_id: "" }, conditions: [], actions: [{ type: "add_role", role_id: "", dur_n: "", dur_u: 3600, text: "", channel_id: "" }] });
  const fromDef = (d) => ({ name: d.name, trigger: { type: d.trigger.type, role_id: d.trigger.role_id || "" },
    conditions: (d.conditions || []).map((c) => ({ type: c.type, role_id: c.role_id || "", days: c.days || "", code: c.code || "" })),
    actions: d.actions.map((a) => { let u = 3600, n = ""; if (a.duration_seconds) { u = a.duration_seconds % 86400 === 0 ? 86400 : (a.duration_seconds % 3600 === 0 ? 3600 : 60); n = String(a.duration_seconds / u); }
      return { type: a.type, role_id: a.role_id || "", dur_n: n, dur_u: u, text: a.text || "", channel_id: a.channel_id || "" }; }) });
  const toBody = (f) => {
    const t = { type: f.trigger.type }; if ((t.type === "role_added" || t.type === "role_removed") && f.trigger.role_id) t.role_id = f.trigger.role_id;
    const conds = f.conditions.map((c) => (c.type === "has_role" || c.type === "lacks_role") ? { type: c.type, role_id: c.role_id } : c.type === "invite_code_is" ? { type: c.type, code: c.code.trim() }
      : { type: c.type, days: c.days === "" ? null : Number(c.days) });
    const acts = f.actions.map((a) => {
      if (a.type === "add_role") { const o = { type: a.type, role_id: a.role_id }; if (String(a.dur_n).trim() !== "") o.duration_seconds = Math.round(Number(a.dur_n) * Number(a.dur_u)); return o; }
      if (a.type === "remove_role") return { type: a.type, role_id: a.role_id };
      if (a.type === "post_message") return { type: a.type, channel_id: a.channel_id, text: a.text };
      return { type: a.type, text: a.text };
    });
    return { version: 1, name: f.name, trigger: t, conditions: conds, actions: acts };
  };

  /* ---------- list ---------- */
  const rowHtml = (r) => {
    const d = r.definition;
    return `<section class="an-panel au-rule" data-rule="${esc(r.id)}">
      <div class="au-rule-head"><h3 class="an-h au-name">${esc(r.name)}</h3><span class="pill ${r.enabled ? "an-sent" : "an-draft"}" data-status>${r.enabled ? "On" : "Off"}</span></div>
      <p class="au-sentence">${esc(sentence(d))}</p>
      ${r.disabled_reason ? `<p class="an-err-line au-reason">${esc(r.disabled_reason)}</p>` : ""}
      ${r.consecutive_failures ? `<p class="muted an-note">${esc(r.consecutive_failures)} failed run${r.consecutive_failures === 1 ? "" : "s"} in a row (it turns itself off after ${esc(lim().auto_disable_after || 5)}).</p>` : ""}
      <div class="an-actions">
        <button type="button" class="btn small" data-do="preview">Preview</button>
        ${can() ? `<button type="button" class="btn small" data-do="edit">Edit</button>
          ${r.enabled ? `<button type="button" class="btn small" data-do="off">Turn off</button>` : `<button type="button" class="btn small primary" data-do="on">Turn on…</button>`}
          <button type="button" class="btn small danger" data-do="delete">Delete</button>` : ""}
      </div>${st.prevFor === "rule:" + r.id ? prevHtml() : ""}</section>`;
  };
  const prevHtml = () => {
    const p = st.prev; if (!p) return "";
    if (p.error) return `<div class="au-prev" id="au-prev" role="status"><p class="an-err-line">${esc(p.error)}</p></div>`;
    return `<div class="au-prev" id="au-prev" role="status"><h4 class="an-h">Preview: last ${esc(p.days)} days</h4>
      <p><b id="au-prev-n">${esc(p.would_fire)}</b> time${p.would_fire === 1 ? "" : "s"} this would have run. ${esc(p.skipped_by_conditions)} skipped by the conditions${p.with_unknown_conditions ? `, ${esc(p.with_unknown_conditions)} that couldn't be fully checked` : ""}.</p>
      ${p.reference_problem ? `<p class="an-err-line" id="au-prev-problem">Not usable yet: ${esc(p.reference_problem)}</p>` : ""}
      <p class="muted an-note">Preview only. Nothing was sent and nothing was changed in Discord.</p></div>`;
  };

  /* ---------- form ---------- */
  const roleOpts = (sel, forAction) => {
    const rs = pick().roles, has = rs.some((r) => r.id === String(sel));
    return `<option value="">Choose a role…</option>` + (sel && !has ? `<option value="${esc(sel)}" selected>a deleted role</option>` : "")
      + rs.map((r) => { const bad = forAction && r.problem; return `<option value="${esc(r.id)}" ${bad ? "disabled" : ""} ${String(sel) === r.id ? "selected" : ""}>${esc(r.name)}${bad ? " — " + esc(r.problem) : ""}</option>`; }).join("");
  };
  const chanOpts = (sel) => `<option value="">Choose a channel…</option>` + pick().channels.map((c) => `<option value="${esc(c.id)}" ${c.can_send ? "" : "disabled"} ${String(sel) === c.id ? "selected" : ""}>#${esc(c.name)}${c.can_send ? "" : " — the bot can't send here"}</option>`).join("");
  const typeOpts = (labels, list, cur) => list.filter((k) => labels[k]).map((k) => `<option value="${esc(k)}" ${k === cur ? "selected" : ""}>${esc(labels[k])}</option>`).join("");
  const field = (label, inner, cls = "") => `<label class="an-field ${cls}"><span>${esc(label)}</span>${inner}</label>`;
  const condHtml = (c, i) => `<li class="au-item" data-sec="cond" data-i="${i}"><div class="au-item-row">
      ${field("Condition", `<select data-f="type" data-redraw>${typeOpts(AU_COND, vocab("conditions"), c.type)}</select>`)}
      ${c.type === "has_role" || c.type === "lacks_role" ? field("Role", `<select data-f="role_id">${roleOpts(c.role_id, false)}</select>`) : ""}
      ${c.type === "account_older_than_days" || c.type === "joined_within_days" ? field("Days", `<input type="number" min="1" max="3650" data-f="days" value="${esc(c.days)}">`) : ""}
      ${c.type === "invite_code_is" ? field("Invite code", `<input type="text" maxlength="32" data-f="code" value="${esc(c.code)}">`) : ""}
      <button type="button" class="btn small ghost" data-rm="cond" aria-label="Remove this condition">Remove</button></div></li>`;
  const actHtml = (a, i) => {
    const txt = a.type === "send_dm" || a.type === "post_message" || a.type === "add_note";
    const max = a.type === "add_note" ? (lim().max_note || 300) : (lim().max_text || 500);
    return `<li class="au-item" data-sec="act" data-i="${i}"><div class="au-item-row">
      ${field("Action " + (i + 1), `<select data-f="type" data-redraw>${typeOpts(AU_ACT, vocab("actions"), a.type)}</select>`)}
      ${a.type === "add_role" || a.type === "remove_role" ? field("Role", `<select data-f="role_id">${roleOpts(a.role_id, true)}</select>`) : ""}
      ${a.type === "add_role" ? field("Take it back after (optional)", `<span class="au-dur"><input type="number" min="1" data-f="dur_n" value="${esc(a.dur_n)}" aria-label="Duration">
        <select data-f="dur_u" aria-label="Unit">${AU_UNITS.map(([u, m]) => `<option value="${m}" ${Number(a.dur_u) === m ? "selected" : ""}>${u}</option>`).join("")}</select></span>`) : ""}
      ${a.type === "post_message" ? field("Channel", `<select data-f="channel_id">${chanOpts(a.channel_id)}</select>`) : ""}
      <button type="button" class="btn small ghost" data-rm="act" aria-label="Remove action ${i + 1}" ${st.form.actions.length <= 1 ? "disabled" : ""}>Remove</button></div>
      ${txt ? field(a.type === "send_dm" ? "Message to the member" : a.type === "post_message" ? "Message to post" : "Note text", `<textarea rows="3" maxlength="${max}" data-f="text">${esc(a.text)}</textarea>`)
        + `<p class="muted an-note">${a.type === "add_note" ? "" : "No mentions (@everyone, users, roles, channels). "}${a.type === "send_dm" ? "\"Automatic message\" is added at the end. " : ""}Up to ${max} characters.</p>` : ""}
      </li>`;
  };
  const formHtml = () => {
    const f = st.form, L = lim();
    return `<section class="an-panel au-form" id="au-form" aria-label="${st.editId ? "Edit automation" : "New automation"}">
      <h3 class="an-h">${st.editId ? "Edit automation" : "New automation"}</h3>
      ${field("Name", `<input type="text" id="au-name" data-sec="name" maxlength="${esc(L.max_name || 60)}" value="${esc(f.name)}" placeholder="e.g. Welcome role">`)}
      <h4 class="an-h au-sub">When</h4>
      <div class="au-item-row" data-sec="trigger">${field("This happens", `<select data-f="type" data-redraw>${typeOpts(AU_TRIG, vocab("triggers"), f.trigger.type)}</select>`)}
        ${f.trigger.type === "role_added" || f.trigger.type === "role_removed" ? field("Role (optional: any role if empty)", `<select data-f="role_id">${roleOpts(f.trigger.role_id, false)}</select>`) : ""}</div>
      <h4 class="an-h au-sub">Only if <span class="muted">(${f.conditions.length}/${esc(L.max_conditions || 5)})</span></h4>
      ${f.conditions.length ? `<ul class="au-list">${f.conditions.map(condHtml).join("")}</ul>` : `<p class="muted an-note">No conditions: it runs every time.</p>`}
      <button type="button" class="btn small" id="au-add-cond" ${f.conditions.length >= (L.max_conditions || 5) ? "disabled" : ""}>Add a condition</button>
      <h4 class="an-h au-sub">Then <span class="muted">(${f.actions.length}/${esc(L.max_actions || 3)})</span></h4>
      <ul class="au-list">${f.actions.map(actHtml).join("")}</ul>
      <button type="button" class="btn small" id="au-add-act" ${f.actions.length >= (L.max_actions || 3) ? "disabled" : ""}>Add an action</button>
      <p class="au-sentence" id="au-summary"></p>
      <p id="au-form-err" role="alert" class="an-err-line" hidden></p>
      <div id="au-form-prev">${st.prevFor === "form" ? prevHtml() : ""}</div>
      <div class="an-actions au-form-actions">
        <button type="button" class="btn" id="au-prev-btn" data-act>Preview</button>
        <button type="button" class="btn primary" id="au-save" data-act>Save (stays off)</button>
        <button type="button" class="btn ghost" id="au-cancel" data-act>Cancel</button></div>
      <p class="muted an-note">Saving never turns a rule on. Only safe roles can be used: not @everyone, bot-managed, staff, or roles with moderation or admin permissions, and not above the bot's own role. At most ${esc(L.rule_per_hour || 30)} runs per rule per hour.</p>
    </section>`;
  };
  const updSummary = () => { const el = $("#au-summary"); if (!el || !st.form) return; try { el.textContent = sentence(toBody(st.form)); } catch (e) { el.textContent = ""; } };

  const draw = () => {
    st.busy = false;                                       // every redraw rebuilds the buttons enabled
    const items = st.data.items, full = items.length >= (lim().max_rules || 20);
    main.innerHTML = head(TITLE, INTRO) + `
      ${can() ? "" : `<p class="muted an-note" id="au-readonly">You can see these automations and preview them, but not change them. Only administrators can.</p>`}
      <p id="au-err" role="alert" class="af-error" ${st.err ? "" : "hidden"}>${esc(st.err || "")}</p>
      ${can() && !st.form ? `<div class="an-actions au-top"><button type="button" class="btn primary" id="au-new" ${full ? "disabled" : ""}>New automation</button></div>
        ${full ? `<p class="muted an-note">At most ${esc(lim().max_rules)} automations per server.</p>` : ""}` : ""}
      ${st.form ? formHtml() : ""}
      <div class="au-rules">${items.length ? items.map(rowHtml).join("") : `<div class="tablewrap">${empty("No automations yet", can() ? "Create one with \"New automation\". It stays off until you turn it on." : "Nothing has been set up yet.", "bolt")}</div>`}</div>`;
    updSummary();
  };

  const busy = (b) => { st.busy = b; main.querySelectorAll("[data-act], .au-rule button").forEach((x) => { x.disabled = b; }); };
  const setFormErr = (m) => { const el = $("#au-form-err"); if (el) { el.textContent = m || ""; el.hidden = !m; } };
  const reload = async () => {
    const d = await G("/mod/automations");
    if (!d || !Array.isArray(d.items) || !d.vocabulary || !d.limits) throw new Error("The server sent an unexpected answer.");
    st.data = d;
  };
  const doPreview = async (body, where) => {
    st.prevFor = where; st.prev = null;
    try { const p = await send("POST", "/mod/automations/preview", { ...body, preview_days: 7 }); if (!p || typeof p.would_fire !== "number") throw new Error("The server sent an unexpected answer."); st.prev = p; }
    catch (e) { if (e.message === "Signed out") return; st.prev = { error: errMsg(e) }; }
  };

  const doSave = async () => {
    setFormErr(null); busy(true);
    try {
      await send(st.editId ? "PUT" : "POST", st.editId ? `/mod/automations/${st.editId}` : "/mod/automations", toBody(st.form));
      st.form = null; st.editId = null; st.prev = null; st.prevFor = null; await reload(); st.err = null; draw(); toast("Automation saved (it is off)");
    } catch (e) { if (e.message !== "Signed out") { setFormErr(errMsg(e)); busy(false); } }
  };
  const doToggle = async (r, on) => {
    if (on) {
      const ok = await confirmDialog({ title: `Turn on “${r.name}”?`, text: `From now on, automatically: ${sentence(r.definition)} It runs for real, up to ${lim().rule_per_hour || 30} times an hour, and turns itself off after ${lim().auto_disable_after || 5} failures in a row.`, confirmLabel: "Turn on" });
      if (!ok) return;
    }
    busy(true); st.err = null;
    try { await send("POST", `/mod/automations/${r.id}/${on ? "enable" : "disable"}`, {}); await reload(); draw(); toast(on ? "Automation turned on" : "Automation turned off"); }
    catch (e) { if (e.message !== "Signed out") { st.err = errMsg(e); try { await reload(); } catch (_) { /* keep old list */ } draw(); } }
  };
  const doDelete = async (r) => {
    if (!(await confirmDialog({ title: `Delete “${r.name}”?`, text: "The automation and its run records are removed. Changes it already made in Discord stay.", confirmLabel: "Delete", danger: true }))) return;
    busy(true); st.err = null;
    try { await send("DELETE", `/mod/automations/${r.id}`); await reload(); draw(); toast("Automation deleted"); }
    catch (e) { if (e.message !== "Signed out") { st.err = errMsg(e); draw(); } }
  };

  /* form field -> model (no redraw while typing, so focus is kept) */
  const sync = (el) => {
    if (!st.form) return;
    const f = el.dataset.f; if (!f) { if (el.dataset.sec === "name") st.form.name = el.value; return; }
    const row = el.closest("[data-sec]"), sec = row && row.dataset.sec;
    const tgt = sec === "trigger" ? st.form.trigger : sec === "cond" ? st.form.conditions[+row.dataset.i] : sec === "act" ? st.form.actions[+row.dataset.i] : null;
    if (!tgt) return;
    tgt[f] = el.value;
    if (f === "type") { if (sec === "trigger") tgt.role_id = ""; else Object.assign(tgt, { role_id: "", days: "", code: "", dur_n: "", text: "", channel_id: "" }); }
  };
  main.addEventListener("input", (e) => { if (e.target.closest("#au-form")) { sync(e.target); updSummary(); } });
  main.addEventListener("change", (e) => {
    const el = e.target; if (!el.closest("#au-form")) return;
    sync(el); if (el.hasAttribute("data-redraw")) draw(); else updSummary();
  });
  main.addEventListener("click", guard(async (e) => {
    const t = e.target; if (st.busy) return;
    if (t.closest("#au-new")) { st.form = blank(); st.editId = null; st.prev = null; st.prevFor = null; draw(); const n = $("#au-name"); if (n) n.focus(); return; }
    if (t.closest("#au-cancel")) { st.form = null; st.editId = null; st.prev = null; st.prevFor = null; return draw(); }
    if (t.closest("#au-add-cond")) { if (st.form.conditions.length < (lim().max_conditions || 5)) st.form.conditions.push({ type: "has_role", role_id: "", days: "", code: "" }); return draw(); }
    if (t.closest("#au-add-act")) { if (st.form.actions.length < (lim().max_actions || 3)) st.form.actions.push({ type: "add_role", role_id: "", dur_n: "", dur_u: 3600, text: "", channel_id: "" }); return draw(); }
    const rm = t.closest("[data-rm]");
    if (rm) { const i = +rm.closest("[data-i]").dataset.i; (rm.dataset.rm === "cond" ? st.form.conditions : st.form.actions).splice(i, 1); return draw(); }
    if (t.closest("#au-prev-btn")) { busy(true); await doPreview(toBody(st.form), "form"); draw(); return; }
    if (t.closest("#au-save")) return doSave();
    const b = t.closest("[data-do]"); if (!b) return;
    const r = st.data.items.find((x) => String(x.id) === b.closest("[data-rule]").dataset.rule); if (!r) return;
    switch (b.dataset.do) {
      case "preview": busy(true); await doPreview(r.definition, "rule:" + r.id); draw(); return;
      case "edit": st.form = fromDef(r.definition); st.editId = r.id; st.prev = null; st.prevFor = null; draw(); { const n = $("#au-name"); if (n) n.focus(); } return;
      case "on": return doToggle(r, true);
      case "off": return doToggle(r, false);
      case "delete": return doDelete(r);
    }
  }));

  try { await reload(); draw(); }
  catch (e) { if (e.message !== "Signed out") main.innerHTML = head(TITLE, "") + `<div class="tablewrap">${empty("Couldn't load automations", errMsg(e), "bolt")}</div>`; }
};
