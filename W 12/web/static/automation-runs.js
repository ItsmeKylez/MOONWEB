/* ===================================================================
   Automation run history (Feature 6, Stage 6D). Loaded after automations.js; uses app.js helpers (PAGES, head, G, esc, empty, when).
   Staff only, READ-ONLY: needs automations.view (Moderator and up). Shows which rules need attention (off with a reason, or failing),
   24 h counts, and a filtered, paged list of runs. Runs hold ids, event kind, result and a short note, never message text. Every value is escaped.
   =================================================================== */
const AR_STATUS = { ok: ["Done", "an-sent"], failed: ["Failed", "ar-bad"], rate_limited: ["Skipped (limit)", "warn"] };
const AR_EVENT = { member_joined: "Joined", member_verified: "Verified", role_added: "Role given", role_removed: "Role removed", join: "Joined", verified: "Verified", role_add: "Role given", role_remove: "Role removed" };

PAGES["automation-runs"] = async (main) => {
  const TITLE = "Run History";
  const INTRO = "What your automations did, and which ones need attention.";
  main.innerHTML = head(TITLE, INTRO) + `<div class="skeleton" aria-busy="true"><i></i><i></i><i></i></div>`;
  let caps = [];
  try { caps = (await G("/mod/me")).caps || []; } catch (e) { if (e.message !== "Signed out") main.innerHTML = head(TITLE, "") + `<div class="tablewrap">${empty("Couldn't load this page", e.message, "bolt")}</div>`; return; }
  if (!caps.includes("automations.view")) {
    main.innerHTML = head(TITLE, "") + `<div class="tablewrap">${empty("No access", "Your staff level can't open automations. Ask an administrator.", "bolt")}</div>`;
    return;
  }
  const st = { d: null, rule: "", status: "", page: 1, err: null, busy: false };
  const $ = (s) => main.querySelector(s);
  const ruleName = (id) => { const r = (st.d.rules || []).find((x) => x.id === id); return r ? r.name : "a deleted automation"; };

  const attention = () => (st.d.rules || []).filter((r) => r.disabled_reason || r.consecutive_failures);
  const attHtml = () => {
    const a = attention();
    if (!a.length) return `<p class="muted an-note" id="ar-ok">No automation needs attention.</p>`;
    return `<ul class="au-list" id="ar-attention">${a.map((r) => `<li class="au-item" data-attn="${esc(r.id)}"><div class="au-rule-head"><b class="au-name">${esc(r.name)}</b>
      <span class="pill ${r.enabled ? "an-sent" : "an-draft"}">${r.enabled ? "On" : "Off"}</span></div>
      ${r.disabled_reason ? `<p class="an-err-line au-reason">${esc(r.disabled_reason)}</p>` : ""}
      ${r.consecutive_failures ? `<p class="muted an-note">${esc(r.consecutive_failures)} failed run${r.consecutive_failures === 1 ? "" : "s"} in a row${r.enabled ? ` (it turns itself off after ${esc(st.d.auto_disable_after || 5)})` : ""}.</p>` : ""}
      </li>`).join("")}</ul>`;
  };
  const rowsHtml = () => st.d.items.map((r) => {
    const [label, cls] = AR_STATUS[r.status] || [r.status, ""];
    const who = r.user_id ? ((st.d.names || {})[r.user_id] || "Member " + r.user_id) : "—";
    return `<tr data-run="${esc(r.id)}"><td data-label="When">${esc(when(r.created_at))}</td><td data-label="Automation">${esc(ruleName(r.automation_id))}</td>
      <td data-label="Member">${esc(who)}</td><td data-label="Event">${esc(AR_EVENT[r.trigger] || r.trigger)}</td>
      <td data-label="Result"><span class="pill ${cls}">${esc(label)}</span></td><td data-label="Details">${esc(r.detail || "")}</td></tr>`;
  }).join("");
  const draw = () => {
    const d = st.d, c = d.counts_24h || {}, pages = Math.max(1, Math.ceil((d.total || 0) / (d.page_size || 25)));
    main.innerHTML = head(TITLE, INTRO) + `
      <p id="ar-err" role="alert" class="af-error" ${st.err ? "" : "hidden"}>${esc(st.err || "")}</p>
      <section class="an-panel" id="ar-top"><h3 class="an-h">Needs attention</h3>${attHtml()}
        <p class="ob-prog-stats" id="ar-counts"><span>Last 24 hours:</span> <span>Done <b>${esc(c.ok || 0)}</b></span><span>Failed <b>${esc(c.failed || 0)}</b></span><span>Skipped (limit) <b>${esc(c.rate_limited || 0)}</b></span></p></section>
      <section class="an-panel ar-list"><h3 class="an-h">Runs</h3>
        <div class="au-item-row"><label class="an-field"><span>Automation</span><select id="ar-rule"><option value="">All automations</option>${(d.rules || []).map((r) => `<option value="${esc(r.id)}" ${String(r.id) === st.rule ? "selected" : ""}>${esc(r.name)}</option>`).join("")}</select></label>
          <label class="an-field"><span>Result</span><select id="ar-status"><option value="">All results</option>${Object.entries(AR_STATUS).map(([k, v]) => `<option value="${esc(k)}" ${k === st.status ? "selected" : ""}>${esc(v[0])}</option>`).join("")}</select></label>
          <button type="button" class="btn small" id="ar-refresh">Refresh</button></div>
        ${d.items.length ? `<div class="tablewrap"><table id="ar-table"><thead><tr><th>When</th><th>Automation</th><th>Member</th><th>Event</th><th>Result</th><th>Details</th></tr></thead><tbody>${rowsHtml()}</tbody></table></div>`
          : `<div class="tablewrap" id="ar-none">${empty("No runs", st.rule || st.status ? "Nothing matches these filters." : "No automation has run yet.", "bolt")}</div>`}
        <div class="an-actions"><button type="button" class="btn small" id="ar-prev" ${st.page <= 1 ? "disabled" : ""}>Previous</button>
          <span class="muted" id="ar-page">Page ${esc(st.page)} of ${esc(pages)} · ${esc(d.total)} run${d.total === 1 ? "" : "s"}</span>
          <button type="button" class="btn small" id="ar-next" ${st.page >= pages ? "disabled" : ""}>Next</button></div>
        <p class="muted an-note">Runs are kept for 30 days. They never contain message text.</p></section>`;
  };
  const load = async () => {
    if (st.busy) return; st.busy = true;
    try {
      const qs = `?page=${st.page}${st.rule ? "&rule=" + encodeURIComponent(st.rule) : ""}${st.status ? "&status=" + encodeURIComponent(st.status) : ""}`;
      const d = await G("/mod/automations/runs" + qs);
      if (!d || !Array.isArray(d.items) || !Array.isArray(d.rules) || typeof d.total !== "number") throw new Error("The server sent an unexpected answer.");
      st.d = d; st.err = null;
    } catch (e) { if (e.message === "Signed out") { st.busy = false; return; } st.err = e.message || "Something went wrong."; if (!st.d) { st.busy = false; main.innerHTML = head(TITLE, "") + `<div class="tablewrap">${empty("Couldn't load run history", st.err, "bolt")}</div>`; return; } }
    st.busy = false; draw();
  };
  main.addEventListener("change", (e) => {
    if (e.target.id === "ar-rule") { st.rule = e.target.value; st.page = 1; load(); }
    else if (e.target.id === "ar-status") { st.status = e.target.value; st.page = 1; load(); }
  });
  main.addEventListener("click", (e) => {
    const t = e.target;
    if (t.closest("#ar-refresh")) load();
    else if (t.closest("#ar-prev") && st.page > 1) { st.page -= 1; load(); }
    else if (t.closest("#ar-next")) { st.page += 1; load(); }
  });
  await load();
};
