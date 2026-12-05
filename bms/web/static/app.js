// AGV Battery Monitor - dashboard for the existing backend (bms_live.py --json).
// The page receives the untouched data-contract line once per second from web/server.py.
// No build step, no internet needed.
import { LineChart } from "./charts.js";
import { applyStatic, code, getLang, initLang, num, setLang, t } from "./i18n.js";
import { CONTRACT_KEYS, SIGNALS, adapt, levelOf } from "./signals.js";

const HISTORY_KEEP_S = 60 * 60;
const MAX_ALARMS_SHOWN = 4;
const MAX_EVENTS = 100;
const ALARM_HOLD_MS = 5000;     // an alarm stays visible this long after it cleared (no flicker)
const FRESH_S = 3;              // backend line older than this = no fresh data
const NO_DATA_S = 5;            // alarm when the backend is silent for this long
const HIDE_VALUES_MS = 10000;   // offline longer than this -> old values are replaced by "–"
const WATCHDOG_MS = 6000;       // no message from the server for this long = not connected

// Trend tabs. To add a chart: add an entry (same unit per chart). The key must also be
// in HISTORY_FIELDS of web/server.py.  minSpan = smallest y-range shown.
const CHARTS = [
  { id: "voltage", label: "chart.voltage", keys: ["pack_voltage"], minSpan: 1 },
  { id: "current", label: "chart.current", keys: ["current"], minSpan: 4 },
  { id: "power", label: "chart.power", keys: ["power"], minSpan: 100 },
  { id: "soc", label: "chart.soc", keys: ["soc"], minSpan: 10 },
  { id: "temp", label: "chart.temp", keys: ["temp_pack", "temp_ambient"], minSpan: 5 },
  { id: "cells", label: "chart.cells", keys: ["cell_min", "cell_max"], minSpan: 0.05 },
  { id: "mismatch", label: "chart.mismatch", keys: ["cell_mismatch_mv"], minSpan: 20 },
];
const HISTORY_KEYS = [...new Set(CHARTS.flatMap((c) => c.keys))];
const SERIES_COLORS = ["--accent", "--discharge", "--ok", "--alarm"];
const LIMIT_KEYS = ["soc", "pack_voltage", "temp_pack", "temp_ambient", "cell_mismatch_mv"];
const FLAG_KEYS = ["fet_charge", "fet_discharge", "precharge_ok", "charger_connected"];
const INFO_KEYS = ["pack_type", "serial", "sw_version", "num_cells", "charge_cycles", "hours_discharge",
  "hours_charge", "hours_idle", "event_count", "bms_clock"];

const $ = (id) => document.getElementById(id);
const state = {
  v: null,             // values made from the last contract line (see signals.js)
  raw: null,           // the last contract line, untouched
  server: null,        // status of web/server.py
  msgAt: 0,            // when the last message arrived (browser clock, ms)
  lastTs: null,        // "ts" of the last contract line (to detect a new line)
  connected: false,
  everConnected: false,
  offlineSince: 0,
  clockOffset: 0,      // browser clock - server clock (the Pi clock may be wrong without internet)
  history: {},         // key -> [[t, v], ...]   (server time)
  alarms: [],
  alarmState: new Map(),
  events: [],
  rangeMin: 15,
  chart: "voltage",
  cellCount: 0,
  rawKeys: "",
};

// ------------------------------------------------------------------ helpers
// Create an element safely (text never becomes HTML).
function el(tag, props = {}, children = []) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === "text") node.textContent = v;
    else if (k === "class") { if (v) node.className = v; }
    else node.setAttribute(k, v);
  }
  for (const c of children) node.append(c);
  return node;
}

const cellNo = (key) => (/^cell_\d+$/.test(key) ? +key.split("_")[1] : null);
const meta = (key) => (cellNo(key) ? SIGNALS.cell : SIGNALS[key]);

