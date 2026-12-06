/* ===================================================================
   Onboarding roles (Feature 4, Stage 4B). Loaded after roles.js; uses app.js helpers (PAGES, head, G, send, ico, esc, empty, toast, guard, confirmDialog).
   Staff only. Needs capability onboarding.view (read) / onboarding.manage (write, Administrator). Three lists: roles given on join,
   roles given only after verification, roles taken away after verification. The verification role itself is read-only here.
   The server checks every role (safety rule, lists, limits); this page mirrors the rules for early feedback. Every value is escaped.
   =================================================================== */
const OB_LISTS = [
  { key: "join_roles", kind: "add", title: "When someone joins", text: "Given automatically the moment a person joins (not to bots).", empty: "No role is given on join." },
  { key: "verified_add", kind: "add", title: "After verification: give", text: "Given only once the member passes verification, on top of the verification role.", empty: "No extra role is given after verification." },
  { key: "verified_remove", kind: "remove", title: "After verification: take away", text: "Taken away once the member passes verification, for example an \"Unverified\" role.", empty: "No role is taken away after verification." },
];

PAGES["onboarding"] = async (main) => {
  const TITLE = "Onboarding";
  const INTRO = "Choose which roles new members get when they join and when they verify.";
  main.innerHTML = head(TITLE, INTRO) + `<div class="skeleton" aria-busy="true"><i></i><i></i><i></i></div>`;
  let caps = [];
  try { caps = (await G("/mod/me")).caps || []; } catch (e) { if (e.message !== "Signed out") main.innerHTML = head(TITLE, "") + `<div class="tablewrap">${empty("Couldn't load this page", e.message, "users")}</div>`; return; }
  if (!caps.includes("onboarding.view")) {
    main.innerHTML = head(TITLE, "") + `<div class="tablewrap">${empty("No access", "Your staff level can't open the onboarding settings. Ask an administrator.", "users")}</div>`;
    return;
  }

  const st = { data: null, sel: {}, dirty: false, busy: false };
  const pg = { filter: "incomplete", page: 1, data: null, err: null, loading: false };
  const $ = (s) => main.querySelector(s);
  const can = () => !!(st.data && st.data.can && st.data.can.manage);
  const per = () => (st.data && st.data.limits && st.data.limits.per_list) || 5;
  const pickerRoles = () => (st.data && st.data.picker) || [];
  const errMsg = (e) => (e && e.message) || "Something went wrong.";
  const load = (d) => {
    if (!d || !Array.isArray(d.join_roles) || !Array.isArray(d.verified_add) || !Array.isArray(d.verified_remove)) throw new Error("The server sent an unexpected answer.");
    st.data = d; st.dirty = false;
    st.sel = {}; for (const l of OB_LISTS) st.sel[l.key] = d[l.key].map((r) => ({ id: String(r.id), name: r.name, problem: r.problem, saved: true }));
  };

  const chipHtml = (l, r, i) => `<li class="ob-chip${r.problem && r.saved ? " ob-bad" : ""}" data-list="${esc(l.key)}" data-i="${i}">
      <span class="ob-chip-name">${r.name ? esc(r.name) : "a deleted role"}</span>
      ${r.problem && r.saved ? `<span class="pill an-draft" title="${esc(r.problem)}">${esc(r.problem)}</span>` : ""}
      ${can() ? `<button type="button" class="btn small ghost" data-rm aria-label="Remove ${esc(r.name || "this role")}">Remove</button>` : ""}</li>`;
  const optsHtml = (l) => {
    const taken = new Set(Object.values(st.sel).flat().map((r) => r.id));
    const vid = st.data.verification && st.data.verification.role_id;
    return `<option value="">Add a role…</option>` + pickerRoles().map((r) => {
      const why = l.kind === "remove" ? r.problem_remove : r.problem_add;
      const used = taken.has(r.id) ? "already in a list" : (r.id === vid ? "the verification role" : null);
      const reason = why || used;
      return `<option value="${esc(r.id)}" ${reason ? "disabled" : ""}>${esc(r.name)}${reason ? " — " + esc(reason) : ""}</option>`;
    }).join("");
  };
  const cardHtml = (l) => {
    const rows = st.sel[l.key];
    return `<section class="an-panel ob-card" data-card="${esc(l.key)}">
      <h3 class="an-h">${esc(l.title)} <span class="muted">(${rows.length}/${per()})</span></h3>
      <p class="muted an-note" style="margin-top:0">${esc(l.text)}</p>
      ${rows.length ? `<ul class="ob-chips">${rows.map((r, i) => chipHtml(l, r, i)).join("")}</ul>` : `<p class="muted an-note">${esc(l.empty)}</p>`}
      ${can() ? `<label class="an-field"><span>Add</span><select data-add="${esc(l.key)}" ${rows.length >= per() ? "disabled" : ""}>${optsHtml(l)}</select></label>
        ${rows.length >= per() ? `<p class="muted an-note">At most ${per()} roles per list.</p>` : ""}` : ""}
    </section>`;
  };
  const verifHtml = () => {
    const v = st.data.verification || {};
    return `<section class="an-panel ob-card" id="ob-verif"><h3 class="an-h">Verification role</h3>
      ${v.configured ? `<p>Members get <b>${v.role_name ? esc(v.role_name) : "a deleted role"}</b> when they verify${v.captcha ? " (with a code check)" : ""}. ${v.published ? "" : `<span class="pill an-draft">Panel not posted</span>`}</p>
        ${v.role_name ? "" : `<p class="an-err-line">That role no longer exists. Set it again with /verificacion configurar.</p>`}`
        : `<p class="muted">Verification isn't set up, so the "after verification" lists never apply. Set it up in Discord with /verificacion configurar.</p>`}
      <p class="muted an-note">The verification role itself is changed in Discord, not here.</p></section>`;
  };
  /* Feature 4C: members who still have an open onboarding step (read-only, from the server; nothing is changed from here). */
  const progressHtml = () => {
    const d = pg.data;
    if (pg.err) return `<h3 class="an-h">Members still onboarding</h3><p class="an-err-line" role="alert" id="ob-prog-err">${esc(pg.err)}</p><button type="button" class="btn small" id="ob-prog-retry">Try again</button>`;
    if (!d) return `<h3 class="an-h">Members still onboarding</h3><p class="muted an-note" aria-busy="true">Loading…</p>`;
    const c = d.counts || {}, num = (v) => (v === null || v === undefined ? "—" : esc(v));
    const pages = Math.max(1, Math.ceil((d.total || 0) / (d.page_size || 25)));
    if (!d.configured) return `<h3 class="an-h">Members still onboarding</h3><p class="muted" id="ob-prog-off">Nothing to track yet: no welcome role and no verification role are set up.</p>`;
    const rows = d.items.map((m) => `<tr data-member="${esc(m.id)}"><td data-label="Member"><b>${esc(m.display_name || m.name)}</b><div class="muted">${esc(m.name)}</div></td>
      <td data-label="Joined">${esc(when(m.joined_at))}</td><td data-label="Still to do">${m.missing.map((s) => `<span class="pill warn">${esc(s.label)}</span>`).join(" ")}</td></tr>`).join("");
    return `<h3 class="an-h">Members still onboarding</h3>
      <p class="muted an-note" style="margin-top:0">Read-only. Worked out from each member's roles right now, oldest join first. Bots are not counted.</p>
      <div class="ob-prog-stats" id="ob-prog-stats"><span>Members <b>${num(c.members)}</b></span><span>Verified <b>${num(c.verified)}</b></span><span>Not verified <b>${num(c.not_verified)}</b></span><span>Not verified for over 24 h <b>${num(c.not_verified_24h)}</b></span><span>With an open step <b>${num(c.incomplete)}</b></span></div>
      <label class="an-field"><span>Show</span><select id="ob-prog-filter"><option value="incomplete" ${pg.filter === "incomplete" ? "selected" : ""}>Anyone with an open step</option>
        <option value="not_verified" ${pg.filter === "not_verified" ? "selected" : ""} ${d.verification_configured ? "" : "disabled"}>Not verified yet${d.verification_configured ? "" : " (no verification role)"}</option></select></label>
      ${d.items.length ? `<div class="tablewrap"><table id="ob-prog-table"><thead><tr><th>Member</th><th>Joined</th><th>Still to do</th></tr></thead><tbody>${rows}</tbody></table></div>`
        : `<p class="muted" id="ob-prog-none">Nobody has an open step.</p>`}
      <div class="an-actions"><button type="button" class="btn small" id="ob-prog-prev" ${pg.page <= 1 ? "disabled" : ""}>Previous</button>
        <span class="muted" id="ob-prog-page">Page ${esc(pg.page)} of ${esc(pages)} · ${esc(d.total)} member${d.total === 1 ? "" : "s"}</span>
        <button type="button" class="btn small" id="ob-prog-next" ${pg.page >= pages ? "disabled" : ""}>Next</button></div>`;
  };
  const paintProgress = () => { const el = $("#ob-progress"); if (el) el.innerHTML = progressHtml(); };
  const loadProgress = async () => {
    pg.loading = true;
    try {
      const d = await G(`/mod/onboarding/progress?filter=${encodeURIComponent(pg.filter)}&page=${pg.page}`);
      if (!d || !Array.isArray(d.items) || !d.counts) throw new Error("The server sent an unexpected answer.");
      pg.data = d; pg.err = null;
    } catch (e) { if (e.message === "Signed out") return; pg.err = errMsg(e); pg.data = null; }
    pg.loading = false; paintProgress();
  };

  const draw = () => {
    main.innerHTML = head(TITLE, INTRO) + `
      ${can() ? "" : `<p class="muted an-note">You can see these settings but not change them. Only administrators can.</p>`}
      <div class="ob-grid">${OB_LISTS.map(cardHtml).join("")}${verifHtml()}</div>
      <section class="an-panel ob-card ob-prog" id="ob-progress">${progressHtml()}</section>
      <p id="ob-err" role="alert" class="af-error" hidden></p>
      ${can() ? `<div class="an-actions"><button type="button" class="btn primary" id="ob-save" data-act ${st.dirty ? "" : "disabled"}>Save changes</button>
        <button type="button" class="btn" id="ob-reset" data-act ${st.dirty ? "" : "disabled"}>Discard changes</button></div>
        <p class="muted an-note">Applies to people who join or verify from now on. Roles of existing members don't change. Only safe roles can be chosen: not @everyone, bot-managed, staff, or roles with moderation or admin permissions, and not above the bot's own role.</p>` : ""}`;
  };
  const setErr = (m) => { const el = $("#ob-err"); if (el) { el.textContent = m || ""; el.hidden = !m; } };
  const busy = (b) => { st.busy = b; main.querySelectorAll("[data-act]").forEach((x) => { x.disabled = b || (!st.dirty && (x.id === "ob-save" || x.id === "ob-reset")); }); };
  const payload = () => { const o = {}; for (const l of OB_LISTS) o[l.key] = st.sel[l.key].map((r) => r.id); return o; };

  const doSave = async () => {
    setErr(null); busy(true);
    try { load(await send("PUT", "/mod/onboarding", payload())); pg.page = 1; draw(); toast("Onboarding saved"); loadProgress(); }
    catch (e) { if (e.message !== "Signed out") setErr(errMsg(e)); busy(false); }
  };
  const doReset = async () => {
    if (st.dirty && !(await confirmDialog({ title: "Discard your changes?", text: "The lists go back to what is saved.", confirmLabel: "Discard", danger: true }))) return;
    load(st.data); draw();
  };

  main.addEventListener("click", guard(async (e) => {
    const t = e.target;
    if (st.busy) return;
    const chip = t.closest(".ob-chip");
    if (chip && t.closest("[data-rm]")) { st.sel[chip.dataset.list].splice(+chip.dataset.i, 1); st.dirty = true; return draw(); }
    if (t.closest("#ob-save")) return doSave();
    if (t.closest("#ob-reset")) return doReset();
    if (t.closest("#ob-prog-retry")) { pg.err = null; paintProgress(); return loadProgress(); }
    if (t.closest("#ob-prog-prev") && pg.page > 1) { pg.page -= 1; return loadProgress(); }
    if (t.closest("#ob-prog-next")) { pg.page += 1; return loadProgress(); }
  }));
  main.addEventListener("change", (e) => {
    const pf = e.target.closest("#ob-prog-filter");
    if (pf) { pg.filter = pf.value; pg.page = 1; loadProgress(); return; }
    const sel = e.target.closest("select[data-add]");
    if (!sel || !sel.value) return;
    const key = sel.dataset.add, r = pickerRoles().find((x) => x.id === sel.value);
    if (!r || st.sel[key].length >= per()) return;
    st.sel[key].push({ id: r.id, name: r.name, problem: null, saved: false }); st.dirty = true; draw();
  });

  try { load(await G("/mod/onboarding")); draw(); loadProgress(); }
  catch (e) { if (e.message !== "Signed out") main.innerHTML = head(TITLE, "") + `<div class="tablewrap">${empty("Couldn't load the onboarding settings", errMsg(e), "users")}</div>`; }
};
