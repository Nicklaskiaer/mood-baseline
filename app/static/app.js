"use strict";
// Phone app. All numbers come from the pipeline via /api; this file only renders and moves the simulated clock.

const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const WEEK = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"], MONTH = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const FULLWEEK = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
const dt = (iso) => new Date(iso + "T12:00:00");
const dShort = (iso) => `${dt(iso).getDate()} ${MONTH[dt(iso).getMonth()]}`;
const dLong = (iso) => `${WEEK[dt(iso).getDay()]} ${dShort(iso)} ${dt(iso).getFullYear()}`;
const dDay = (iso) => `${FULLWEEK[dt(iso).getDay()]} ${dShort(iso)}`;   // the one date format inside the phone

let S = { phase: "loading" };           // server state
let Q = null, PERSONAS = {};            // question bank, persona fixtures
const ui = { drafts: {}, tab: "home", dataTab: "overview", notesView: "calendar", noteDay: null, calMonth: null, openAlert: null,
             trend: "sleep_duration", range: "30", rangeEnd: null, hist: null, histKey: "", step: 0, answers: {}, err: "", stage: "welcome", busy: false, toast: "", confirmReset: false };
const events = [];

// ---------------------------------------------------------------- api
// One session per browser (the hosted demo keeps each visitor's session apart; locally it is ignored).
const SID = (() => {
  const make = () => Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, "0")).join("");
  try { let id = localStorage.getItem("ally-sid"); if (!/^[0-9a-f]{32}$/.test(id || "")) { id = make(); localStorage.setItem("ally-sid", id); } return id; }
  catch { return make(); }
})();
async function api(path, body) {
  const headers = { "X-Ally-Session": SID };
  const r = await fetch("/api/" + path, body === undefined ? { headers } : { method: "POST", headers: { ...headers, "Content-Type": "application/json" }, body: JSON.stringify(body) });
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
// x-axis end labels; a window of half a year or more shows month and year instead of the day
function xLabels(from, to, W, R, L, H) {
  const long = (dt(to) - dt(from)) / 864e5 >= 180, f = (iso) => (long ? `${MONTH[dt(iso).getMonth()]} ${dt(iso).getFullYear()}` : dShort(iso));
  return `<text x="${L}" y="${H - 5}">${esc(f(from))}</text><text x="${W - R}" y="${H - 5}" text-anchor="end">${esc(f(to))}</text>`;
}
// The data line: solid between neighbouring days, a faint line across days without data, so a sparse
// window still shows its trend instead of a few loose dots. Returns the svg and whether a gap was bridged.
function trace(pts, val, X, Y) {
  const obs = pts.map((p, i) => (val(p) == null ? null : i)).filter((i) => i != null);
  let solid = "", faint = "", run = [];
  const flush = () => { if (run.length > 1) solid += `<polyline points="${run.join(" ")}" fill="none" stroke="var(--accent)" stroke-width="2" stroke-linejoin="round"/>`; run = []; };
  obs.forEach((i, k) => {
    const prev = obs[k - 1];
    if (prev != null && i - prev > 1) {
      flush();
      faint += `<line x1="${X(prev)}" y1="${Y(val(pts[prev]))}" x2="${X(i)}" y2="${Y(val(pts[i]))}" stroke="var(--accent)" stroke-width="1.4" opacity=".35"/>`;
    }
    run.push(`${X(i)},${Y(val(pts[i]))}`);
  });
  flush();
  const lonely = new Set(obs.filter((i, k) => obs[k - 1] !== i - 1 && obs[k + 1] !== i + 1));
  return { svg: faint + solid, gaps: !!faint, lonely };
}
const gapKey = `<span><i style="background:var(--accent);opacity:.35;height:2px;border-radius:0"></i>Days without data</span>`;
function lineChart(series, { height = 130, from, to, binDays = 1 } = {}) {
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
  const line = trace(pts, (p) => p.x, X, Y);
  const dense = pts.length > 60;          // long windows: dots only outside the usual range or on a day with no neighbour
  const dots = pts.map((p, i) => (p.x == null || (dense && !p.out && !line.lonely.has(i)) ? "" :
    `<circle cx="${X(i)}" cy="${Y(p.x)}" r="${p.out ? 4 : 2.2}" fill="${p.out ? "var(--out)" : "var(--accent)"}" stroke="#fff" stroke-width="${p.out ? 1.5 : 0}"/>`)).join("");
  const yl = [hi - padv, lo + padv].map((v) => `<text x="${L - 5}" y="${Y(v) + 3}" text-anchor="end">${esc(fmt(series.kind, v))}</text>`).join("");
  const xl = xLabels(from || pts[0].date, to || pts[pts.length - 1].date, W, R, L, H);
  return `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(series.label)} over time">${band}${muLine}${line.svg}${dots}${yl}${xl}</svg>
    <div class="key"><span><i style="background:var(--band)"></i>Usual range</span><span><i style="background:var(--out);border-radius:50%"></i>${binDays > 1 ? "Some days outside it" : "Outside it"}</span>${line.gaps ? gapKey : ""}${binDays > 1 ? `<span>Each point averages ${binDays} days</span>` : ""}</div>`;
}
function scoreChart(sc, { from, to } = {}) {
  const W = 330, H = 110, L = 28, R = 8, T = 8, B = 20, pts = sc.points;
  const max = Math.max(sc.threshold * 1.6, ...pts.map((p) => p.d ?? 0)) || 1;
  const X = (i) => L + (i * (W - L - R)) / Math.max(1, pts.length - 1), Y = (v) => T + (1 - v / max) * (H - T - B);
  const line = trace(pts, (p) => p.d, X, Y), path = line.svg;
  const dots = [...line.lonely].map((i) => `<circle cx="${X(i)}" cy="${Y(pts[i].d)}" r="2" fill="var(--accent)"/>`).join("");
  const marks = pts.map((p, i) => (p.alert ? `<line x1="${X(i)}" x2="${X(i)}" y1="${T}" y2="${H - B}" stroke="var(--out)" stroke-width="2" opacity=".7"/>` : "")).join("");
  return `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Overall change from your usual">
    <line x1="${L}" x2="${W - R}" y1="${Y(sc.threshold)}" y2="${Y(sc.threshold)}" stroke="var(--out)" stroke-dasharray="4 3" stroke-width="1"/>
    <text x="${L - 4}" y="${Y(sc.threshold) + 3}" text-anchor="end">alert</text>${marks}${path}${dots}
    ${xLabels(from || pts[0].date, to || pts[pts.length - 1].date, W, R, L, H)}</svg>
    <div class="key"><span><i style="background:var(--out)"></i>Message sent</span>${line.gaps ? gapKey : ""}</div>`;
}

// ---------------------------------------------------------------- icons
const IC = {
  home: '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 11l9-7 9 7"/><path d="M5 10v10h14V10"/></svg>',
  note: '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="3" width="16" height="18" rx="2"/><path d="M8 8h8M8 12h8M8 16h5"/></svg>',
  mascot: '<img class="mascot" src="assets/ally-mascot.png" alt="">',
  sun: '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.5 1.5M17.5 17.5L19 19M5 19l1.5-1.5M17.5 6.5L19 5"/></svg>',
  chart: '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 17l5-6 4 4 8-9"/><path d="M3 21h18"/></svg>',
  bell: '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 9a6 6 0 0112 0c0 6 2 7 2 7H4s2-1 2-7M10 20a2 2 0 004 0"/></svg>',
  user: '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="8" r="4"/><path d="M4 21c1-4 4-6 8-6s7 2 8 6"/></svg>',
  check: '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12l5 5 9-10"/></svg>',
  // navbar icons from the Figma frame (assets/nav-*.svg); Notes is the frame's rounded square, Alerts matches its stroke
  navHome: '<img src="assets/nav-home.svg" width="14.8791" height="16.119" alt="">',
  navData: '<img src="assets/nav-data.svg" width="17.3589" height="15.7057" alt="">',
  navProfile: '<img src="assets/nav-profile.svg" width="14.4661" height="16.1194" alt="">',
  navNotes: '<i class="sq"></i>',
  navBell: '<svg width="16" height="17" viewBox="0 0 24 24" fill="none" stroke="#535353" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M6 9a6 6 0 0112 0c0 6 2 7 2 7H4s2-1 2-7M10 20a2 2 0 004 0"/></svg>',
  diff: '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><path d="M12 7v6M12 17h.01"/></svg>',
};

// ---------------------------------------------------------------- render: root
function render() {
  const scr = $("#screen");
  $("#wake").hidden = S.ready !== false;
  if (S.phase !== "live") $("#lock").hidden = true;
  $("#onbBox").hidden = S.phase !== "onboarding";
  $("#timeBox").hidden = S.phase !== "live";
  $("#resetBox").hidden = S.phase !== "live";
  renderClock();
  const onb = S.phase !== "live";
  $("#phone").classList.toggle("onb", onb);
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
    scr.innerHTML = `<div class="scroll"><div class="hero"><div class="brand"><b>Ally</b>${IC.mascot}</div>
      <p class="tag">Welcome to Ally</p></div>
      <ul class="bul"><li>It starts from what <b>you</b> tell us and gradually learns from your watch and phone data.</li>
      <li>Answers are scored on this device. Nothing is sent anywhere.</li>
      <li>This information is only based on your provided data.</li>
      <li>The information you receive is not based on any live healthcare professional interpretations.</li></ul></div>
      <div class="nav"><button class="btn accent" id="go">Get started</button></div>`;
    $("#go").onclick = () => { ui.stage = "q"; ui.step = 0; render(); };
    return;
  }
  if (ui.stage === "building") {
    scr.innerHTML = `<div class="center"><div class="spinner"></div><b>Reading your answers…</b><small class="wait">This can take up to 5 minutes.</small></div>`;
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
  else input = `<textarea class="inp" id="txt" placeholder="In your own words…">${esc(a.text ?? "")}</textarea>${q.followup ? `<p class="note">${esc(q.followup)}</p>` : ""}`;
  const fu = q.followup && q.answer !== "text" ? `<div class="fu"><label for="fu">${esc(q.followup)} <i>(optional)</i></label><textarea class="inp" id="fu" style="min-height:76px">${esc(a.text ?? "")}</textarea></div>` : "";
  const last = ui.step === qs.length - 1;
  scr.innerHTML = `<div class="scroll"><div class="progress"><i style="width:${pct}%"></i></div>
    <div class="eyebrow">${ui.step + 1} / ${qs.length}</div><div class="q">${esc(q.wording)}</div>${input}${fu}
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
    ui.stage = "summary"; ui.tab = "home"; ui.err = "";
    log("Onboarding finished. Baseline built from the answers alone (day 0)");
  } catch (e) { ui.stage = "q"; ui.step = qs.length - 1; ui.err = e.message; }
  render();
}
const DIR = { 1: "higher", [-1]: "lower" };
function renderSummary(scr) {
  const p = S.profile;
  const f = (k) => p.features.find((x) => x.feature === k);
  const watch = (st, title) => (p.watch[st].length ? `<div class="card"><h3>${title}</h3>${p.watch[st].map((w) => `<div class="kv"><b>${esc(w.label)}</b><span>${DIR[w.direction]} than usual</span></div>`).join("")}</div>` : "");
  scr.innerHTML = `<div class="scroll"><div class="title">Here is what we understood</div><p class="sub">It improves as your watch and phone data comes in.</p>
    <div class="card"><h3>Your usual</h3>${["sleep_duration", "sleep_onset", "wake_time", "steps"].map((k) => f(k) ? `<div class="kv"><span>${esc(f(k).label)}</span><b>${esc(fmt(f(k).kind, f(k).mu))}</b></div>` : "").join("")}</div>
    ${watch("mania", "When you feel high, we watch for")}${watch("depression", "When you feel low, we watch for")}
    <div class="card"><h3>How we tell you</h3><div class="kv"><span>Tone</span><b>${esc(p.settings.tone || "default")}</b></div>
      <div class="kv"><span>Show numbers</span><b>${p.settings.show_data ? "Yes" : "No"}</b></div></div></div>
    <div class="nav"><button class="btn accent" id="start">Start using the app</button></div>`;
  $("#start").onclick = () => { ui.stage = "done"; render(); };
}

// ---------------------------------------------------------------- live app
function renderLive(scr) {
  S.notes = S.notes || {};               // a server from before notes existed sends none
  if (ui.stage === "summary") return renderSummary(scr);
  const unread = S.alerts.filter((a) => a.unread).length;
  let body = "";
  if (ui.openAlert) body = alertDetail(S.alerts.find((a) => a.id === ui.openAlert));
  else body = { home: homeView, data: dataView, notes: notesView, alerts: alertsView, profile: profileView }[ui.tab]();
  const tab = (k, label, icon, badge) => `<button class="tab ${ui.tab === k ? "on" : ""}" data-t="${k}"><span class="ico">${icon}</span>${label}${badge ? `<span class="badge">${badge}</span>` : ""}</button>`;
  scr.innerHTML = `<div class="scroll live" id="sc">${body}</div><nav class="tabs">${tab("home", "Home", IC.navHome)}${tab("data", "My data", IC.navData)}${tab("notes", "Notes", IC.navNotes)}${tab("alerts", "Alerts", IC.navBell, unread)}${tab("profile", "Profile", IC.navProfile)}</nav>${ui.toast ? `<div class="toast">${esc(ui.toast)}</div>` : ""}`;
  scr.querySelectorAll(".tab").forEach((b) => (b.onclick = () => { ui.tab = b.dataset.t; ui.openAlert = null; ui.noteDay = null; render(); }));
  bindLive(scr);
}
function bindLive(scr) {
  scr.querySelectorAll("[data-range]").forEach((b) => (b.onclick = () => { ui.range = b.dataset.range; if (ui.range === "all") ui.rangeEnd = null; render(); }));
  scr.querySelectorAll("[data-step]").forEach((b) => (b.onclick = () => stepRange(Number(b.dataset.step))));
  const hist = scr.querySelector("#hist");
  if (hist) {                    // swipe the charts sideways to slide the window (right = earlier)
    let x0 = null, y0 = null;
    hist.addEventListener("touchstart", (e) => { x0 = e.touches[0].clientX; y0 = e.touches[0].clientY; }, { passive: true });
    hist.addEventListener("touchend", (e) => {
      if (x0 == null || e.target.closest(".chips")) return;
      const dx = e.changedTouches[0].clientX - x0, dy = e.changedTouches[0].clientY - y0; x0 = null;
      if (Math.abs(dx) > 50 && Math.abs(dx) > 1.5 * Math.abs(dy)) stepRange(dx > 0 ? -1 : 1);
    }, { passive: true });
  }
  scr.querySelectorAll("[data-trend]").forEach((b) => (b.onclick = () => { ui.trend = b.dataset.trend; render(); }));
  scr.querySelectorAll("[data-open]").forEach((b) => (b.onclick = () => openAlert(b.dataset.open)));
  scr.querySelectorAll("[data-fb]").forEach((b) => (b.onclick = async () => {
    const [id, v] = b.dataset.fb.split("|");
    S = await api("feedback", { alert_id: id, confirmed: v === "yes" });
    log(`Replied "${v === "yes" ? "yes, this matches" : "not really"}" to the notification. Sensitivities ${v === "yes" ? "updated from the confirmed episode" : "left unchanged"}`);
    render();
  }));
  scr.querySelectorAll("[data-go]").forEach((b) => (b.onclick = () => { ui.tab = b.dataset.go; ui.openAlert = null; ui.noteDay = null; render(); }));
  scr.querySelectorAll("[data-seg]").forEach((b) => (b.onclick = () => { const [k, v] = b.dataset.seg.split("|"); ui[k] = v; render(); }));
  scr.querySelectorAll("[data-day]").forEach((b) => (b.onclick = () => { ui.tab = "notes"; ui.openAlert = null; ui.noteDay = b.dataset.day; render(); }));
  scr.querySelectorAll("[data-month]").forEach((b) => (b.onclick = () => { ui.calMonth = b.dataset.month; render(); }));
  const noteBack = scr.querySelector("#noteBack"); if (noteBack) noteBack.onclick = () => { ui.noteDay = null; render(); };
  const save = scr.querySelector("#noteSave"), del = scr.querySelector("#noteDel");
  const putNote = async (text) => {
    try { S = await api("note", { date: ui.noteDay, text }); } catch (e) {
      ui.toast = `Note not saved: ${e.message}`; render();
      return setTimeout(() => { ui.toast = ""; render(); }, 2500);
    }
    delete ui.drafts[ui.noteDay];
    log(text ? `Note saved for ${dShort(ui.noteDay)}` : `Note deleted for ${dShort(ui.noteDay)}`);
    ui.noteDay = null; ui.toast = text ? "Note saved" : "Note deleted"; render();
    setTimeout(() => { ui.toast = ""; if (S.phase === "live") render(); }, 1500);
  };
  const txt = scr.querySelector("#noteTxt");
  if (txt) txt.oninput = () => { ui.drafts[ui.noteDay] = txt.value; };
  if (save) save.onclick = () => putNote(txt.value);
  if (del) del.onclick = () => putNote("");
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

const isoDay = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
const seg = (key, opts) => `<div class="seg">${opts.map(([v, label]) => `<button class="${ui[key] === v ? "on" : ""}" data-seg="${key}|${v}">${label}</button>`).join("")}</div>`;
const alertOn = (iso) => S.alerts.find((a) => a.date === iso);

// Home: kept simple on purpose. No numbers, so people who don't want to see their data every day don't have to.
function homeView() {
  if (S.day < 0) {
    return `<div class="title">You're all set</div>
      <div class="card status"><div class="dot">${IC.check}</div><div><b>We're getting to know you</b></div></div>`;
  }
  const diff = S.cards.some((c) => c.out), fresh = S.alerts.find((a) => a.unread), note = S.notes[S.date];
  return `<div class="title">Good evening</div><p class="sub">${esc(dDay(S.date))}</p>
    <div class="card status ${diff ? "diff" : ""}"><div class="dot">${diff ? IC.diff : IC.check}</div>
      <div><b>${diff ? "Today looks a little different" : "Today looks like your usual"}</b>${diff ? "<span>One day on its own says little.</span>" : ""}</div></div>
    ${fresh ? `<div class="item" data-open="${esc(fresh.id)}"><div class="ic">${IC.bell}</div><div><b>New message from Ally</b><span>${esc(dDay(fresh.date))}</span></div><i class="unread"></i></div>` : ""}
    <div class="card"><h3>How was today?</h3>${note ? `<p class="clip">${esc(note)}</p>` : ""}
      <button class="btn block" data-day="${esc(S.date)}">${note ? "Edit note" : "Write a note"}</button></div>`;
}