function label(key) {
  const m = meta(key);
  if (!m) return key;
  const name = getLang() === "de" ? (m.de || m.en) : m.en;
  return cellNo(key) ? `${name} ${cellNo(key)}` : name;
}

function fmt(key, value, withUnit = false) {
  const m = meta(key);
  if (value === null || value === undefined || value === "") return "–";
  if (typeof value === "boolean") return value ? t("on") : t("off");
  if (m?.kind === "flags") return String(value).split(",").filter(Boolean).map(code).join(", ") || "–";
  if (typeof value !== "number") return String(value);
  const text = num(value, m?.precision ?? 2);
  return withUnit && m?.unit ? `${text} ${m.unit}` : text;
}

const levelName = (key, value) => levelOf(meta(key), value)?.level ?? null;

function setLevelClass(node, lvl) {
  node.classList.remove("lvl-warning", "lvl-alarm");
  if (lvl) node.classList.add(`lvl-${lvl}`);
}

function fmtHours(h) {
  if (typeof h !== "number" || !isFinite(h)) return "–";
  if (h > 99) return "> 99 h";
  const hh = Math.floor(h), mm = Math.floor((h - hh) * 60);
  return t("time.hm", { h: hh, m: String(mm).padStart(2, "0") });
}

function clockTime(ms) {
  const d = new Date(ms);
  const p = (n) => String(n).padStart(2, "0");
  return `${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`;
}

// --------------------------------------------------------- connection state
function lineAge() {
  const age = state.server?.last_line_age_s;
  if (age === null || age === undefined) return null;
  return age + (Date.now() - state.msgAt) / 1000;
}
const dataFresh = () => state.connected && lineAge() !== null && lineAge() <= FRESH_S;
const online = () => dataFresh() && state.raw?.bms_online === true;
// Old values stay visible (dimmed) for a few seconds, then they are hidden.
const showValues = () => online() || (state.v !== null && Date.now() - state.offlineSince < HIDE_VALUES_MS);
const val = (key) => (showValues() && state.v ? state.v[key] : null);

// ------------------------------------------------------------------- alarms
function rawAlarms() {
  const out = [];
  if (!state.connected) {
    if (state.everConnected) out.push({ id: "server", kind: "server", level: "alarm" });
    return out;
  }
  const srv = state.server || {}, backend = srv.backend || {};
  if (backend.state === "stopped") {
    out.push({ id: "backend", kind: "backend", level: "alarm", detail: backend.detail || "" });
    return out;
  }
  const age = lineAge();
  if (age === null) {
    if ((srv.uptime_s ?? 0) > 8) out.push({ id: "nodata", kind: "nodata", level: "alarm", age: srv.uptime_s });
    return out;
  }
  if (age > NO_DATA_S) { out.push({ id: "nodata", kind: "nodata", level: "alarm", age: Math.round(age) }); return out; }
  if (state.raw?.bms_online !== true) { out.push({ id: "offline", kind: "offline", level: "alarm" }); return out; }
  const v = state.v;
  const check = (key, value) => {
    const r = levelOf(meta(key), value);
    if (r) out.push({ id: key, kind: "limit", signal: key, value, ...r });
  };
  LIMIT_KEYS.forEach((key) => check(key, v[key]));
  v.cells.forEach((cv, i) => check(`cell_${i + 1}`, cv));
  return out;
}

function addEvent(type, alarm) {
  state.events.unshift({ t: Date.now(), type, alarm });
  if (state.events.length > MAX_EVENTS) state.events.length = MAX_EVENTS;
  renderEvents();
}

