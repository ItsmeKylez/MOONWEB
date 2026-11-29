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
});

const MOD_ACTION_EN = { warn: "Warning", warn_remove: "Warning removed", timeout: "Timeout", untimeout: "Timeout removed", kick: "Kick", ban: "Ban",
  unban: "Unban", tempban: "Temporary ban", softban: "Softban", permissions_change: "Permissions changed",
  quarantine: "Quarantine", unquarantine: "Quarantine removed", role_change: "Role change", nickname_change: "Nickname change", voice_disconnect: "Voice disconnect", voice_mute: "Voice mute", voice_unmute: "Voice mute removed", voice_move: "Voice move" };

/* Honest placeholder for pages of later phases: says what it will do and when, has no fake controls. */
function modSoon(main, title, intro, phase, items) {
  main.innerHTML = head(title, intro) + `
    <section class="group"><h3>Not implemented yet</h3>
      <div class="tablewrap">${empty(`Arrives in phase ${phase}`, "This page is part of the Moderation V2 roadmap and has no working features yet. Nothing here is fake data.", "overview")}</div>
      <div class="rows" style="margin-top:14px">${items.map((t) => `<div class="listrow"><span class="muted">${esc(t)}</span></div>`).join("")}</div>
    </section>`;
}

/* ---------------- Moderation Actions (phase 3a) ----------------
   The browser only collects choices. The server re-checks staff level, hierarchy and the bot's own permissions on
   every preview AND every execute, and tells us per member what happened. */
const MA_FIELDS = { reason: "Reason", duration: "Duration", role: "Role", channel: "Voice channel", nickname: "New nickname", delete_hours: "Delete their messages from the last (hours)" };
const MA_ERR_PILL = { hierarchy: "Blocked by role hierarchy", bot_perms: "Bot permission", not_in_server: "Not in server" };