// My Data: Overview (the former Today screen) and Trends.
function dataView() {
  const head = `<div class="title">My Data</div>${seg("dataTab", [["overview", "Overview"], ["trends", "Trends"]])}`;
  return head + (ui.dataTab === "trends" ? trendsBody() : overviewBody());
}
function overviewBody() {
  if (S.day < 0) {
    const p = S.profile;
    return `<div class="card"><h3>Your starting baseline</h3>${p.features.slice(0, 4).map((f) => `<div class="kv"><span>${esc(f.label)}</span><b>${esc(fmt(f.kind, f.mu))}</b></div>`).join("")}</div>`;
  }
  const out = S.cards.filter((c) => c.out), cards = S.cards.map((c) => {
    const note = c.x == null ? "Watch not worn" : c.out ? "Outside your usual" : "";
    return `<div class="metric ${c.out ? "out" : ""}"><div class="l">${esc(c.label)}</div><div class="v">${esc(fmt(c.kind, c.x))}</div>${note ? `<div class="u st">${note}</div>` : ""}${c.mu != null ? `<div class="u">Usual ${esc(fmt(c.kind, c.mu))}</div>` : ""}</div>`;
  }).join("");
  const lam = S.profile.lam, nd = Math.round(S.profile.n_eff);
  return `<p class="sub">${esc(dDay(S.date))}</p>
    <div class="card status ${out.length ? "diff" : ""}"><div class="dot">${out.length ? IC.diff : IC.check}</div>
      <div><b>${out.length ? "A little different today" : "Within your usual range"}</b></div></div>
    <div class="grid">${cards}</div>
    <div class="card"><h3>Your baseline</h3><div class="bar"><i class="sr" style="width:${Math.round(lam * 100)}%"></i><i class="sensor" style="width:${100 - Math.round(lam * 100)}%"></i></div>
      <div class="legend"><span>${Math.round(lam * 100)}% your answers</span><span>${100 - Math.round(lam * 100)}% your data (${nd} days)</span></div></div>`;
}
// Trends show one window of the history at a time: a preset length, latest first, stepped back with ‹ › or a swipe.
const RANGES = [["14", "2 wk"], ["30", "1 mo"], ["90", "3 mo"], ["all", "All"]];
const histKey = () => `${S.date}|${ui.range}|${ui.range === "all" ? "" : ui.rangeEnd || ""}`;
async function loadHistory() {
  const key = histKey();
  if (ui.histKey === key) return;
  ui.histKey = key;
  const q = new URLSearchParams({ days: ui.range });
  if (ui.rangeEnd && ui.range !== "all") q.set("end", ui.rangeEnd);
  try {
    const h = await api(`history?${q}`);
    if (ui.histKey === key) { ui.hist = { ...h, key }; render(); }
  } catch (e) { if (ui.histKey === key) { ui.histKey = ""; ui.toast = `Could not load your data: ${e.message}`; render(); setTimeout(() => { ui.toast = ""; render(); }, 2500); } }
}
const isoShift = (iso, days) => { const d = dt(iso); d.setDate(d.getDate() + days); return isoDay(d); };
function stepRange(dir) {        // -1: earlier window, +1: later window
  const h = ui.hist;
  if (!h || ui.range === "all" || (dir < 0 ? !h.has_prev : !h.has_next)) return;
  const end = dir < 0 ? isoShift(h.start, -1) : isoShift(h.end, Number(ui.range));
  ui.rangeEnd = end >= S.date ? null : end;
  render();
}
function rangeLabel(h) {
  const y0 = dt(h.start).getFullYear(), y1 = dt(h.end).getFullYear();
  return `${dShort(h.start)}${y0 !== y1 ? ` ${y0}` : ""} – ${dShort(h.end)} ${y1}`;
}
function trendsBody() {
  if (S.day < 0) return `<div class="empty">Trends appear after your first day of data.</div>`;
  const pick = `<div class="seg range">${RANGES.map(([v, label]) => `<button class="${ui.range === v ? "on" : ""}" data-range="${v}">${label}</button>`).join("")}</div>`;
  const h = ui.hist;
  if (ui.histKey !== histKey()) loadHistory();
  if (!h) return `${pick}<div class="empty">Loading…</div>`;
  const s = h.trends.find((t) => t.feature === ui.trend) || h.trends[0], m = s.summary;
  const opt = { from: h.start, to: h.end, binDays: h.bin_days };
  const nav = `<div class="rangenav"><button data-step="-1" ${h.has_prev && ui.range !== "all" ? "" : "disabled"} aria-label="Earlier">‹</button>
    <div><b>${esc(rangeLabel(h))}</b><span>${ui.range === "all" ? `All ${h.days} days` : h.has_next ? `${h.days} days` : `Last ${h.days} days`}</span></div>
    <button data-step="1" ${h.has_next && ui.range !== "all" ? "" : "disabled"} aria-label="Later">›</button></div>`;
  const rows = [["Average", fmt(s.kind, m.avg)], ["Your usual", fmt(s.kind, m.usual)],
    ["Days outside your usual", m.days_data ? `${m.days_out} of ${m.days_data}` : "No data"]];
  if (m.days_data < m.days) rows.push(["Days without watch data", `${m.days - m.days_data}`]);
  const n = h.score.alerts.length;
  return `${pick}${nav}<div class="hist ${h.key !== histKey() ? "loading" : ""}" id="hist">
    <div class="chips">${h.trends.map((t) => `<button class="chip ${t.feature === s.feature ? "on" : ""}" data-trend="${t.feature}">${esc(t.label)}</button>`).join("")}</div>
    <div class="card"><h3>${esc(s.label)}</h3>${lineChart(s, { height: 170, ...opt })}
      <div class="sum">${rows.map(([k, v]) => `<div class="kv"><span>${k}</span><b>${esc(v)}</b></div>`).join("")}</div></div>
    <div class="card"><h3>Overall change from your usual</h3>${scoreChart(h.score, opt)}
      <div class="sum"><div class="kv"><span>Messages from Ally</span><b>${n || "None"}</b></div></div></div></div>`;
}