function evaluateAlarms() {
  const now = Date.now(), active = new Set();
  for (const alarm of rawAlarms()) {
    active.add(alarm.id);
    const known = state.alarmState.get(alarm.id);
    if (!known) {
      state.alarmState.set(alarm.id, { alarm, lastTrue: now, since: now });
      addEvent("raised", alarm);
      continue;
    }
    const escalated = alarm.level === "alarm" && known.alarm.level === "warning";
    known.alarm = alarm; known.lastTrue = now;
    if (escalated) addEvent("raised", alarm);
  }
  for (const [id, known] of [...state.alarmState]) {
    if (active.has(id)) continue;
    // A value alarm that vanishes because the battery went offline is not "cleared".
    if (known.alarm.kind === "limit" && !online()) state.alarmState.delete(id);
    else if (now - known.lastTrue >= ALARM_HOLD_MS) { state.alarmState.delete(id); addEvent("cleared", known.alarm); }
  }
  state.alarms = [...state.alarmState.values()]
    .sort((a, b) => (a.alarm.level === b.alarm.level ? a.since - b.since : a.alarm.level === "alarm" ? -1 : 1))
    .map((k) => k.alarm);
}

function alarmText(a) {
  if (a.kind === "limit") {
    const m = meta(a.signal), unit = m?.unit ? ` ${m.unit}` : "", p = m?.precision ?? 2;
    return t("alarm.limit", {
      label: label(a.signal),
      value: num(a.value, p) + unit,
      word: t(a.direction === "low" ? "alarm.below" : "alarm.above"),
      limit: num(a.limit, p) + unit,
    });
  }
  if (a.kind === "offline") return t("alarm.bmsoffline");
  if (a.kind === "nodata") return t("alarm.nodata", { s: a.age });
  if (a.kind === "backend") return t("alarm.backend", { detail: a.detail || "" });
  if (a.kind === "server") return t("alarm.server");
  return a.id;
}

const alarmShort = (a) => (a.kind === "limit" ? label(a.signal) : alarmText(a));

// ------------------------------------------------------- theme + language
function initTheme() {
  let saved = null;
  try { saved = localStorage.getItem("agv-theme"); } catch { /* storage blocked */ }
  if (saved === "dark" || saved === "light") document.documentElement.dataset.theme = saved;
  $("theme-btn").addEventListener("click", () => {
    const dark = document.documentElement.dataset.theme
      ? document.documentElement.dataset.theme === "dark"
      : matchMedia("(prefers-color-scheme: dark)").matches;
    const next = dark ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    try { localStorage.setItem("agv-theme", next); } catch { /* ignore */ }
    drawChart();
  });
}

function refreshLanguage() {
  applyStatic();
  $("lang-btn").textContent = getLang() === "de" ? "EN" : "DE";   // shows the language you can switch to
  chart.emptyText = t("trends.wait");
  chart.formatNumber = (v, decimals) => num(v, decimals);
  state.cellCount = 0;      // force a rebuild of the lists that contain names
  state.rawKeys = "";
  buildStatic();
  render();
  renderEvents();
  drawChart();
}

// ---------------------------------------------------------------- building
function buildStatic() {
  $("flags").replaceChildren(...FLAG_KEYS.map((k) =>
    el("li", { "data-key": k }, [el("span", { text: label(k) }), el("span", { class: "flag", text: "–" })])));
  $("info-list").replaceChildren(...INFO_KEYS.flatMap((k) =>
    [el("dt", { text: label(k) }), el("dd", { "data-key": k, text: "–" })]));
  $("chart-tabs").replaceChildren(...CHARTS.map((c) => el("button", {
    type: "button", role: "tab", "data-chart": c.id, class: c.id === state.chart ? "active" : "", text: t(c.label),
  })));
}

function buildCells(count) {
  state.cellCount = count;
  const bars = $("cell-bars");
  bars.style.setProperty("--cells", Math.max(count, 1));
  bars.replaceChildren(...Array.from({ length: count }, (_, i) =>
    el("div", { class: "cell", "data-n": String(i + 1), title: label(`cell_${i + 1}`) }, [
      el("span", { class: "cell-v", text: "–" }),
      el("div", { class: "cell-track" }, [el("div", { class: "cell-fill" })]),
      el("span", { class: "cell-n", text: String(i + 1) }),
    ])));
}

