/* ===================================================================
   Role Management Center (Feature 5, Stage 5B). Loaded after panels.js; uses app.js helpers (PAGES, head, G, ico, esc, when, empty).
   Staff only. Needs capability roles.view. READ-ONLY: it only calls GET (roles, members); "Change this role" is a plain link that pre-fills Moderation Actions (5C-link); the only write here is "Cancel timer" on a temporary role (5E-b).
   The server decides everything (risks, which roles are unsafe); this page only shows, filters and sorts. Every value is escaped.
   =================================================================== */
const RL_FILTERS = [
  ["all", "All roles"], ["risky", "With risks"], ["danger", "Dangerous permissions"], ["panel", "In a panel"],
  ["requests", "Open requests"], ["staff", "Staff roles"], ["managed", "Managed by an integration"], ["blocked", "Can't be self-assigned"],
];
const RL_SEV = { high: "High", medium: "Medium", low: "Low" };
const rlColour = (c) => (typeof c === "string" && /^#[0-9a-f]{6}$/i.test(c) ? c : null);
const rlPlural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;

PAGES["roles"] = async (main) => {
  const TITLE = "Roles";
  const INTRO = "See every role in the server, how many people have it, and which ones are risky. This page only shows information.";
  main.innerHTML = head(TITLE, INTRO) + `<div class="skeleton" aria-busy="true"><i></i><i></i><i></i></div>`;
  let caps = [];
  try { caps = (await G("/mod/me")).caps || []; } catch (e) { if (e.message !== "Signed out") main.innerHTML = head(TITLE, "") + `<div class="tablewrap">${empty("Couldn't load this page", e.message, "sstag")}</div>`; return; }
  if (!caps.includes("roles.view")) {
    main.innerHTML = head(TITLE, "") + `<div class="tablewrap">${empty("No access", "Your staff level can't open the role overview. Ask an administrator.", "sstag")}</div>`;
    return;
  }
  const canChange = caps.includes("actions.high");   // only a hint to show the link; Moderation Actions + the server check again
  const st = { data: null, q: "", f: "all", sev: "all", focus: null, temp: null, tempErr: null };
  const $ = (s) => main.querySelector(s);

  const riskIds = () => { const m = new Map(); for (const r of st.data.risks) { const k = String(r.role_id); if (!m.has(k)) m.set(k, []); m.get(k).push(r); } return m; };
  const matches = (r, risks) => {
    if (st.focus) return r.id === st.focus;
    const q = st.q.trim().toLowerCase();
    if (q && !r.name.toLowerCase().includes(q) && r.id !== q) return false;
    switch (st.f) {
      case "risky": return risks.has(r.id);
      case "danger": return r.dangerous.length > 0;
      case "panel": return r.panels.length > 0;
      case "requests": return r.open_requests > 0;
      case "staff": return !!r.tier;
      case "managed": return r.managed;
      case "blocked": return !r.default && !!r.self_assign_blocked;
      default: return true;
    }
  };

  const riskHtml = (x) => `<div class="listrow rl-risk" data-sev="${esc(x.severity)}">
      <span class="pill rl-sev-${esc(x.severity)}">${esc(RL_SEV[x.severity] || x.severity)}</span>
      <div class="an-main"><div>${esc(x.message)}</div>
        <div class="muted an-detail">${x.role_name ? `Role: <button type="button" class="an-open rl-jump" data-role="${esc(x.role_id)}">${esc(x.role_name)}</button>` : "Role no longer exists"}</div></div></div>`;

  const roleHtml = (r, risks) => {
    const col = rlColour(r.colour), rk = risks.get(r.id) || [];
    const pills = [
      r.default ? `<span class="pill an-draft">Everyone</span>` : "",
      r.managed ? `<span class="pill an-draft">Integration</span>` : "",
      r.tier ? `<span class="pill an-scheduled">Staff: ${esc(r.tier)}</span>` : "",
      r.dangerous.length ? `<span class="pill rl-sev-high">${esc(r.dangerous.length)} dangerous permission${r.dangerous.length === 1 ? "" : "s"}</span>` : "",
      r.above_bot && !r.default ? `<span class="pill rl-sev-medium">Above the bot</span>` : "",
    ].join("");
    const lines = [
      `${esc(rlPlural(r.members, "member"))}${r.default ? " (everyone)" : ""}`,
      r.hoist ? "shown separately" : "", r.mentionable ? "mentionable" : "",
      r.open_requests ? `${esc(rlPlural(r.open_requests, "open request"))}` : "",
    ].filter(Boolean).join(" · ");
    return `<div class="listrow an-row rl-row" data-rid="${esc(r.id)}">
      <i class="rl-dot" ${col ? `style="background:${col}"` : ""} aria-hidden="true"></i>
      <div class="an-main"><div><b>${esc(r.name)}</b> ${pills}</div>
        <div class="muted an-detail">${lines}</div>
        ${r.dangerous.length ? `<div class="muted an-detail">Permissions: ${r.dangerous.map(esc).join(", ")}</div>` : ""}
        ${r.uses.length ? `<div class="muted an-detail">Used for: ${r.uses.map(esc).join(", ")}</div>` : ""}
        ${r.panels.length ? `<div class="muted an-detail">In panel${r.panels.length === 1 ? "" : "s"}: ${r.panels.map((p) => esc(p.title || "(no title)")).join(", ")}</div>` : ""}
        ${r.self_assign_blocked && !r.default ? `<div class="muted an-detail">Can't be self-assigned: ${esc(r.self_assign_blocked)}</div>` : ""}
        ${rk.length ? `<div class="an-err-line">${esc(rlPlural(rk.length, "risk"))} found (see the list above).</div>` : ""}</div>
      ${r.default ? "" : `<span class="rl-btns">${canChange && !r.managed ? `<a class="btn small ghost rl-change" href="#/${esc(S.gid)}/mod-actions?action=role_add&role=${esc(r.id)}" aria-label="Change members of ${esc(r.name)} in Moderation Actions">Change this role</a>` : ""}<button type="button" class="btn small ghost rl-members" data-role="${esc(r.id)}" aria-label="Show members with ${esc(r.name)}">Members</button></span>`}</div>`;
  };

  /* ------------------------------------------------ temporary roles (5E-b): GET /mod/temp-roles, cancel = POST /mod/temp-roles/{id}/cancel (needs actions.high) */
  const tempRow = (x) => `<div class="listrow an-row rl-trow" data-tid="${esc(x.id)}">
      <div class="an-main"><div><a class="linklike" href="#/${esc(S.gid)}/mod-members/${esc(x.user_id)}">${esc(x.member_name || x.user_id)}</a>
          ${x.in_server ? "" : `<span class="pill an-draft">Left the server</span>`} has <b>${x.role_name ? esc(x.role_name) : "a deleted role"}</b></div>
        <div class="muted an-detail">Role is taken back ${esc(when(x.expires_at))}${x.expires_at <= Date.now() / 1000 ? " (due now, the bot removes it within a minute)" : ""}</div></div>
      ${canChange ? `<button type="button" class="btn small ghost rl-tcancel" data-tid="${esc(x.id)}" aria-label="Cancel the timer for ${esc(x.member_name || x.user_id)}">Cancel timer</button>` : ""}</div>`;
  const tempHtml = () => `<section class="group" id="rl-temp"><h3 class="rl-h">Temporary roles</h3>
      ${st.tempErr ? `<p class="muted an-note" id="rl-temp-err">Couldn't load the temporary roles: ${esc(st.tempErr)}</p>`
        : st.temp.items.length ? `<p class="muted an-note">${esc(rlPlural(st.temp.total, "timer"))}. When the time is up the bot takes the role back. "Cancel timer" keeps the role on the member for good.</p><div class="rows" id="rl-trows">${st.temp.items.map(tempRow).join("")}</div>`
          : `<div class="tablewrap">${empty("No temporary roles", "Give one from Moderation Actions: Add a role, with a duration.", "sstag")}</div>`}
    </section>`;
  const cancelTimer = guard(async (id) => {
    const x = st.temp.items.find((t) => String(t.id) === String(id)); if (!x) return;
    const ok = await confirmDialog({ title: "Cancel this timer?", text: `${x.member_name || x.user_id} keeps ${x.role_name || "the role"} permanently. The change is recorded in the audit log.`, confirmLabel: "Cancel timer" });
    if (!ok) return;
    await send("POST", `/mod/temp-roles/${encodeURIComponent(id)}/cancel`, {});
    toast("Timer cancelled. The role stays.");
    await loadTemp(); draw();
  });
  async function loadTemp() {
    try { const d = await G("/mod/temp-roles"); if (!d || !Array.isArray(d.items)) throw new Error("Unexpected answer from the server."); st.temp = d; st.tempErr = null; } catch (e) { if (e.message === "Signed out") throw e; st.temp = null; st.tempErr = e.message; }
  }

  const draw = () => {
    const d = st.data, s = d.summary, risks = riskIds();
    const shownRisks = d.risks.filter((x) => st.sev === "all" || x.severity === st.sev);
    const rows = d.roles.filter((r) => matches(r, risks));
    const keepQ = $("#rl-q") ? $("#rl-q").value : st.q;
    main.innerHTML = head(TITLE, INTRO) + `
      <div class="toolbar af-bar" id="rl-sum"><span class="muted">${esc(rlPlural(s.roles, "role"))} · ${esc(s.members_known)} member${s.members_known === 1 ? "" : "s"} known</span>
        <span class="muted">Risks: ${esc(s.risks.high)} high, ${esc(s.risks.medium)} medium, ${esc(s.risks.low)} low</span>
        <span class="muted">Checked ${esc(when(s.generated_at))}</span><button class="btn small ghost" id="rl-refresh" type="button">Refresh</button></div>
      ${s.members_complete ? "" : `<p class="muted an-note" id="rl-partial">The bot has not loaded every member yet, so member counts can be too low, and unused roles are not listed.</p>`}
      <section class="group"><h3 class="rl-h">Risks</h3>
        <div class="toolbar af-bar"><select id="rl-sev" aria-label="Filter risks by severity">${[["all", "All severities"], ["high", "High"], ["medium", "Medium"], ["low", "Low"]].map(([v, l]) => `<option value="${v}" ${st.sev === v ? "selected" : ""}>${l}</option>`).join("")}</select></div>
        ${shownRisks.length ? `<div class="rows" id="rl-risks">${shownRisks.map(riskHtml).join("")}</div>`
          : `<div class="tablewrap">${empty(d.risks.length ? "No risks with this severity" : "No risks found", d.risks.length ? "Choose another severity to see the rest." : "No role in this server needs attention right now.", "shield")}</div>`}
      </section>
      ${tempHtml()}
      <section class="group"><h3 class="rl-h">All roles</h3>
        <div class="toolbar af-bar">
          <input id="rl-q" type="text" maxlength="100" placeholder="Search by name or ID" aria-label="Search roles" autocomplete="off" value="${esc(keepQ)}">
          <select id="rl-f" aria-label="Filter roles">${RL_FILTERS.map(([v, l]) => `<option value="${v}" ${st.f === v ? "selected" : ""}>${l}</option>`).join("")}</select>
          ${st.focus ? `<button class="btn small ghost" id="rl-clear" type="button">Show all roles</button>` : ""}
          <span class="muted" id="rl-count">${esc(rows.length)} of ${esc(d.roles.length)}</span></div>
        ${rows.length ? `<div class="rows" id="rl-rows">${rows.map((r) => roleHtml(r, risks)).join("")}</div>`
          : `<div class="tablewrap">${empty("No roles match", "Change the search or the filter.", "sstag")}</div>`}
      </section>`;
    wire();
  };

  const wire = () => {
    const q = $("#rl-q");
    q.addEventListener("input", () => { st.q = q.value; st.focus = null; const pos = q.selectionStart; draw(); const n = $("#rl-q"); n.focus(); try { n.setSelectionRange(pos, pos); } catch (e) { /* ignore */ } });
    $("#rl-f").addEventListener("change", (e) => { st.f = e.target.value; st.focus = null; draw(); });
    $("#rl-sev").addEventListener("change", (e) => { st.sev = e.target.value; draw(); });
    const clr = $("#rl-clear"); if (clr) clr.addEventListener("click", () => { st.focus = null; draw(); });
    $("#rl-refresh").addEventListener("click", load);
    main.querySelectorAll(".rl-tcancel").forEach((b) => b.addEventListener("click", () => cancelTimer(b.dataset.tid)));
    main.querySelectorAll(".rl-members").forEach((b) => b.addEventListener("click", () => showMembers(b.dataset.role)));
    main.querySelectorAll(".rl-jump").forEach((b) => b.addEventListener("click", () => { st.focus = b.dataset.role; draw(); const t = $("#rl-rows"); if (t) t.scrollIntoView({ block: "nearest" }); }));
  };

  /* ------------------------------------------------ members of one role (read-only, GET /mod/roles/{id}/members) */
  const mv = { rid: null, q: "", page: 1, data: null, seq: 0, timer: null };
  const memberHtml = (m) => `<div class="listrow rl-mrow">
      <div class="an-main"><div><a class="linklike" href="#/${esc(S.gid)}/mod-members/${esc(m.id)}">${esc(m.name || m.username || m.id)}</a>${m.bot ? ` <span class="pill an-draft">Bot</span>` : ""}</div>
        <div class="muted an-detail">${m.username && m.username !== m.name ? `${esc(m.username)} · ` : ""}ID ${esc(m.id)}${m.joined_at ? ` · joined ${esc(when(m.joined_at))}` : ""}</div></div></div>`;
  const drawMembers = (keepFocus) => {
    const d = mv.data, pages = Math.max(1, Math.ceil(d.total / d.page_size));
    main.innerHTML = head(TITLE, INTRO) + `
      <section class="group"><h3 class="rl-h">Members with ${esc(d.role.name)}</h3>
        <div class="toolbar af-bar"><button class="btn small ghost" id="rl-back" type="button">Back to roles</button>
          <input id="rl-mq" type="text" maxlength="100" placeholder="Search by name or ID" aria-label="Search members" autocomplete="off" value="${esc(mv.q)}">
          <span class="muted" id="rl-mcount">${esc(rlPlural(d.total, "member"))}</span></div>
        ${d.members_complete ? "" : `<p class="muted an-note" id="rl-mpartial">The bot has not loaded every member yet, so this list can be incomplete.</p>`}
        ${d.items.length ? `<div class="rows" id="rl-mrows">${d.items.map(memberHtml).join("")}</div>`
          : `<div class="tablewrap">${empty(mv.q ? "No members match" : "Nobody has this role", mv.q ? "Change the search." : "No known member holds this role right now.", "users")}</div>`}
        ${pages > 1 ? `<div class="toolbar af-bar"><button class="btn small ghost" id="rl-prev" type="button" ${d.page <= 1 ? "disabled" : ""}>Previous</button>
          <span class="muted" id="rl-mpage">Page ${esc(d.page)} of ${esc(pages)}</span>
          <button class="btn small ghost" id="rl-next" type="button" ${d.page >= pages ? "disabled" : ""}>Next</button></div>` : ""}
      </section>`;
    $("#rl-back").addEventListener("click", () => { clearTimeout(mv.timer); mv.seq++; draw(); });
    const q = $("#rl-mq");
    q.addEventListener("input", () => { mv.q = q.value; mv.page = 1; clearTimeout(mv.timer); mv.timer = setTimeout(() => loadMembers(true), 250); });
    const pv = $("#rl-prev"), nx = $("#rl-next");
    if (pv) pv.addEventListener("click", () => { mv.page = d.page - 1; loadMembers(false); });
    if (nx) nx.addEventListener("click", () => { mv.page = d.page + 1; loadMembers(false); });
    if (keepFocus) { q.focus(); try { q.setSelectionRange(q.value.length, q.value.length); } catch (e) { /* ignore */ } }
  };
  async function loadMembers(keepFocus) {
    const my = ++mv.seq;
    try {
      const d = await G(`/mod/roles/${encodeURIComponent(mv.rid)}/members?page=${mv.page}${mv.q.trim() ? "&q=" + encodeURIComponent(mv.q.trim()) : ""}`);
      if (my !== mv.seq) return;                                  // a newer request (or Back) won
      mv.data = d; mv.page = d.page; drawMembers(keepFocus);
    } catch (e) {
      if (my !== mv.seq || e.message === "Signed out") return;
      main.innerHTML = head(TITLE, "") + `<div class="toolbar af-bar"><button class="btn small ghost" id="rl-back" type="button">Back to roles</button></div><div class="tablewrap">${empty("Couldn't load members", e.message, "users")}</div>`;
      $("#rl-back").addEventListener("click", () => draw());
    }
  }
  function showMembers(rid) { mv.rid = rid; mv.q = ""; mv.page = 1; mv.data = null; main.innerHTML = head(TITLE, INTRO) + `<div class="skeleton" aria-busy="true"><i></i><i></i><i></i></div>`; loadMembers(false); }

  async function load() {
    try { st.data = await G("/mod/roles"); await loadTemp(); draw(); }
    catch (e) { if (e.message !== "Signed out") main.innerHTML = head(TITLE, "") + `<div class="tablewrap">${empty("Couldn't load roles", e.message, "sstag")}</div>`; }
  }
  await load();
};