// Notes: one note per day, as a calendar or a list.
function notesView() {
  if (ui.noteDay) return noteEditor(ui.noteDay);
  if (S.day < 0) return `<div class="title">My Notes</div><div class="empty">Notes open after your first day.</div>`;
  return `<div class="title">My Notes</div>${seg("notesView", [["calendar", "Calendar"], ["list", "List"]])}
    ${ui.notesView === "list" ? notesList() : calendar()}`;
}
function calendar() {
  const first = S.first_date.slice(0, 7), last = S.date.slice(0, 7);
  const ym = ui.calMonth && ui.calMonth >= first && ui.calMonth <= last ? ui.calMonth : last;
  const [y, m] = ym.split("-").map(Number);
  const shift = (k) => { const d = new Date(y, m - 1 + k, 1); return `${d.getFullYear()}-${pad(d.getMonth() + 1)}`; };
  const prev = shift(-1), next = shift(1);
  const lead = (new Date(y, m - 1, 1).getDay() + 6) % 7, days = new Date(y, m, 0).getDate();
  let cells = "";
  for (let i = 0; i < lead; i++) cells += `<span></span>`;
  for (let d = 1; d <= days; d++) {
    const iso = isoDay(new Date(y, m - 1, d)), on = iso >= S.first_date && iso <= S.date;
    const marks = `${S.notes[iso] ? '<i class="mk m-note"></i>' : ""}${alertOn(iso) ? '<i class="mk m-alert"></i>' : ""}`;
    cells += on ? `<button class="${iso === S.date ? "today" : ""}" data-day="${iso}">${d}<span class="mks">${marks}</span></button>` : `<span class="off">${d}</span>`;
  }
  return `<div class="card cal"><div class="calhead"><button ${prev < first ? "disabled" : ""} data-month="${prev}">‹</button><b>${MONTH[m - 1]} ${y}</b><button ${next > last ? "disabled" : ""} data-month="${next}">›</button></div>
    <div class="grid7 wd">${["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((w) => `<span>${w}</span>`).join("")}</div><div class="grid7">${cells}</div>
    <div class="key"><span><i class="mk m-note"></i>Note</span><span><i class="mk m-alert"></i>Message</span></div></div>`;
}
function notesList() {
  const days = Object.keys(S.notes);
  if (!days.length) return `<div class="empty">No notes yet.</div>`;
  return `<div class="list">${days.map((d) => `<div class="item" data-day="${d}"><div class="ic soft">${alertOn(d) ? IC.bell : IC.note}</div>
    <div><b>${esc(dDay(d))}</b><span class="clip">${esc(S.notes[d])}</span></div></div>`).join("")}</div>`;
}
function noteEditor(iso) {
  const a = alertOn(iso), text = S.notes[iso] || "", draft = ui.drafts[iso] ?? text;
  return `<button class="back" id="noteBack">‹ My Notes</button><div class="title">${iso === S.date ? "Today" : esc(dDay(iso))}</div>
    ${a ? `<div class="item" data-open="${esc(a.id)}"><div class="ic">${IC.bell}</div><div><b>Message from Ally</b></div></div>` : ""}
    <textarea class="inp" id="noteTxt" placeholder="How was your day?">${esc(draft)}</textarea>
    <div class="fb"><button class="btn accent" id="noteSave">Save</button>${text ? `<button class="btn" id="noteDel">Delete</button>` : ""}</div>`;
}
function alertsView() {
  if (!S.alerts.length) return `<div class="title">Alerts</div><div class="empty">No messages yet.</div>`;
  return `<div class="title">Alerts</div><div class="list">${S.alerts.map((a) => `<div class="item" data-open="${esc(a.id)}">
    <div class="ic">${IC.bell}</div><div><b>A change from your usual</b><span>${esc(dDay(a.date))}${a.feedback ? "" : " · No reply yet"}</span></div>${a.unread ? '<i class="unread"></i>' : ""}</div>`).join("")}</div>`;
}
function alertDetail(a) {
  const bullets = a.lines.slice(1).filter((l) => l.startsWith("- "));
  const fb = a.feedback ? `<div class="thanks">${a.feedback === "yes" ? "Thanks. Ally will learn from this." : "Thanks for letting us know."}</div>`
    : `<div class="card"><b>${esc(a.question)}</b><div class="fb"><button class="btn accent" data-fb="${esc(a.id)}|yes">Yes</button><button class="btn" data-fb="${esc(a.id)}|no">Not really</button></div></div>`;
  return `<button class="back" id="backBtn">‹ Alerts</button><div class="title">A change from your usual</div><p class="sub">${esc(dDay(a.date))} · ${a.time}</p>
    <div class="card msg"><p>${esc(a.headline.replace(/:$/, "."))}</p>${bullets.map((b) => `<p>• ${esc(b.slice(2))}</p>`).join("")}</div>
    ${a.care ? `<div class="card care"><div class="who">${IC.mascot}From Ally</div><p><b>${esc(a.care.line)}</b></p><p>${esc(a.care.advice)}</p></div>` : ""}
    ${a.show_data ? a.features.map((f) => `<div class="card"><h3>${esc(f.label)}</h3>${lineChart(f.series, { height: 150 })}</div>`).join("") : ""}
    ${fb}<button class="btn ghost block" data-day="${esc(a.date)}">${S.notes[a.date] ? "Your note" : "Write a note"}</button>
    <p class="note">Not a diagnosis.</p>`;
}
function profileView() {
  const p = S.profile, w = (st, title) => (p.watch[st].length ? `<div class="card"><h3>${title}</h3>${p.watch[st].map((x) => `<div class="kv"><b>${esc(x.label)}</b><span>${DIR[x.direction]} than usual</span></div>`).join("")}</div>` : "");
  return `<div class="title">Profile</div>
    <div class="card"><h3>Baseline today</h3>${p.features.slice(0, 5).map((f) => `<div class="kv"><span>${esc(f.label)}</span><b>${esc(fmt(f.kind, f.mu))}</b></div>`).join("")}
      <div class="bar"><i class="sr" style="width:${Math.round(p.lam * 100)}%"></i><i class="sensor" style="width:${100 - Math.round(p.lam * 100)}%"></i></div>
      <div class="legend"><span>${Math.round(p.lam * 100)}% answers</span><span>${100 - Math.round(p.lam * 100)}% data</span></div></div>
    ${w("mania", "When you feel high, we watch")}${w("depression", "When you feel low, we watch")}
    <div class="card"><h3>Notifications</h3><div class="kv"><span>Tone</span><b>${esc(p.settings.tone || "default")}</b></div><div class="kv"><span>Show numbers</span><b>${p.settings.show_data ? "Yes" : "No"}</b></div></div>
    <button class="btn block" id="redo">${ui.confirmReset ? "Tap again to delete everything" : "Redo onboarding"}</button>`;
}