function bindEvents() {
  $("chart-tabs").addEventListener("click", (e) => {
    const b = e.target.closest("button[data-chart]");
    if (!b) return;
    state.chart = b.dataset.chart;
    document.querySelectorAll("#chart-tabs button").forEach((x) => x.classList.toggle("active", x === b));
    drawChart();
  });
  $("range-seg").addEventListener("click", (e) => {
    const b = e.target.closest("button[data-min]");
    if (!b) return;
    state.rangeMin = +b.dataset.min;
    document.querySelectorAll("#range-seg button").forEach((x) => x.classList.toggle("active", x === b));
    $("csv-link").href = `api/export.csv?minutes=${state.rangeMin}`;
    drawChart();
  });
  $("all-search").addEventListener("input", filterSignals);
  $("all-details").addEventListener("toggle", render);
  $("lang-btn").addEventListener("click", () => {
    setLang(getLang() === "de" ? "en" : "de");
    refreshLanguage();
  });
}

// ---------------------------------------------------------------- rendering
function render() {
  updateConnection();
  const on = online();
  document.body.classList.toggle("offline", !on);

  // overview
  const soc = val("soc");
  $("soc-value").textContent = typeof soc === "number" ? `${num(soc, 0)} %` : "–";
  const arc = $("soc-arc");
  arc.style.strokeDashoffset = String(326.7 * (1 - Math.max(0, Math.min(100, soc ?? 0)) / 100));
  const socLevel = levelName("soc", soc);
  arc.style.stroke = socLevel === "alarm" ? "var(--alarm)" : socLevel === "warning" ? "var(--warn)" : "var(--ok)";

  const st = val("state");
  const chip = $("state-chip");
  chip.textContent = on ? code(st) : code("offline");
  chip.dataset.state = !on ? "unknown" : st === "charging" ? "charging" : st === "discharging" ? "discharging"
    : st === "charger_connected" ? "charger" : "idle";
  $("capacity-text").textContent = t("cap.remaining", {
    a: fmt("remaining_ah", val("remaining_ah")), b: fmt("nominal_ah", val("nominal_ah")),
  });

  $("kpi-voltage").textContent = fmt("pack_voltage", val("pack_voltage"));
  $("kpi-current").textContent = fmt("current", val("current"));
  const hint = $("kpi-current-hint");
  hint.className = "kpi-hint" + (st === "charging" ? " charge" : st === "discharging" ? " discharge" : "");
  hint.textContent = st === "charging" ? t("kpi.into") : st === "discharging" ? t("kpi.outof") : "";
  $("kpi-power").textContent = fmt("power", val("power"));
  if (st === "discharging") { $("kpi-time-label").textContent = t("kpi.time.empty"); $("kpi-time").textContent = fmtHours(val("time_to_empty_h")); }
  else if (st === "charging") { $("kpi-time-label").textContent = t("kpi.time.full"); $("kpi-time").textContent = fmtHours(val("time_to_full_h")); }
  else { $("kpi-time-label").textContent = t("kpi.time"); $("kpi-time").textContent = "–"; }

  // temperatures
  document.querySelectorAll(".temp").forEach((node) => {
    const v = val(node.dataset.key);
    node.querySelector(".temp-val").textContent = fmt(node.dataset.key, v);
    node.querySelector(".meter-fill").style.width = `${typeof v === "number" ? Math.max(0, Math.min(100, (v / 60) * 100)) : 0}%`;
    setLevelClass(node, levelName(node.dataset.key, v));
  });
  $("temp-hint").textContent = t("temp.hint", { w: num(SIGNALS.temp_pack.warn_high, 0) });

  // status flags
  document.querySelectorAll("#flags li").forEach((li) => {
    const v = val(li.dataset.key);
    const f = li.querySelector(".flag");
    f.textContent = v === undefined || v === null ? "–" : v ? t("on") : t("off");
    f.classList.toggle("on", v === true);
  });
  $("status-text").textContent = t("status.bms", { s: fmt("status", val("status")) });

  // cells
  const cells = val("cells") || [];
  if (cells.length !== state.cellCount && (cells.length || !state.v)) buildCells(cells.length);
  const min = val("cell_min"), max = val("cell_max");
  const haveStats = typeof min === "number" && typeof max === "number";
  const spread = haveStats ? max - min : 0;
  document.querySelectorAll(".cell").forEach((node) => {
    const n = +node.dataset.n, v = cells[n - 1];
    node.querySelector(".cell-v").textContent = fmt("cell_1", v);
    const pct = typeof v !== "number" ? 0 : (haveStats && spread > 0) ? 18 + 82 * (v - min) / spread : 60;
    node.querySelector(".cell-fill").style.height = `${Math.max(0, Math.min(100, pct))}%`;
    node.classList.toggle("min", haveStats && spread > 0 && n === val("cell_min_index"));
    node.classList.toggle("max", haveStats && spread > 0 && n === val("cell_max_index"));
    setLevelClass(node, levelName("cell_1", v));
  });
  $("cell-min").textContent = fmt("cell_min", min, true);
  $("cell-max").textContent = fmt("cell_max", max, true);
  $("cell-avg").textContent = fmt("cell_avg", val("cell_avg"), true);
  const mm = val("cell_mismatch_mv");
  $("cell-mismatch").textContent = `Δ ${fmt("cell_mismatch_mv", mm)} mV`;
  setLevelClass($("cell-mismatch"), levelName("cell_mismatch_mv", mm));
  $("cell-scale").textContent = haveStats
    ? t("cells.hint", { lo: fmt("cell_min", min), hi: fmt("cell_max", max) })
    : t("cells.wait");

  // info
  document.querySelectorAll("#info-list dd").forEach((dd) => { dd.textContent = fmt(dd.dataset.key, val(dd.dataset.key), true); });
  const pack = state.v?.pack_type, nominal = state.v?.nominal_ah;
  $("subtitle").textContent = pack && nominal ? t("app.subtitle", { pack, ah: num(nominal, 0) }) : t("app.subtitle.empty");

  // alarms
  const bar = $("alarm-bar");
  bar.hidden = state.alarms.length === 0;
  if (state.alarms.length) {
    bar.dataset.level = state.alarms.some((a) => a.level === "alarm") ? "alarm" : "warning";
    const items = state.alarms.slice(0, MAX_ALARMS_SHOWN).map((a) =>
      el("span", { class: "alarm-item", "data-level": a.level, text: alarmText(a) }));
    if (state.alarms.length > MAX_ALARMS_SHOWN) {
      items.push(el("span", { class: "alarm-more", text: t("alarm.more", { n: state.alarms.length - MAX_ALARMS_SHOWN }) }));
    }
    bar.replaceChildren(...items);
  }

  renderSystem();
  renderAllSignals();
}