PAGES["mod-actions"] = async (main) => {
  const info = await G("/mod/actions");
  const pre = (location.hash.match(/^#\/\d+\/mod-actions\/(\d{1,20})/) || [])[1];
  const allowed = info.actions.filter((a) => a.allowed);
  main.innerHTML = head("Moderation Actions", "Warn, time out, kick, ban and more from one place. You always review who is affected before anything happens; the server checks permissions and role order again when you confirm.");
  if (!allowed.length) {
    main.insertAdjacentHTML("beforeend", `<section class="group"><div class="tablewrap">${empty("Your staff level can't run actions", "Ask an administrator to raise your staff level if you need this. You can still use the other Moderation pages.", "overview")}</div></section>`);
    return;
  }
  const st = { targets: pre ? [{ id: pre, name: null }] : [], spec: allowed[0], reviewed: null, busy: false };
  const opt = (a) => `<option value="${esc(a.action)}" ${a.allowed ? "" : "disabled"}>${esc(a.label)}${a.allowed ? "" : " — needs a higher staff level"}</option>`;
  const grp = (cap, label) => `<optgroup label="${label}">${info.actions.filter((a) => a.cap === cap).map(opt).join("")}</optgroup>`;
  main.insertAdjacentHTML("beforeend", `
    <section class="group ma" id="ma-form"><h3>1 · Choose the action</h3>
      <div class="ma-grid">
        <label class="ma-f"><span>Action</span><select id="ma-action" aria-label="Action">${grp("actions.low", "Everyday actions")}${grp("actions.high", "High-impact actions")}</select></label>
        <p class="muted ma-help" id="ma-help" aria-live="polite"></p>
      </div>
      <h3>2 · Choose who</h3>
      <div class="ma-grid">
        <label class="ma-f"><span id="ma-find-l">Find a member</span><input type="search" id="ma-find" placeholder="Username, display name or user ID" autocomplete="off" aria-labelledby="ma-find-l"></label>
        <div id="ma-found" class="ma-found" role="list" aria-label="Search results"></div>
        <label class="ma-f"><span>Or paste user IDs (separated by spaces, commas or new lines)</span><textarea id="ma-ids" rows="2" placeholder="e.g. 123456789012345678" aria-label="User IDs"></textarea></label>
        <div id="ma-chosen" class="chips ma-chosen" aria-live="polite"></div>
      </div>
      <h3>3 · Details</h3>
      <div class="ma-grid" id="ma-details"></div>
      <div class="ma-bar"><button class="btn primary" id="ma-review">Review who is affected</button><span class="muted" id="ma-msg" role="status"></span></div>
    </section>
    <section class="group ma" id="ma-preview" hidden aria-live="polite"></section>
    <section class="group ma" id="ma-result" hidden aria-live="polite"></section>`);
  const $ = (id) => main.querySelector("#" + id);
  const spec = () => st.spec;
  const val = (n) => { const el = $(n); return el ? el.value.trim() : ""; };

  function renderDetails() {
    const a = spec();
    const f = [];
    f.push(`<label class="ma-f"><span>${MA_FIELDS.reason}${a.reason_required ? " (required)" : " (optional)"}</span><textarea id="ma-reason" rows="2" maxlength="500" placeholder="Shown in the case${a.reason_required ? "" : "; can be empty"}"></textarea></label>`);
    if (a.duration !== "none") f.push(`<label class="ma-f"><span>${MA_FIELDS.duration}${a.duration === "required" ? " (required)" : " (optional, empty = until removed)"}</span><input type="text" id="ma-duration" placeholder="e.g. 30m, 12h, 7d" autocomplete="off"></label>`);
    if (a.param === "role") f.push(`<label class="ma-f"><span>${MA_FIELDS.role}</span><select id="ma-role"><option value="">Choose a role…</option>${info.roles.map((r) => `<option value="${esc(r.id)}">${esc(r.name)}</option>`).join("")}</select></label>`);
    if (a.param === "channel") f.push(`<label class="ma-f"><span>${MA_FIELDS.channel}</span><select id="ma-channel"><option value="">Choose a channel…</option>${info.voice_channels.map((c) => `<option value="${esc(c.id)}">${esc(c.name)}</option>`).join("")}</select></label>`);
    if (a.param === "nickname") f.push(`<label class="ma-f"><span>${MA_FIELDS.nickname}</span><input type="text" id="ma-nick" maxlength="32" autocomplete="off"></label>`);
    if (a.param === "delete_hours") f.push(`<label class="ma-f"><span>${MA_FIELDS.delete_hours}</span><input type="number" id="ma-del" min="0" max="168" value="0"></label>`);
    if (a.dm) {
      f.push(`<label class="ma-check"><input type="checkbox" id="ma-notify" checked><span>Send the member a DM about this</span></label>
        <p class="muted ma-note">${info.dm_server_setting ? "“DM members when punished” is ON in Settings, so this switch decides." : "“DM members when punished” is OFF in Settings, so no DM is sent whatever you choose here."}</p>`);
    }
    if ((a.action === "quarantine" || a.action === "unquarantine") && !info.quarantine_role) f.push(`<p class="ma-warn">No quarantine role is configured (Settings → General). This action will be refused until one is set.</p>`);
    if (a.action === "quarantine" && info.quarantine_role) f.push(`<p class="muted ma-note">Role given: ${esc(info.quarantine_role.name)}.</p>`);
    $("ma-details").innerHTML = f.join("");
    $("ma-help").textContent = a.help || "";
  }
  function renderChosen() {
    $("ma-chosen").innerHTML = st.targets.length
      ? st.targets.map((t, i) => `<span class="chip ma-chip"><span class="${t.name ? "" : "mono"}">${esc(t.name || t.id)}</span><button type="button" class="ma-x" data-rm="${i}" aria-label="Remove ${esc(t.name || t.id)}">×</button></span>`).join("")
      : `<span class="muted">Nobody chosen yet (up to ${info.max_bulk}${info.bulk_allowed ? "" : "; more than one member needs a higher staff level"}).</span>`;
  }
  function resetReview() { st.reviewed = null; $("ma-preview").hidden = true; $("ma-result").hidden = true; $("ma-msg").textContent = ""; }
  function collect() {
    const a = spec(), body = { action: a.action, targets: st.targets.map((t) => t.id), reason: val("ma-reason"), notify: !!($("ma-notify") && $("ma-notify").checked) };
    if ($("ma-duration")) body.duration = val("ma-duration");
    if ($("ma-role")) body.role_id = val("ma-role");
    if ($("ma-channel")) body.channel_id = val("ma-channel");
    if ($("ma-nick")) body.nickname = val("ma-nick");
    if ($("ma-del")) body.delete_hours = Number(val("ma-del") || 0);
    return body;
  }
  function addIds(ids) {
    for (const id of ids) {
      if (!/^\d{1,19}$/.test(id)) { toast(`“${id.slice(0, 30)}” is not a valid user ID`, true); continue; }
      if (!st.targets.some((t) => t.id === id)) st.targets.push({ id, name: null });
    }
  }
  $("ma-action").addEventListener("change", () => { st.spec = info.actions.find((x) => x.action === $("ma-action").value) || allowed[0]; renderDetails(); resetReview(); });
  $("ma-details").addEventListener("input", resetReview);
  $("ma-details").addEventListener("change", resetReview);
  $("ma-ids").addEventListener("change", () => { addIds($("ma-ids").value.split(/[\s,;]+/).filter(Boolean)); $("ma-ids").value = ""; if (st.targets.length > info.max_bulk) { st.targets.length = info.max_bulk; toast(`At most ${info.max_bulk} members at once`, true); } renderChosen(); resetReview(); });
  $("ma-chosen").addEventListener("click", (e) => { const b = e.target.closest("[data-rm]"); if (b) { st.targets.splice(Number(b.dataset.rm), 1); renderChosen(); resetReview(); } });
  let timer = null;
  $("ma-find").addEventListener("input", () => {
    clearTimeout(timer);
    const q = val("ma-find");
    if (q.length < 2 && !/^\d{17,19}$/.test(q)) { $("ma-found").innerHTML = ""; return; }
    timer = setTimeout(guard(async () => {
      const d = await G(`/mod/members?q=${encodeURIComponent(q)}`);
      const items = d.items.slice(0, 8);
      $("ma-found").innerHTML = items.length ? items.map((m) => `<div class="listrow" role="listitem"><span class="who">${avatar(m)}${esc(m.name)}${m.in_server ? "" : ` <span class="pill">Not in server</span>`}</span><button type="button" class="btn small" data-pick="${esc(m.id)}" data-name="${esc(m.name)}">Add</button></div>`).join("")
        : `<p class="muted">No member found. You can paste a user ID below.</p>`;
    }), 250);
  });
  $("ma-found").addEventListener("click", (e) => {
    const b = e.target.closest("[data-pick]"); if (!b) return;
    if (st.targets.length >= info.max_bulk) return toast(`At most ${info.max_bulk} members at once`, true);
    if (!st.targets.some((t) => t.id === b.dataset.pick)) st.targets.push({ id: b.dataset.pick, name: b.dataset.name });
    renderChosen(); resetReview();
  });

  function pill(ok, a, b) { return `<span class="pill ${ok ? "unban" : "warn"}">${esc(ok ? a : b)}</span>`; }
  $("ma-review").addEventListener("click", guard(async () => {
    if (st.busy) return;
    if (!st.targets.length) { $("ma-msg").textContent = "Choose at least one member first."; return; }
    st.busy = true; $("ma-review").setAttribute("aria-busy", "true"); $("ma-msg").textContent = "";
    try {
      const body = collect();
      const d = await send("POST", "/mod/actions/preview", body);
      st.reviewed = { body, d };
      const a = spec();
      $("ma-result").hidden = true;
      $("ma-preview").hidden = false;
      $("ma-preview").innerHTML = `<h3>4 · Review</h3>
        <p>${esc(d.label)}${d.duration ? ` for <b>${esc(d.duration)}</b>` : ""} — <b>${d.will_apply}</b> will be applied${d.will_skip ? `, <b>${d.will_skip}</b> skipped` : ""}.</p>
        <div class="tablewrap" role="list">${d.targets.map((t) => `<div class="listrow" role="listitem"><div><span class="who">${esc(t.name)}</span> <span class="muted mono">${esc(t.user_id)}</span><div class="muted ma-why">${esc(t.message)}</div></div>${pill(t.ok, "Will apply", "Skipped")}</div>`).join("")}</div>
        ${a.dm ? `<p class="muted ma-note">${esc(d.dm.note)}</p>` : ""}
        <div class="ma-bar"><button class="btn ${d.danger ? "solid-danger" : "primary"}" id="ma-apply" ${d.will_apply ? "" : "disabled"}>${esc(d.label)}: apply to ${d.will_apply} member${d.will_apply === 1 ? "" : "s"}</button><button class="btn ghost" id="ma-back">Change something</button></div>`;
      $("ma-back").addEventListener("click", () => { $("ma-preview").hidden = true; $("ma-action").focus(); });
      $("ma-apply").addEventListener("click", guard(apply));
      $("ma-apply").focus();
    } finally { st.busy = false; $("ma-review").removeAttribute("aria-busy"); }
  }));

  async function apply() {
    if (st.busy || !st.reviewed) return;
    const { body, d } = st.reviewed, a = spec();
    if (d.danger || d.targets.length > 1) {
      const ok = await confirmDialog({ title: `${d.label}: ${d.will_apply} member${d.will_apply === 1 ? "" : "s"}?`,
        text: `${d.targets.length > 1 ? "This affects several members at once. " : ""}${d.will_skip ? `${d.will_skip} will be skipped (see the list). ` : ""}This is recorded in the moderator audit log under your name.`,
        confirmLabel: d.label, danger: !!d.danger });
      if (!ok) return;
    }
    st.busy = true; $("ma-apply").setAttribute("aria-busy", "true"); $("ma-apply").disabled = true;
    try {
      const out = await send("POST", "/mod/actions/execute", { ...body, confirm: true, confirm_count: body.targets.length });
      $("ma-preview").hidden = true; $("ma-result").hidden = false;
      $("ma-result").innerHTML = `<h3>Result</h3>
        <p><b>${out.ok_count}</b> done${out.failed_count ? `, <b>${out.failed_count}</b> not done` : ""}.</p>
        <div class="tablewrap" role="list">${out.results.map((r) => `<div class="listrow" role="listitem"><div><span class="who">${esc(r.name)}</span> <span class="muted mono">${esc(r.user_id)}</span><div class="muted ma-why">${esc(r.message)}${r.case_number ? ` · Case #${esc(r.case_number)}` : ""}${r.extra && r.extra.escalation ? ` · Automatic escalation: ${esc(r.extra.escalation.text || r.extra.escalation.detail || r.extra.escalation.status)}` : ""}</div></div><span class="pill ${r.ok ? "unban" : "ban"}">${r.ok ? "Done" : esc(MA_ERR_PILL[r.code] || "Not done")}</span></div>`).join("")}</div>
        <div class="ma-bar"><button class="btn" id="ma-again">Do another action</button></div>`;
      toast(out.failed_count ? `${out.ok_count} done, ${out.failed_count} not done` : `${a.label}: done`, out.ok_count === 0);
      $("ma-again").addEventListener("click", () => { st.targets = []; renderChosen(); resetReview(); window.scrollTo(0, 0); $("ma-action").focus(); });
      st.reviewed = null;
    } finally { st.busy = false; }
  }
  $("ma-action").value = st.spec.action;
  renderDetails(); renderChosen();
};
PAGES["mod-messages"] = (main) => modSoon(main, "Message Manager", "Search recorded messages, select several, and delete or purge them with evidence saved first.", "4",
  ["Search by member, channel, keyword and date", "Multi-select, bulk delete and purge tools", "Evidence preservation and linking to cases"]);
PAGES["mod-reports"] = (main) => modSoon(main, "Reports & Appeals", "Report queue and appeal workflow reviewed together with the case, evidence and member history.", "5",
  ["Report queue with assignment and status workflow", "Appeal workflow (the existing /apelacion data will be reused)"]);
PAGES["mod-logs"] = (main) => modSoon(main, "Moderator Logs", "Searchable, tamper-resistant record of what staff did.", "6",
  ["The append-only log and its API already exist (phase 1); this page will browse and filter it"]);
PAGES["mod-notes"] = (main) => modSoon(main, "Staff Notes", "Private notes about members, visible only to authorized staff.", "6",
  ["Add, edit and delete notes with an audit trail (the existing /nota data will be reused)"]);
PAGES["mod-watchlist"] = (main) => modSoon(main, "Watchlist", "Members staff want to keep an eye on, with configurable alerts.", "6",
  ["Reason, risk category, review date and related cases", "Transparent, configurable triggers; no automatic risk score"]);
PAGES["mod-automod"] = (main) => modSoon(main, "Auto Moderation", "Per-rule AutoMod and raid / lockdown tools, configurable from the web.", "7",
  ["Per-rule enable, threshold, action, exemptions and logging", "Lockdown with saved original permissions and safe unlock"]);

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
      ${stat("eye", st.watchlist, "on watchlist", st.watchlist == null ? soon("watchlist") : "")}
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
  ["invited_by", "Invited by…"], ["watchlist", "On the watchlist (phase 6)"]];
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
  const msgTab = `<section class="group"><h3>Messages</h3><div class="tablewrap">${empty(`Message history arrives in phase ${nyet.messages}`, "Searching and viewing messages needs the opt-in message log, which isn't built yet.", "message")}</div>
    ${d.messages ? `<div class="rows" style="margin-top:14px"><div class="listrow"><span class="muted">The bot has noted ${d.messages.deleted} deleted and ${d.messages.edited} edited message event${d.messages.deleted + d.messages.edited === 1 ? "" : "s"} for this member (message IDs only, never text).</span></div></div>` : ""}</section>`;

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
      <p class="muted" style="margin:10px 4px 0;font-size:13px">Read-only here. Writing and editing notes arrives in phase ${nyet.notes_write}.</p></section>`;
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
        ${d.timed_out_until ? `<span class="pill timeout">Timed out</span>` : ""}</div></div>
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
