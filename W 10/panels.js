/* ===================================================================
   Role Panels editor (Self-Service gap closing, Stage 2). Loaded after announcements.js; uses app.js helpers
   (PAGES, head, G, send, ico, ICONS, esc, when, empty, toast, guard, confirmDialog).
   Staff only. Needs capability panels.view (read) / panels.manage (write). A panel is a role menu: members pick roles from it.
   Every rule is enforced by the server (/mod/panels...); this page mirrors them for early feedback. Every value is escaped.
   =================================================================== */
const PN_MAX_OPTS = 25;
const pnId = (v) => (v === null || v === undefined ? "" : String(v));

function pnPreviewHtml(f) {
  const title = (f.title || "").trim(), desc = (f.description || "").trim();
  const opts = f.options.filter((o) => o.role_id);
  return `<div class="an-disc" aria-label="Preview of the role panel">
    <div class="an-disc-head"><span class="an-disc-bot">Z</span><b>Zyn Bot</b><span class="an-disc-tag">BOT</span><span class="muted an-disc-ch">${f.channelName ? "#" + esc(f.channelName) : "not published"}</span></div>
    <div class="an-embed" style="border-left-color:#5865f2">
      <div class="an-embed-title">${esc(title || "(no title)")}</div>
      ${desc ? `<div class="an-embed-body">${esc(desc).replace(/\n/g, "<br>")}</div>` : ""}
      <div class="an-embed-body muted" style="margin-top:8px;font-size:12px">Deselecciona una opcion para quitarte el rol.</div>
    </div>
    <div class="pn-select" aria-hidden="true"><span>Elige tus roles</span><span>⌄</span></div>
    ${opts.length ? `<ul class="pn-optlist">${opts.map((o) => `<li>${o.emoji ? esc(o.emoji) + " " : ""}<b>${esc(o.label || o.role_name || "role")}</b>${o.description ? `<span class="muted"> · ${esc(o.description)}</span>` : ""}</li>`).join("")}</ul>` : `<p class="muted an-disc-empty">No roles yet.</p>`}
    ${f.max_roles ? `<p class="muted" style="font-size:12px;margin:6px 0 0">Each person can pick up to ${esc(f.max_roles)}.</p>` : ""}
  </div>`;
}