function renderSystem() {
  const srv = state.server;
  if (!srv || !state.connected) {
    ["diag-source", "diag-backend", "diag-last", "diag-lines", "diag-rec", "diag-clients", "diag-uptime"]
      .forEach((id) => { $(id).textContent = "–"; });
    return;
  }
  const backend = srv.backend || {};
  $("diag-source").textContent = [t(`mode.${backend.mode}`), backend.detail].filter(Boolean).join(" · ");
  $("diag-backend").textContent = t(`backend.${backend.state}`)
    + (backend.restarts ? ` · ${t("diag.restarts", { n: backend.restarts })}` : "");
  const age = lineAge();
  $("diag-last").textContent = age === null ? "–" : age < 1.5 ? t("age.now") : t("diag.last.value", { s: age.toFixed(0) });
  $("diag-lines").textContent = (srv.lines_total ?? 0).toLocaleString(getLang());
  $("diag-rec").textContent = srv.recording?.active ? t("rec.on", { folder: srv.recording.folder }) : t("rec.off");
  $("diag-clients").textContent = String(srv.clients ?? "–");
  const up = srv.uptime_s ?? 0;
  $("diag-uptime").textContent = t("time.uptime", { h: Math.floor(up / 3600), m: String(Math.floor((up % 3600) / 60)).padStart(2, "0") });
  $("version").textContent = srv.version ? `v${srv.version}` : "";
}