// ---------------------------------------------------------------- lock screen with notification
function renderLock() {
  const lock = $("#lock"), fresh = S.phase === "live" ? S.alerts.filter((a) => a.unseen) : [];
  if (!fresh.length) { lock.hidden = true; $("#phone").classList.remove("locked"); return; }
  const a = fresh[0];
  lock.hidden = false; $("#phone").classList.add("locked");
  lock.innerHTML = `<div class="lt">${esc(FULLWEEK[dt(a.date).getDay()])}, ${esc(dShort(a.date))}</div><div class="big">${a.time}</div>
    <div class="banner" id="banner"><div class="appic">${IC.mascot}</div>
      <div style="flex:1"><div class="t"><span>Ally</span><span>now</span></div><b>A change from your usual</b><p>${esc(a.headline.replace(/[:.]$/, "") + ".")}${fresh.length > 1 ? ` (+${fresh.length - 1} more)` : ""}</p></div></div>`;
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
  ui.openAlert = null; ui.noteDay = null; ui.stage = "done";
  const got = S.alerts.filter((a) => a.unseen);
  log(`${S.day - day0} day${S.day - day0 === 1 ? "" : "s"} passed. Watch data synced for ${dShort(S.date)}`);
  if (S.alerts.length > before) log(`Notification delivered: ${got[0]?.headline.replace(/:$/, "")}`);
  render();
}
async function resetApp() {
  S = await api("reset", {}); ui.stage = "welcome"; ui.step = 0; ui.answers = {}; ui.confirmReset = false; ui.tab = "home"; ui.openAlert = null; ui.noteDay = null; ui.calMonth = null; ui.drafts = {};
  ui.rangeEnd = null; ui.hist = null; ui.histKey = "";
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
  // Woken from sleep: the server is still loading the model. Check until it is ready.
  while (S.ready === false) {
    await new Promise((ok) => setTimeout(ok, 5000));
    if (ui.stage === "building") continue;
    try { S = await api("state"); } catch { continue; }
    render();
  }
})();