PAGES["ss-panels"] = async (main) => {
  const TITLE = "Role Panels";
  const INTRO = "Build the role menus members use to pick their own roles, then publish them in a channel.";
  main.innerHTML = head(TITLE, INTRO) + `<div class="skeleton" aria-busy="true"><i></i><i></i><i></i></div>`;
  let caps = [];
  try { caps = (await G("/mod/me")).caps || []; } catch (e) { if (e.message !== "Signed out") main.innerHTML = head(TITLE, "") + `<div class="tablewrap">${empty("Couldn't load this page", e.message, "sstag")}</div>`; return; }
  if (!caps.includes("panels.view")) {
    main.innerHTML = head(TITLE, "") + `<div class="tablewrap">${empty("No access", "Your staff level can't open role panels. Ask an administrator.", "sstag")}</div>`;
    return;
  }

  const st = { data: null, view: "list", cur: null, opts: [], dirty: false, busy: false };
  const $ = (s) => main.querySelector(s);
  const can = () => (st.data && st.data.can) || { manage: false };
  const picker = () => (st.data && st.data.picker) || { channels: [], roles: [] };
  const lim = () => (st.data && st.data.limits) || { title: 200, description: 2000, label: 100, options: PN_MAX_OPTS, panels: 25 };
  const errMsg = (e) => (e && e.message) || "Something went wrong.";

  /* ------------------------------------------------ list */
  const rowHtml = (p) => {
    const bad = p.options.length - p.usable_options;
    return `<div class="listrow an-row" data-pid="${esc(p.id)}">
      <div class="an-main"><div><button type="button" class="an-open" data-open="${esc(p.id)}">${esc(p.title || "(no title)")}</button>
        ${p.published ? `<span class="pill an-sent">Published</span>` : `<span class="pill an-draft">Not published</span>`}</div>
        <div class="muted an-detail">${esc(p.options.length)} role${p.options.length === 1 ? "" : "s"}${p.max_roles ? ` · pick up to ${esc(p.max_roles)}` : ""}${p.published ? ` · ${p.channel_name ? "#" + esc(p.channel_name) : "channel no longer exists"}` : ""}</div>
        ${bad ? `<div class="an-err-line">${esc(bad)} role${bad === 1 ? " can't" : "s can't"} be offered to members (see inside).</div>` : ""}</div>
      <button type="button" class="btn small ghost" data-open="${esc(p.id)}">${can().manage ? "Edit" : "View"}</button></div>`;
  };
  const drawList = () => {
    const d = st.data;
    main.innerHTML = head(TITLE, INTRO) + `
      <div class="toolbar af-bar"><span class="muted">${esc(d.items.length)} of ${esc(lim().panels)} panels</span>${can().manage ? `<button class="btn primary" id="pn-new">New panel</button>` : ""}</div>
      ${can().manage ? "" : `<p class="muted an-note">You can see the panels but not change them. Your staff level doesn't include managing role panels.</p>`}
      ${d.items.length ? `<section class="group"><div class="rows">${d.items.map(rowHtml).join("")}</div></section>`
        : `<div class="tablewrap">${empty("No role panels yet", can().manage ? "Create the first one with New panel." : "Nothing has been created yet.", "sstag")}</div>`}`;
    st.view = "list";
  };
  const showList = async () => {
    st.cur = null; st.dirty = false;
    main.innerHTML = head(TITLE, INTRO) + `<div class="skeleton" aria-busy="true"><i></i><i></i><i></i></div>`;
    try { st.data = await G("/mod/panels"); drawList(); }
    catch (e) { if (e.message !== "Signed out") main.innerHTML = head(TITLE, "") + `<div class="tablewrap">${empty("Couldn't load role panels", e.message, "sstag")}</div>`; }
  };

  /* ------------------------------------------------ editor */
  const blank = () => ({ id: null, title: "", description: "", max_roles: 0, options: [], published: false, channel_id: null, channel_name: null });
  const roleOptsHtml = (cur) => {
    const rs = picker().roles;
    const known = rs.some((r) => r.id === cur);
    return `<option value="">Choose a role…</option>` + rs.map((r) => `<option value="${esc(r.id)}" ${r.id === cur ? "selected" : ""} ${r.problem && r.id !== cur ? "disabled" : ""}>${esc(r.name)}${r.problem ? " — " + esc(r.problem) : ""}</option>`).join("")
      + (cur && !known ? `<option value="${esc(cur)}" selected>(role no longer exists)</option>` : "");
  };
  const optRowHtml = (o, i, n, editable) => {
    const role = picker().roles.find((r) => r.id === o.role_id);
    const problem = o.problem || (role && role.problem && !o._new ? role.problem : null);
    return `<div class="pn-opt${o.usable === false ? " pn-bad" : ""}" data-i="${i}">
      <div class="pn-opt-main">
        <label class="an-field"><span>Role</span><select data-f="role_id" ${editable ? "" : "disabled"}>${roleOptsHtml(o.role_id)}</select></label>
        <label class="an-field"><span>Label</span><input type="text" data-f="label" maxlength="${lim().label}" value="${esc(o.label || "")}" placeholder="${esc((role && role.name) || o.role_name || "Same as the role")}" ${editable ? "" : "disabled"}></label>
        <label class="an-field"><span>Emoji</span><input type="text" data-f="emoji" maxlength="64" value="${esc(o.emoji || "")}" placeholder="🎮" ${editable ? "" : "disabled"}></label>
        <label class="an-field pn-wide"><span>Description</span><input type="text" data-f="description" maxlength="100" value="${esc(o.description || "")}" placeholder="Optional, shown under the label" ${editable ? "" : "disabled"}></label>
      </div>
      ${o.usable === false && problem ? `<p class="an-err-line">Members can't use this role: ${esc(problem)}. Remove it before publishing.</p>` : ""}
      ${editable ? `<div class="pn-opt-act"><button type="button" class="btn small ghost" data-move="-1" ${i === 0 ? "disabled" : ""} aria-label="Move up">↑</button><button type="button" class="btn small ghost" data-move="1" ${i === n - 1 ? "disabled" : ""} aria-label="Move down">↓</button><button type="button" class="btn small danger" data-rm>Remove</button></div>` : ""}
    </div>`;
  };
  const drawOpts = () => {
    const el = $("#pn-opts"); if (!el) return;
    const editable = can().manage;
    el.innerHTML = st.opts.length ? st.opts.map((o, i) => optRowHtml(o, i, st.opts.length, editable)).join("") : `<p class="muted an-note">No roles yet. Add the roles members can pick.</p>`;
    const add = $("#pn-add"); if (add) add.disabled = st.opts.length >= lim().options;
    refreshLive();
  };
  const formState = () => {
    const v = (id) => { const e = $(id); return e ? e.value : ""; };
    const mx = parseInt(v("#pn-max") || "0", 10);
    const ch = picker().channels.find((c) => c.id === v("#pn-channel"));
    return { title: v("#pn-title"), description: v("#pn-desc"), max_roles: Number.isFinite(mx) ? mx : 0, options: st.opts.map((o) => ({ ...o, role_name: (picker().roles.find((r) => r.id === o.role_id) || {}).name || o.role_name })),
      channel_id: v("#pn-channel"), channelName: ch ? ch.name : (st.cur && st.cur.published ? st.cur.channel_name : "") };
  };
  const payload = () => { const f = formState(); return { title: f.title, description: f.description || null, max_roles: f.max_roles,
    options: st.opts.map((o) => ({ role_id: o.role_id, label: (o.label || "").trim() || null, emoji: (o.emoji || "").trim() || null, description: (o.description || "").trim() || null })) }; };
  const warnings = (f, forPublish) => {
    const w = [];
    if (!f.title.trim()) w.push("Give the panel a title.");
    if (st.opts.some((o) => !o.role_id)) w.push("Choose a role for every row (or remove the empty one).");
    const ids = st.opts.map((o) => o.role_id).filter(Boolean);
    if (new Set(ids).size !== ids.length) w.push("The same role is in the panel twice.");
    if (f.max_roles < 0 || f.max_roles > lim().options) w.push(`"Pick up to" must be between 0 and ${lim().options}.`);
    if (forPublish) {
      if (!ids.length) w.push("Add at least one role before publishing.");
      const bad = st.opts.filter((o) => o.usable === false);
      if (bad.length) w.push(`Remove the role${bad.length === 1 ? "" : "s"} members can't use: ${bad.map((o) => o.role_name || o.role_id).join(", ")}.`);
      if (!f.channel_id) w.push("Choose the channel to publish in.");
      else { const ch = picker().channels.find((c) => c.id === f.channel_id); if (ch && !ch.can_send) w.push(`The bot can't post embeds in #${ch.name}.`); }
    }
    return w;
  };
  const refreshLive = () => {
    const pv = $("#pn-preview"); if (!pv) return;
    const f = formState();
    pv.innerHTML = pnPreviewHtml(f);
    $("#pn-tc").textContent = `${f.title.length}/${lim().title}`;
    $("#pn-dc").textContent = `${f.description.length}/${lim().description}`;
    const w = warnings(f, false); const el = $("#pn-warn"); el.innerHTML = w.map((x) => `<li>${esc(x)}</li>`).join(""); el.hidden = !w.length;
  };
  const setErr = (m) => { const el = $("#pn-err"); if (el) { el.textContent = m || ""; el.hidden = !m; } };
  const busy = (b) => { st.busy = b; main.querySelectorAll("[data-act]").forEach((x) => { x.disabled = b; }); };

  const drawEditor = (row) => {
    st.cur = row.id ? row : null; st.dirty = false; st.view = "edit";
    st.opts = row.options.map((o) => ({ role_id: pnId(o.role_id), label: o.label || "", emoji: o.emoji || "", description: o.description || "", usable: o.usable, problem: o.problem, role_name: o.role_name }));
    const m = can().manage, isNew = !row.id;
    const chOpts = `<option value="">Choose a channel…</option>` + picker().channels.map((c) => `<option value="${esc(c.id)}" ${c.id === row.channel_id ? "selected" : ""} ${c.can_send ? "" : "disabled"}>#${esc(c.name)}${c.can_send ? "" : " (bot can't post here)"}</option>`).join("");
    main.innerHTML = head(isNew ? "New role panel" : (row.title || "(no title)"), "") + `<div class="an-top"><button class="btn small ghost" id="pn-back">← All panels</button>${isNew ? "" : (row.published ? `<span class="pill an-sent">Published${row.channel_name ? " in #" + esc(row.channel_name) : ""}</span>` : `<span class="pill an-draft">Not published</span>`)}</div>
      <div class="an-grid">
        <form class="an-panel" id="pn-form" autocomplete="off" novalidate>
          ${m ? "" : `<p class="muted an-note" style="margin-top:0">Your staff level can't change role panels. This is a read-only view.</p>`}
          <label class="an-field"><span>Title <em class="muted an-count" id="pn-tc"></em></span><input type="text" id="pn-title" maxlength="${lim().title}" value="${esc(row.title)}" placeholder="Pick your roles" ${m ? "" : "disabled"}></label>
          <label class="an-field"><span>Description <em class="muted an-count" id="pn-dc"></em></span><textarea id="pn-desc" rows="3" maxlength="${lim().description}" placeholder="Optional text shown above the menu" ${m ? "" : "disabled"}>${esc(row.description || "")}</textarea></label>
          <label class="an-field"><span>Pick up to <em class="muted">(0 = as many as they like)</em></span><input type="number" id="pn-max" min="0" max="${lim().options}" value="${esc(row.max_roles || 0)}" ${m ? "" : "disabled"}></label>
          <h3 class="an-h">Roles <span class="muted">(${esc(lim().options)} at most)</span></h3>
          <div id="pn-opts"></div>
          ${m ? `<button type="button" class="btn small" id="pn-add">Add a role</button>` : ""}
          <p class="muted an-note">Only safe roles can be added: not @everyone, bot-managed, staff, or roles with moderation or admin permissions, and not above the bot's own role.</p>
          ${m ? `<label class="an-field"><span>Publish in channel</span><select id="pn-channel">${chOpts}</select></label>` : ""}
          <ul class="an-warn" id="pn-warn" role="status" hidden></ul>
          <p id="pn-err" role="alert" class="af-error" hidden></p>
          ${m ? `<div class="an-actions">
            <button type="button" class="btn" data-act id="pn-save">Save</button>
            <button type="button" class="btn primary" data-act id="pn-publish">${row.published ? "Save and re-publish" : "Save and publish"}</button>
            ${row.published ? `<button type="button" class="btn" data-act id="pn-unpublish">Unpublish</button>` : ""}
            ${isNew ? "" : `<button type="button" class="btn danger" data-act id="pn-del">Delete</button>`}
          </div>
          <p class="muted an-note">Saving doesn't change a message that is already in Discord. Publish again to update it (the old message is replaced).</p>` : ""}
        </form>
        <div class="an-panel an-sticky"><h3 class="an-h">Preview <span class="muted">(approximate)</span></h3><div id="pn-preview"></div></div>
      </div>`;
    drawOpts();
  };
  const openRow = async (id) => {
    main.innerHTML = head(TITLE, INTRO) + `<div class="skeleton" aria-busy="true"><i></i><i></i></div>`;
    try { drawEditor(await G(`/mod/panels/${encodeURIComponent(id)}`)); }
    catch (e) { if (e.message !== "Signed out") { toast(e.message, true); showList(); } }
  };

  /* ------------------------------------------------ actions */
  const saveRow = async () => {
    const body = payload();
    const row = st.cur ? await send("PUT", `/mod/panels/${st.cur.id}`, body) : await send("POST", "/mod/panels", body);
    st.cur = row; st.dirty = false; return row;
  };
  const doSave = async () => {
    setErr(null); const w = warnings(formState(), false); if (w.length) return setErr(w[0]);
    busy(true);
    try { const row = await saveRow(); toast("Panel saved"); drawEditor(row); }
    catch (e) { if (e.message !== "Signed out") setErr(errMsg(e)); }
    finally { busy(false); }
  };
  const doPublish = async () => {
    setErr(null); const f = formState(), w = warnings(f, true); if (w.length) return setErr(w[0]);
    const again = !!(st.cur && st.cur.published);
    const ok = await confirmDialog({ title: again ? "Re-publish this panel?" : "Publish this panel?", text: `Members will be able to pick roles from it in #${f.channelName || "the chosen channel"}.${again ? " The message already posted will be deleted and replaced." : ""}`, confirmLabel: again ? "Re-publish" : "Publish" });
    if (!ok) return;
    busy(true); let saved = null;
    try {
      saved = await saveRow();
      const row = await send("POST", `/mod/panels/${saved.id}/publish`, { channel_id: f.channel_id, confirm: true });
      toast("Panel published"); drawEditor(row);
    } catch (e) {
      if (e.message === "Signed out") return;
      const m = errMsg(e) + (saved ? " (Your changes were saved.)" : "");
      if (saved) { try { drawEditor(await G(`/mod/panels/${saved.id}`)); } catch (_) { /* keep what we have */ } }
      setErr(m);
    } finally { busy(false); }
  };
  const doUnpublish = async () => {
    setErr(null);
    const ok = await confirmDialog({ title: "Unpublish this panel?", text: "The message in Discord will be deleted. The panel stays here and can be published again.", confirmLabel: "Unpublish", danger: true });
    if (!ok) return;
    busy(true);
    try {
      const row = await send("POST", `/mod/panels/${st.cur.id}/unpublish`, {});
      toast(row.message_removed === false ? "Unpublished, but Discord kept the old message. Delete it by hand." : "Panel unpublished", row.message_removed === false); drawEditor(row);
    } catch (e) { if (e.message !== "Signed out") setErr(errMsg(e)); }
    finally { busy(false); }
  };
  const doDelete = async () => {
    setErr(null);
    const ok = await confirmDialog({ title: "Delete this panel?", text: st.cur.published ? "The panel and its message in Discord will be deleted. This can't be undone." : "This can't be undone.", confirmLabel: "Delete", danger: true });
    if (!ok) return;
    busy(true);
    try { await send("POST", `/mod/panels/${st.cur.id}/delete`, { confirm: true }); toast("Panel deleted"); await showList(); }
    catch (e) { if (e.message !== "Signed out") setErr(errMsg(e)); }
    finally { busy(false); }
  };
  const doBack = async () => {
    if (st.dirty && !(await confirmDialog({ title: "Discard your changes?", text: "You have changes that are not saved.", confirmLabel: "Discard", danger: true }))) return;
    await showList();
  };

  /* ------------------------------------------------ events */
  main.addEventListener("click", guard(async (e) => {
    const t = e.target;
    const open = t.closest("[data-open]"); if (open) return openRow(open.dataset.open);
    if (t.closest("#pn-new")) return drawEditor(blank());
    if (t.closest("#pn-back")) return doBack();
    const row = t.closest(".pn-opt");
    if (row && t.closest("[data-rm]")) { st.opts.splice(+row.dataset.i, 1); st.dirty = true; return drawOpts(); }
    if (row && t.closest("[data-move]")) { const i = +row.dataset.i, j = i + +t.closest("[data-move]").dataset.move; if (j >= 0 && j < st.opts.length) { [st.opts[i], st.opts[j]] = [st.opts[j], st.opts[i]]; st.dirty = true; drawOpts(); } return; }
    if (t.closest("#pn-add")) { if (st.opts.length < lim().options) { st.opts.push({ role_id: "", label: "", emoji: "", description: "", _new: true }); st.dirty = true; drawOpts(); } return; }
    if (st.busy) return;
    if (t.closest("#pn-save")) return doSave();
    if (t.closest("#pn-publish")) return doPublish();
    if (t.closest("#pn-unpublish")) return doUnpublish();
    if (t.closest("#pn-del")) return doDelete();
  }));
  const onField = (e) => {
    if (!e.target.closest("#pn-form")) return;
    st.dirty = true;
    const row = e.target.closest(".pn-opt"), f = e.target.dataset && e.target.dataset.f;
    if (row && f) {
      const o = st.opts[+row.dataset.i]; o[f] = e.target.value;
      if (f === "role_id") { o.usable = undefined; o.problem = null; o._new = true; }
    }
    refreshLive();
  };
  main.addEventListener("input", onField);
  main.addEventListener("change", onField);
  main.addEventListener("submit", (e) => e.preventDefault());

  await showList();
};