// "All signals": every key of the data-contract line. Keys the team adds later appear by themselves.
function rawValueText(key, value) {
  if (value === null || value === undefined || value === "") return "–";
  if (Array.isArray(value)) {
    if (key === "status") return fmt("status", value.map((s) => String(s).toLowerCase()).join(","));
    const decimals = key === "cell_v" ? 3 : 1;
    return value.map((x) => (typeof x === "number" ? num(x, decimals) : String(x))).join(" · ") || "–";
  }
  const mapped = CONTRACT_KEYS[key];
  if (mapped && typeof value === "number") return fmt(mapped, value, true);
  if (typeof value === "boolean") return value ? t("on") : t("off");
  return String(value);
}

function renderAllSignals() {
  const raw = state.raw;
  const keys = raw ? Object.keys(raw) : [];
  $("all-count").textContent = t("all.count", { n: keys.length });
  if (!$("all-details").open) return;
  const body = $("all-table").querySelector("tbody");
  if (keys.join("|") !== state.rawKeys) {
    state.rawKeys = keys.join("|");
    body.replaceChildren(...keys.map((k) => {
      const name = CONTRACT_KEYS[k] ? label(CONTRACT_KEYS[k]) : k === "cell_v" ? t("cells.title") : k === "temp_c" ? t("temp.title") : k;
      return el("tr", { "data-key": k, "data-search": `${name} ${k}`.toLowerCase() }, [
        el("td", { text: name }), el("td", { class: "v", text: "–" }), el("td", { class: "mono", text: k }),
      ]);
    }));
    filterSignals();
  }
  body.querySelectorAll("tr").forEach((tr) => { tr.querySelector(".v").textContent = rawValueText(tr.dataset.key, raw[tr.dataset.key]); });
}

function filterSignals() {
  const q = $("all-search").value.trim().toLowerCase();
  $("all-table").querySelectorAll("tbody tr").forEach((tr) => { tr.hidden = !!q && !tr.dataset.search.includes(q); });
}

function updateConnection() {
  let s = "connecting", text = t("conn.connecting");
  if (!state.connected) { if (state.everConnected) { s = "error"; text = t("conn.noserver"); } }
  else {
    const backend = state.server?.backend || {};
    if (backend.state === "stopped") { s = "error"; text = t("conn.error"); }
    else if (!online()) { s = "offline"; text = t("conn.offline"); }
    else if (backend.mode === "replay") { s = "replay"; text = t("conn.replay"); }
    else { s = "live"; text = t("conn.live"); }
  }
  $("conn").dataset.state = s;
  $("conn-text").textContent = text;
}

function tickAge() {
  const age = lineAge();
  if (!state.connected || age === null) { $("age").textContent = "–"; return; }
  $("age").textContent = age < 1.5 ? t("age.now") : t("age.ago", { s: age.toFixed(0) });
}

// ---------------------------------------------------------------- event log
function renderEvents() {
  const list = $("event-list");
  if (!state.events.length) { list.replaceChildren(el("li", {}, [el("span", { class: "empty", text: t("events.empty") })])); return; }
  list.replaceChildren(...state.events.map((e) => {
    const a = e.alarm;
    const kind = e.type === "cleared" ? "cleared" : e.type === "raised" ? a.level : "info";
    const text = e.type === "opened" ? t("events.opened")
      : e.type === "cleared" ? t("events.cleared", { x: alarmShort(a) }) : alarmText(a);
    return el("li", { "data-kind": kind }, [el("time", { text: clockTime(e.t) }), el("span", { class: "ev-dot" }), el("span", { text })]);
  }));
}

