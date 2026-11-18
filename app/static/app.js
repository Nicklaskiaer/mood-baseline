"use strict";
// Phone app. All numbers come from the pipeline via /api; this file only renders and moves the simulated clock.

const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const WEEK = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"], MONTH = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const FULLWEEK = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
const dt = (iso) => new Date(iso + "T12:00:00");
const dShort = (iso) => `${dt(iso).getDate()} ${MONTH[dt(iso).getMonth()]}`;
const dLong = (iso) => `${WEEK[dt(iso).getDay()]} ${dShort(iso)} ${dt(iso).getFullYear()}`;

let S = { phase: "loading" };           // server state
let Q = null, PERSONAS = {};            // question bank, persona fixtures
const ui = { tab: "today", openAlert: null, trend: "sleep_duration", step: 0, answers: {}, err: "", stage: "welcome",
             busy: false, toast: "", confirmReset: false, showData: {} };
const events = [];

// ---------------------------------------------------------------- api
async function api(path, body) {
  const r = await fetch("/api/" + path, body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const j = await r.json();
  if (!r.ok) throw new Error(j.error || r.statusText);
  return j;
}
function log(msg) {
  const t = S.date ? dShort(S.date) : "setup";
  events.unshift(`<b>${esc(t)}</b> ${esc(msg)}`);
  $("#log").innerHTML = events.slice(0, 40).map((e) => `<li>${e}</li>`).join("");
}

// ---------------------------------------------------------------- formatting
const pad = (n) => String(n).padStart(2, "0");
const clock = (min) => { const t = ((Math.round(min / 5) * 5) % 1440 + 1440) % 1440; return `${pad(Math.floor(t / 60))}:${pad(t % 60)}`; };
function fmt(kind, v) {
  if (v == null) return "No data";
  switch (kind) {
    case "hours": return `${v.toFixed(1)} h`;
    case "clock_after_18": return clock(v + 1080);
    case "clock_after_00": return clock(v);
    case "hour": return clock(v * 60);
    case "steps": return (Math.round(v / 100) * 100).toLocaleString("en-US");
    case "km": return `${v.toFixed(1)} km`;
    case "count": return v.toFixed(0);
    case "share": return `${Math.round(v * 100)}%`;
    case "minutes": return `${Math.round(v)} min`;
  }
  return String(v);
}

// ---------------------------------------------------------------- charts
function lineChart(series, { height = 130 } = {}) {
  const W = 330, H = height, L = 40, R = 8, T = 8, B = 20;
  const pts = series.points;
  const vals = pts.flatMap((p) => [p.x, p.lo, p.hi]).filter((v) => v != null);
  if (!vals.length) return `<div class="empty">No data yet</div>`;
  let lo = Math.min(...vals), hi = Math.max(...vals);
  const padv = (hi - lo) * 0.08 || 1; lo -= padv; hi += padv;
  const X = (i) => L + (pts.length === 1 ? 0 : (i * (W - L - R)) / (pts.length - 1));
  const Y = (v) => T + (1 - (v - lo) / (hi - lo)) * (H - T - B);
  let band = "", up = [], dn = [];
  pts.forEach((p, i) => { if (p.lo != null && p.hi != null) { up.push(`${X(i)},${Y(p.hi)}`); dn.unshift(`${X(i)},${Y(p.lo)}`); } });
  if (up.length > 1) band = `<polygon points="${up.concat(dn).join(" ")}" fill="var(--band)" opacity=".75"/>`;
  const mu = pts.map((p, i) => (p.mu == null ? null : [X(i), Y(p.mu)])).filter(Boolean);
  const muLine = mu.length > 1 ? `<polyline points="${mu.map((m) => m.join(",")).join(" ")}" fill="none" stroke="var(--mu)" stroke-width="1.2" stroke-dasharray="3 3"/>` : "";
  let path = "", seg = [];
  const flush = () => { if (seg.length > 1) path += `<polyline points="${seg.join(" ")}" fill="none" stroke="var(--accent)" stroke-width="2" stroke-linejoin="round"/>`; seg = []; };
  pts.forEach((p, i) => { if (p.x == null) flush(); else seg.push(`${X(i)},${Y(p.x)}`); }); flush();
  const dots = pts.map((p, i) => (p.x == null ? "" :
    `<circle cx="${X(i)}" cy="${Y(p.x)}" r="${p.out ? 4 : 2.2}" fill="${p.out ? "var(--out)" : "var(--accent)"}" stroke="#fff" stroke-width="${p.out ? 1.5 : 0}"/>`)).join("");
  const yl = [hi - padv, lo + padv].map((v) => `<text x="${L - 5}" y="${Y(v) + 3}" text-anchor="end">${esc(fmt(series.kind, v))}</text>`).join("");
  const xl = `<text x="${L}" y="${H - 5}">${esc(dShort(pts[0].date))}</text><text x="${W - R}" y="${H - 5}" text-anchor="end">${esc(dShort(pts[pts.length - 1].date))}</text>`;
  return `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(series.label)} over time">${band}${muLine}${path}${dots}${yl}${xl}</svg>
    <div class="key"><span><i style="background:var(--band)"></i>your usual range</span><span><i style="background:var(--accent)"></i>${esc(series.label.toLowerCase())}</span><span><i style="background:var(--out);border-radius:50%"></i>outside usual range</span></div>`;
}
function scoreChart(sc) {
  const W = 330, H = 110, L = 28, R = 8, T = 8, B = 20, pts = sc.points;
  const max = Math.max(sc.threshold * 1.6, ...pts.map((p) => p.d ?? 0)) || 1;
  const X = (i) => L + (i * (W - L - R)) / Math.max(1, pts.length - 1), Y = (v) => T + (1 - v / max) * (H - T - B);
  let path = "", seg = [];
  const flush = () => { if (seg.length > 1) path += `<polyline points="${seg.join(" ")}" fill="none" stroke="var(--accent)" stroke-width="2"/>`; seg = []; };
  pts.forEach((p, i) => (p.d == null ? flush() : seg.push(`${X(i)},${Y(p.d)}`))); flush();
  const marks = pts.map((p, i) => (sc.alerts.includes(p.date) ? `<line x1="${X(i)}" x2="${X(i)}" y1="${T}" y2="${H - B}" stroke="var(--out)" stroke-width="2" opacity=".7"/>` : "")).join("");
  return `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Overall change from your usual">
    <line x1="${L}" x2="${W - R}" y1="${Y(sc.threshold)}" y2="${Y(sc.threshold)}" stroke="var(--out)" stroke-dasharray="4 3" stroke-width="1"/>
    <text x="${L - 4}" y="${Y(sc.threshold) + 3}" text-anchor="end">alert</text>${marks}${path}
    <text x="${L}" y="${H - 5}">${esc(dShort(pts[0].date))}</text><text x="${W - R}" y="${H - 5}" text-anchor="end">${esc(dShort(pts[pts.length - 1].date))}</text></svg>
    <div class="key"><span><i style="background:var(--accent)"></i>overall change</span><span><i style="background:var(--out)"></i>notification sent</span></div>`;
}

// ---------------------------------------------------------------- icons
const IC = {
  sun: '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.5 1.5M17.5 17.5L19 19M5 19l1.5-1.5M17.5 6.5L19 5"/></svg>',
  chart: '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 17l5-6 4 4 8-9"/><path d="M3 21h18"/></svg>',
  bell: '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 9a6 6 0 0112 0c0 6 2 7 2 7H4s2-1 2-7M10 20a2 2 0 004 0"/></svg>',
  user: '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="8" r="4"/><path d="M4 21c1-4 4-6 8-6s7 2 8 6"/></svg>',
  wave: '<svg width="40" height="40" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M2 12c2.5-6 4.5-6 7 0s4.5 6 7 0 3-4 6-1"/></svg>',
  check: '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12l5 5 9-10"/></svg>',
  diff: '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><path d="M12 7v6M12 17h.01"/></svg>',
};

// ---------------------------------------------------------------- render: root
function render() {
  const scr = $("#screen");
  if (S.phase !== "live") $("#lock").hidden = true;
  $("#onbBox").hidden = S.phase !== "onboarding";
  $("#timeBox").hidden = S.phase !== "live";
  $("#resetBox").hidden = S.phase !== "live";
  renderClock();
  if (S.phase === "loading") { scr.innerHTML = `<div class="center"><div class="spinner"></div>Starting…</div>`; return; }
  if (S.phase === "onboarding") return renderOnboarding(scr);
  renderLive(scr);
  renderLock();
}
function renderClock() {
  const c = $("#clock");
  if (S.phase !== "live") { c.innerHTML = `<b>Before onboarding</b><span>No data collected yet</span>`; $("#sbTime").textContent = "9:41"; return; }
  if (S.day < 0) { c.innerHTML = `<b>Onboarding day</b><span>Dataset starts ${esc(dLong(S.first_date))}</span>`; $("#sbTime").textContent = "9:41"; return; }
  c.innerHTML = `<b>Day ${S.day + 1} · ${esc(dLong(S.date))}</b><span>${S.day + 1} of ${S.n_days} days replayed</span>`;
  $("#sbTime").textContent = "20:00";
  const n = S.next_alert;
  $("#skipAlert").disabled = !n;
  $("#skipHint").textContent = n ? `Next notification is in ${n.days} day${n.days === 1 ? "" : "s"}.` : "No further notifications in the data.";
}

// ---------------------------------------------------------------- onboarding
function qList() { return Q.questions; }
function renderOnboarding(scr) {
  if (ui.stage === "welcome") {
    scr.innerHTML = `<div class="scroll"><div class="hero"><div class="logo">${IC.wave}</div><h1>Mood Baseline</h1>
      <p>Learns what is normal for you, and tells you when your routine starts to change.</p></div>
      <ul class="bul"><li>It starts from what <b>you</b> tell us and gradually learns from your watch and phone.</li>
      <li>Answers are scored on this device. Nothing is sent anywhere.</li>
      <li><b>Not a diagnosis.</b> It only describes changes from your own usual.</li></ul></div>
      <div class="nav"><button class="btn accent" id="go">Get started</button></div>`;
    $("#go").onclick = () => { ui.stage = "q"; ui.step = 0; render(); };
    return;
  }
  if (ui.stage === "building") {
    scr.innerHTML = `<div class="center"><div class="spinner"></div><b style="color:var(--ink)">Reading your answers…</b><p>Scoring your free-text answers locally and building your starting profile.</p></div>`;
    return;
  }
  const qs = qList(), q = qs[ui.step], a = ui.answers[q.id] || {};
  const pct = Math.round((ui.step / qs.length) * 100);
  const opt = (o, multi) => {
    const on = multi ? (a.value || []).includes(o.id) : a.value === o.id;
    return `<button class="opt ${multi ? "multi" : ""} ${on ? "on" : ""}" data-o="${esc(o.id)}"><span class="box"></span>${esc(o.label)}</button>`;
  };
  let input = "";
  if (q.answer === "number") input = `<input class="inp" id="val" type="number" step="any" inputmode="decimal" placeholder="${q.range ? `${q.range[0]}–${q.range[1]}` : ""}" value="${esc(a.value ?? "")}">`;
  else if (q.answer === "time") input = `<input class="inp" id="val" type="time" value="${esc(a.value ?? "")}">`;
  else if (q.answer === "choice") input = q.options.map((o) => opt(o, false)).join("");
  else if (q.answer === "multi_choice") input = q.options.map((o) => opt(o, true)).join("");
  else input = `<textarea class="inp" id="txt" placeholder="In your own words…">${esc(a.text ?? "")}</textarea>${q.followup ? `<p class="note">${esc(q.followup)} Include it in your answer if you like.</p>` : ""}`;
  const fu = q.followup && q.answer !== "text" ? `<div class="fu"><label for="fu">${esc(q.followup)} <i>(optional)</i></label><textarea class="inp" id="fu" style="min-height:76px">${esc(a.text ?? "")}</textarea></div>` : "";
  const last = ui.step === qs.length - 1;
  scr.innerHTML = `<div class="scroll"><div class="progress"><i style="width:${pct}%"></i></div>
    <div class="eyebrow">${esc(q.section)} · ${ui.step + 1}/${qs.length}</div><div class="q">${esc(q.wording)}</div>${input}${fu}
    <div class="err">${esc(ui.err)}</div></div>
    <div class="nav">${ui.step ? `<button class="btn ghost" id="back" style="flex:none">Back</button>` : ""}<button class="skip" id="skip">Skip</button><button class="btn accent" id="next">${last ? "Finish" : "Next"}</button></div>`;
  const save = () => {
    const cur = { ...(ui.answers[q.id] || {}) };
    if (q.answer === "time") cur.value = $("#val").value;
    if (q.answer === "number") { const v = $("#val").value; cur.value = v === "" ? undefined : Number(v); }
    if (q.answer === "text") cur.text = $("#txt").value;
    if ($("#fu")) cur.text = $("#fu").value;
    ui.answers[q.id] = cur;
  };
  scr.querySelectorAll(".opt").forEach((b) => (b.onclick = () => {
    save(); const cur = ui.answers[q.id] || {};
    if (q.answer === "multi_choice") {
      const set = new Set(cur.value || []); set.has(b.dataset.o) ? set.delete(b.dataset.o) : set.add(b.dataset.o);
      if (b.dataset.o === "none") { set.clear(); set.add("none"); } else set.delete("none");
      cur.value = [...set];
    } else cur.value = b.dataset.o;
    ui.answers[q.id] = cur; render();
  }));
  const go = (d) => { save(); ui.err = ""; ui.step += d; render(); };
  $("#next").onclick = () => (last ? finishOnboarding() : (save(), go(1)));
  $("#skip").onclick = () => { ui.answers[q.id] = {}; last ? finishOnboarding() : go(1); };
  if ($("#back")) $("#back").onclick = () => go(-1);
}
async function finishOnboarding() {
  const qs = qList();
  const answers = qs.map((q) => ({ question_id: q.id, ...(ui.answers[q.id] || {}) }));
  ui.stage = "building"; render();
  try {
    S = await api("onboard", { answers });
    ui.stage = "summary"; ui.tab = "today"; ui.err = "";
    log("Onboarding finished. Baseline built from the answers alone (day 0)");
  } catch (e) { ui.stage = "q"; ui.step = qs.length - 1; ui.err = e.message; }
  render();
}
const DIR = { 1: "higher", [-1]: "lower" };
function renderSummary(scr) {
  const p = S.profile;
  const f = (k) => p.features.find((x) => x.feature === k);
  const watch = (st, title) => (p.watch[st].length ? `<div class="card"><h3>${title}</h3>${p.watch[st].map((w) => `<div class="kv"><b>${esc(w.label)}</b><span>${DIR[w.direction]} than usual</span></div>`).join("")}</div>` : "");
  scr.innerHTML = `<div class="scroll"><div class="title">Here is what we understood</div><p class="sub">This is your starting point. It improves as your watch data comes in.</p>
    <div class="card"><h3>Your usual</h3>${["sleep_duration", "sleep_onset", "wake_time", "steps"].map((k) => f(k) ? `<div class="kv"><span>${esc(f(k).label)}</span><b>${esc(fmt(f(k).kind, f(k).mu))}</b></div>` : "").join("")}</div>
    ${watch("mania", "When you feel high, we watch for")}${watch("depression", "When you feel low, we watch for")}
    <div class="card"><h3>How we tell you</h3><div class="kv"><span>Tone</span><b>${esc(p.settings.tone || "default")}</b></div>
      <div class="kv"><span>Show numbers</span><b>${p.settings.show_data ? "Yes" : "No"}</b></div><div class="kv"><span>Ask if it matches</span><b>${p.settings.follow_up ? "Yes" : "No"}</b></div></div></div>
    <div class="nav"><button class="btn accent" id="start">Start using the app</button></div>`;
  $("#start").onclick = () => { ui.stage = "done"; render(); };
}

// ---------------------------------------------------------------- live app
function renderLive(scr) {
  if (ui.stage === "summary") return renderSummary(scr);
  const unread = S.alerts.filter((a) => a.unread).length;
  let body = "";
  if (ui.openAlert) body = alertDetail(S.alerts.find((a) => a.id === ui.openAlert));
  else body = { today: todayView, trends: trendsView, alerts: alertsView, profile: profileView }[ui.tab]();
  const tab = (k, label, icon, badge) => `<button class="tab ${ui.tab === k ? "on" : ""}" data-t="${k}">${icon}${label}${badge ? `<span class="badge">${badge}</span>` : ""}</button>`;
  scr.innerHTML = `<div class="scroll" id="sc">${body}</div><div class="tabs">${tab("today", "Today", IC.sun)}${tab("trends", "Trends", IC.chart)}${tab("alerts", "Alerts", IC.bell, unread)}${tab("profile", "Profile", IC.user)}</div>${ui.toast ? `<div class="toast">${esc(ui.toast)}</div>` : ""}`;
  scr.querySelectorAll(".tab").forEach((b) => (b.onclick = () => { ui.tab = b.dataset.t; ui.openAlert = null; render(); }));
  bindLive(scr);
}
function bindLive(scr) {
  scr.querySelectorAll("[data-trend]").forEach((b) => (b.onclick = () => { ui.trend = b.dataset.trend; render(); }));
  scr.querySelectorAll("[data-open]").forEach((b) => (b.onclick = () => openAlert(b.dataset.open)));
  scr.querySelectorAll("[data-fb]").forEach((b) => (b.onclick = async () => {
    const [id, v] = b.dataset.fb.split("|");
    S = await api("feedback", { alert_id: id, confirmed: v === "yes" });
    log(`Replied "${v === "yes" ? "yes, this matches" : "not really"}" to the notification. Sensitivities ${v === "yes" ? "updated from the confirmed episode" : "left unchanged"}`);
    render();
  }));
  scr.querySelectorAll("[data-showdata]").forEach((b) => (b.onclick = () => { ui.showData[b.dataset.showdata] = true; render(); }));
  const back = scr.querySelector("#backBtn"); if (back) back.onclick = () => { ui.openAlert = null; render(); };
  const rs = scr.querySelector("#redo"); if (rs) rs.onclick = async () => {
    if (!ui.confirmReset) { ui.confirmReset = true; return render(); }
    await resetApp();
  };
}
async function openAlert(id) {
  ui.tab = "alerts"; ui.openAlert = id;
  S = await api("mark", { alert_id: id, what: "read" });
  S = await api("mark", { alert_id: id, what: "seen" });
  render();
}

function todayView() {
  if (S.day < 0) {
    const p = S.profile;
    return `<div class="title">You're all set</div><p class="sub">${esc(dLong(S.first_date))}</p>
      <div class="card status"><div class="dot">${IC.check}</div><div><b>Baseline from your answers</b><span>Your first watch data arrives tonight.</span></div></div>
      <div class="card"><h3>Your starting baseline (100% your answers)</h3>${p.features.slice(0, 4).map((f) => `<div class="kv"><span>${esc(f.label)}</span><b>${esc(fmt(f.kind, f.mu))}</b></div>`).join("")}</div>
      <p class="note">Nothing to do now. Use the app as usual; we only get in touch if something changes. In the emulator, move time forward with “Next day”.</p>`;
  }
  const out = S.cards.filter((c) => c.out), cards = S.cards.map((c) => {
    const note = c.x == null ? "Watch not worn" : c.out ? "Outside your usual" : "Within your usual";
    return `<div class="metric ${c.out ? "out" : ""}"><div class="l">${esc(c.label)}</div><div class="v">${esc(fmt(c.kind, c.x))}</div><div class="u">${esc(note)}${c.mu != null ? ` · usual ${esc(fmt(c.kind, c.mu))}` : ""}</div></div>`;
  }).join("");
  const lam = S.profile.lam, nd = Math.round(S.profile.n_eff);
  return `<div class="title">${esc(FULLWEEK[dt(S.date).getDay()])}</div><p class="sub">${esc(dShort(S.date))} · synced from your watch at 20:00</p>
    <div class="card status ${out.length ? "diff" : ""}"><div class="dot">${out.length ? IC.diff : IC.check}</div>
      <div><b>${out.length ? "A little different today" : "Within your usual range"}</b><span>${out.length ? esc(out.map((c) => c.label).join(", ")) + " outside your usual" : "Nothing to do. We'll tell you if something changes."}</span></div></div>
    <div class="grid">${cards}</div>
    <div class="card"><h3>Your baseline</h3><div class="bar"><i class="sr" style="width:${Math.round(lam * 100)}%"></i><i class="sensor" style="width:${100 - Math.round(lam * 100)}%"></i></div>
      <div class="legend"><span>${Math.round(lam * 100)}% your answers</span><span>${100 - Math.round(lam * 100)}% your data (${nd} days)</span></div></div>
    <p class="note">Not a diagnosis. This only compares you with your own usual.</p>`;
}
function trendsView() {
  if (S.day < 0) return `<div class="title">Trends</div><div class="empty">Trends appear after your first day of data.</div>`;
  const s = S.trends.find((t) => t.feature === ui.trend) || S.trends[0];
  return `<div class="title">Trends</div><p class="sub">Last ${s.points.length} days</p>
    <div class="chips">${S.trends.map((t) => `<button class="chip ${t.feature === s.feature ? "on" : ""}" data-trend="${t.feature}">${esc(t.label)}</button>`).join("")}</div>
    <div class="card"><h3>${esc(s.label)}</h3>${lineChart(s, { height: 170 })}</div>
    <div class="card"><h3>Overall change from your usual</h3>${scoreChart(S.score)}</div>
    <p class="note">Weekdays and weekends have separate usual ranges.</p>`;
}
function alertsView() {
  if (!S.alerts.length) return `<div class="title">Alerts</div><div class="empty">No notifications yet.<br>You'll only hear from us if your routine changes.</div>`;
  return `<div class="title">Alerts</div><p class="sub">${S.alerts.length} so far</p><div class="list">${S.alerts.map((a) => `<div class="item" data-open="${esc(a.id)}">
    <div class="ic">${IC.bell}</div><div><b>${esc(a.headline.replace(/:$/, ""))}</b><span>${esc(dLong(a.date))} · ${a.feedback ? (a.feedback === "yes" ? "You said it matches" : "You said it doesn't match") : "No reply yet"}</span></div>${a.unread ? '<i class="unread"></i>' : ""}</div>`).join("")}</div>`;
}
function alertDetail(a) {
  const bullets = a.lines.slice(1).filter((l) => l.startsWith("- ")), rest = a.lines.slice(1).filter((l) => !l.startsWith("- "));
  const hasQ = a.follow_up, showD = a.show_data || ui.showData[a.id];
  const question = rest.find((l) => l.includes("?"));
  const text = rest.filter((l) => l !== question);
  const fb = !hasQ ? "" : a.feedback ? `<div class="thanks">${a.feedback === "yes" ? "Thanks. We'll give these signals more weight for you from now on." : "Thanks. We won't change what we watch for."}</div>`
    : `<div class="card"><b>${esc(question || "Does this match how you've been feeling?")}</b><div class="fb"><button class="btn accent" data-fb="${esc(a.id)}|yes">Yes</button><button class="btn" data-fb="${esc(a.id)}|no">Not really</button></div></div>`;
  return `<button class="back" id="backBtn">‹ Alerts</button><div class="title" style="font-size:24px">${esc(a.headline.replace(/:$/, ""))}</div><p class="sub">${esc(dLong(a.date))} · ${a.time}</p>
    <div class="card msg">${bullets.map((b) => `<p>• ${esc(b.slice(2))}</p>`).join("")}${text.map((t) => `<p style="color:var(--muted)">${esc(t)}</p>`).join("")}</div>
    ${showD ? a.features.map((f) => `<div class="card"><h3>${esc(f.label)}</h3>${lineChart(f.series, { height: 150 })}</div>`).join("")
      : `<button class="btn block" data-showdata="${esc(a.id)}">See the data behind this</button>`}
    ${fb}<p class="note">Not a diagnosis. This describes a change from your own usual.</p>`;
}
function profileView() {
  const p = S.profile, w = (st, title) => (p.watch[st].length ? `<div class="card"><h3>${title}</h3>${p.watch[st].map((x) => `<div class="kv"><b>${esc(x.label)}</b><span>${DIR[x.direction]} than usual</span></div>`).join("")}</div>` : "");
  return `<div class="title">Profile</div><p class="sub">What we know about you</p>
    <div class="card"><h3>Baseline today</h3>${p.features.slice(0, 5).map((f) => `<div class="kv"><span>${esc(f.label)}</span><b>${esc(fmt(f.kind, f.mu))}</b></div>`).join("")}
      <div class="bar"><i class="sr" style="width:${Math.round(p.lam * 100)}%"></i><i class="sensor" style="width:${100 - Math.round(p.lam * 100)}%"></i></div>
      <div class="legend"><span>${Math.round(p.lam * 100)}% answers</span><span>${100 - Math.round(p.lam * 100)}% data</span></div></div>
    ${w("mania", "When you feel high, we watch")}${w("depression", "When you feel low, we watch")}
    <div class="card"><h3>Notifications</h3><div class="kv"><span>Tone</span><b>${esc(p.settings.tone || "default")}</b></div><div class="kv"><span>Show numbers</span><b>${p.settings.show_data ? "Yes" : "No"}</b></div>
      <div class="kv"><span>Ask if it matches</span><b>${p.settings.follow_up ? "Yes" : "No"}</b></div></div>
    <button class="btn block" id="redo">${ui.confirmReset ? "Tap again to delete everything and start over" : "Redo onboarding"}</button>`;
}

// ---------------------------------------------------------------- lock screen with notification
function renderLock() {
  const lock = $("#lock"), fresh = S.phase === "live" ? S.alerts.filter((a) => a.unseen) : [];
  if (!fresh.length) { lock.hidden = true; $("#phone").classList.remove("locked"); return; }
  const a = fresh[0];
  lock.hidden = false; $("#phone").classList.add("locked");
  lock.innerHTML = `<div class="lt">${esc(FULLWEEK[dt(a.date).getDay()])}, ${esc(dShort(a.date))}</div><div class="big">${a.time}</div>
    <div class="banner" id="banner"><div class="appic">${IC.wave.replace('width="40" height="40"', 'width="22" height="22"')}</div>
      <div style="flex:1"><div class="t"><span>Mood Baseline</span><span>now</span></div><b>A change from your usual</b><p>${esc(a.headline.replace(/[:.]$/, "") + ".")}${fresh.length > 1 ? ` (+${fresh.length - 1} more)` : ""}</p></div></div>
    <div class="hint">Tap the notification to open · tap elsewhere to unlock</div>`;
  $("#banner").onclick = (e) => { e.stopPropagation(); openFromBanner(a.id); };
  lock.onclick = async () => { S = await api("mark", { alert_id: a.id, what: "seen" }); render(); };
  $("#sbTime").textContent = a.time;
}
async function openFromBanner(id) { await openAlert(id); log("Opened the notification"); }

// ---------------------------------------------------------------- actions
async function advance(spec) {
  const [mode, n] = spec.split(":");
  const before = S.alerts.length, day0 = S.day;
  try { S = await api("advance", { mode, n: Number(n) }); } catch (e) { return; }
  ui.openAlert = null; ui.stage = "done";
  const got = S.alerts.filter((a) => a.unseen);
  log(`${S.day - day0} day${S.day - day0 === 1 ? "" : "s"} passed. Watch data synced for ${dShort(S.date)}`);
  if (S.alerts.length > before) log(`Notification delivered: ${got[0]?.headline.replace(/:$/, "")}`);
  ui.toast = "Synced from watch"; render(); setTimeout(() => { ui.toast = ""; if (S.phase === "live") render(); }, 1800);
}
async function resetApp() {
  S = await api("reset", {}); ui.stage = "welcome"; ui.step = 0; ui.answers = {}; ui.confirmReset = false; ui.tab = "today"; ui.openAlert = null; ui.showData = {};
  events.length = 0; log("App reset"); render();
}

// ---------------------------------------------------------------- boot
function fit() {
  const w = $("#phoneWrap");
  if (innerWidth <= 860) { w.style.transform = ""; w.style.height = ""; return; }
  const s = Math.min(1, (innerHeight - 24) / 820);
  w.style.transform = `scale(${s})`; w.style.marginBottom = `${-(820 * (1 - s))}px`;
}
addEventListener("resize", fit); fit();
document.querySelectorAll("[data-adv]").forEach((b) => (b.onclick = () => advance(b.dataset.adv)));
$("#reset").onclick = resetApp;
$("#applyPersona").onclick = () => {
  const p = PERSONAS[$("#persona").value]; if (!p) return;
  ui.answers = {};
  for (const a of p.answers) ui.answers[a.question_id] = { value: a.value, text: a.text };
  ui.stage = "q"; ui.step = 0; log(`Questionnaire filled in with "${$("#persona").value}"`); render();
};
(async () => {
  render();
  const d = await api("questions"); Q = d; PERSONAS = d.personas;
  $("#persona").innerHTML = Object.entries(PERSONAS).map(([k, v]) => `<option value="${k}">${k.replace(/_/g, " ")}: ${esc(v.description.split(".")[0])}</option>`).join("");
  S = await api("state");
  if (S.phase === "live") { ui.stage = "done"; log("Resumed saved session"); }
  render();
})();