// ------------------------------------------------------------------ charts
let chart;
function drawChart() {
  const def = CHARTS.find((c) => c.id === state.chart) || CHARTS[0];
  const series = def.keys.map((k, i) => ({
    label: label(k),
    unit: meta(k)?.unit || "",
    precision: meta(k)?.precision ?? 2,
    color: getComputedStyle(document.documentElement).getPropertyValue(SERIES_COLORS[i % SERIES_COLORS.length]).trim(),
    points: state.history[k] || [],
  }));
  chart.setData(series, state.rangeMin * 60, Date.now() / 1000, def.minSpan || 0, state.clockOffset);
}

function addSample(t0, values, isOnline) {
  for (const k of HISTORY_KEYS) {
    const arr = state.history[k] || (state.history[k] = []);
    if (arr.length && t0 <= arr[arr.length - 1][0]) continue;       // already known (after a reconnect)
    const v = isOnline && typeof values[k] === "number" ? values[k] : null;
    arr.push([t0, v]);
    const cut = t0 - HISTORY_KEEP_S;
    while (arr.length && arr[0][0] < cut) arr.shift();
  }
}

// --------------------------------------------------------------- networking
async function loadHistory() {
  try {
    const data = await (await fetch(`api/history?minutes=${HISTORY_KEEP_S / 60}`)).json();
    const history = {};
    data.keys.forEach((k, i) => { history[k] = data.rows.map((row) => [row[0], row[i + 1]]); });
    state.history = history;
    drawChart();
  } catch { /* the live lines will fill the charts */ }
}

function handleMessage(msg) {
  if (msg.type !== "data") return;
  state.msgAt = Date.now();
  state.server = msg.server || null;
  const offset = Date.now() / 1000 - msg.t;
  if (Math.abs(offset - state.clockOffset) > 2) state.clockOffset = offset;     // ignore small network jitter
  if (msg.data && typeof msg.data === "object") {
    state.raw = msg.data;
    state.v = adapt(msg.data);
    if (msg.data.ts !== state.lastTs) {                                        // a new line from the backend
      state.lastTs = msg.data.ts;
      addSample(msg.t, state.v, msg.data.bms_online === true);
      drawChart();
    }
  }
  update();
}

// Re-check everything (also called by the timer, so a silent server is noticed).
function update() {
  if (state.connected && Date.now() - state.msgAt > WATCHDOG_MS) state.connected = false;
  if (online()) state.offlineSince = 0;
  else if (!state.offlineSince) state.offlineSince = Date.now();
  evaluateAlarms();
  render();
  tickAge();
}

function connect() {
  const source = new EventSource("api/stream");
  source.onopen = () => {
    state.connected = true;
    state.everConnected = true;
    state.msgAt = Date.now();
    loadHistory();
  };
  source.onmessage = (ev) => {
    let msg;
    try { msg = JSON.parse(ev.data); } catch { return; }
    state.connected = true;
    handleMessage(msg);
  };
  source.onerror = () => {
    state.connected = false;
    update();
    if (source.readyState === EventSource.CLOSED) {      // the browser gave up -> try again ourselves
      source.close();
      setTimeout(connect, 5000);
    }
  };
}

function init() {
  initLang();
  chart = new LineChart($("chart"));
  initTheme();
  bindEvents();
  state.offlineSince = Date.now();
  state.events.push({ t: Date.now(), type: "opened", alarm: null });
  refreshLanguage();
  connect();
  setInterval(update, 1000);
  setInterval(drawChart, 2000);    // keep the time axis moving even without new samples
}

init();
