// AGV Battery Monitor - dashboard logic (no build step, no internet needed).
import { LineChart } from "./charts.js";
import { applyStatic, code, getLang, initLang, num, setLang, t } from "./i18n.js";

const HISTORY_KEEP_S = 60 * 60;
const MAX_ALARMS_SHOWN = 4;

// Trend tabs. To add a chart: add an entry with signal keys (same unit per chart).
// minSpan = smallest y-range shown, so tiny sensor noise does not look like big jumps.
const CHARTS = [
  { id: "voltage", label: "chart.voltage", keys: ["bms.pack_voltage"], minSpan: 1 },
  { id: "current", label: "chart.current", keys: ["bms.current"], minSpan: 4 },
  { id: "power", label: "chart.power", keys: ["bms.power"], minSpan: 100 },
  { id: "soc", label: "chart.soc", keys: ["bms.soc"], minSpan: 10 },
  { id: "temp", label: "chart.temp", keys: ["bms.temp_pack", "bms.temp_ambient"], minSpan: 5 },
  { id: "cells", label: "chart.cells", keys: ["bms.cell_min", "bms.cell_max"], minSpan: 0.05 },
  { id: "mismatch", label: "chart.mismatch", keys: ["bms.cell_mismatch_mv"], minSpan: 20 },
];
const SERIES_COLORS = ["--accent", "--discharge", "--ok", "--alarm"];

const FLAG_KEYS = ["bms.fet_charge", "bms.fet_discharge", "bms.precharge_ok", "bms.charger_connected", "bms.motor_connected"];
const INFO_KEYS = ["bms.pack_type", "bms.serial", "bms.sw_msp", "bms.sw_pic", "bms.charge_cycles", "bms.hours_discharge",
  "bms.hours_charge", "bms.hours_idle", "bms.event_count", "bms.bms_clock"];

const $ = (id) => document.getElementById(id);
const state = {
  meta: {},            // key -> signal metadata
  devices: [],
  version: "",
  snap: null,          // last snapshot
  snapAt: 0,           // local time when the snapshot arrived
  clockOffset: 0,      // viewer clock - server clock (the Pi clock may be wrong without internet)
  history: {},         // key -> [[t, v], ...]   (server time)
  events: [],
  eventSeq: -1,
  rangeMin: 15,
  chart: "voltage",
  wsOpen: false,
  retry: 1000,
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

function label(key) {
  const m = state.meta[key];
  if (!m) return key;
  return (getLang() === "de" && m.label_de) ? m.label_de : m.label;
}

function deviceTitle(id) {
  const d = state.devices.find((x) => x.id === id);
  if (!d) return id || "";
  return (getLang() === "de" && d.title_de) ? d.title_de : d.title;
}

function fmt(key, value, withUnit = false) {
  const m = state.meta[key];
  if (value === null || value === undefined || value === "") return "–";
  if (typeof value === "boolean") return value ? t("on") : t("off");
  if (m?.kind === "enum") return code(value);
  if (m?.kind === "flags") return String(value).split(",").filter(Boolean).map(code).join(", ") || "–";
  if (typeof value !== "number") return String(value);
  const text = num(value, m ? m.precision : 2);
  return withUnit && m?.unit ? `${text} ${m.unit}` : text;
}

function level(key, value) {
  const m = state.meta[key];
  if (!m || typeof value !== "number") return null;
  if ((m.alarm_low !== null && value < m.alarm_low) || (m.alarm_high !== null && value > m.alarm_high)) return "alarm";
  if ((m.warn_low !== null && value < m.warn_low) || (m.warn_high !== null && value > m.warn_high)) return "warning";
  return null;
}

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

function clockTime(serverTime) {
  const d = new Date((serverTime + state.clockOffset) * 1000);
  const p = (n) => String(n).padStart(2, "0");
  return `${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`;
}

const val = (key) => state.snap?.values?.[key];

// ------------------------------------------------------------ alarm texts
function alarmText(a) {
  const dev = deviceTitle(a.device);
  if (a.kind === "limit") {
    const m = state.meta[a.signal];
    const unit = m?.unit ? ` ${m.unit}` : "";
    const p = m?.precision ?? 2;
    return t("alarm.limit", {
      label: label(a.signal),
      value: num(a.value, p) + unit,
      word: t(a.direction === "low" ? "alarm.below" : "alarm.above"),
      limit: num(a.limit, p) + unit,
    });
  }
  if (a.kind === "offline") {
    return (a.age === null || a.age === undefined)
      ? t("alarm.offline.never", { device: dev })
      : t("alarm.offline", { device: dev, s: a.age });
  }
  if (a.kind === "stale") {
    const names = (a.signals || []).slice(0, 3).map(label).join(", ") + (a.count > 3 ? ", …" : "");
    return t("alarm.stale", { device: dev, n: a.count, list: names });
  }
  if (a.kind === "recorder") return t(a.reason === "low_disk" ? "alarm.recorder.low_disk" : "alarm.recorder.error", { detail: a.detail || "" });
  if (a.kind === "source") return t("alarm.source", { detail: a.detail || "" });
  return a.message || a.id;
}

function alarmShort(a) {
  if (a.kind === "limit") return label(a.signal);
  if (a.kind === "offline") return `${deviceTitle(a.device)} ${code("offline").toLowerCase()}`;
  return alarmText(a);
}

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
  $("version").textContent = state.version ? `v${state.version}` : "";
  if (Object.keys(state.meta).length) buildStatic();
  render();
  renderEvents();
  drawChart();
}

// ---------------------------------------------------------------- building
// (Re)creates all lists that depend on signal names. Safe to call again after a language change.
function buildStatic() {
  // cells
  const cellKeys = Object.keys(state.meta).filter((k) => /^bms\.cell_\d+$/.test(k))
    .sort((a, b) => +a.split("_")[1] - +b.split("_")[1]);
  const bars = $("cell-bars");
  bars.style.setProperty("--cells", cellKeys.length);
  bars.replaceChildren(...cellKeys.map((k) => el("div", { class: "cell", "data-key": k, title: label(k) }, [
    el("span", { class: "cell-v", text: "–" }),
    el("div", { class: "cell-track" }, [el("div", { class: "cell-fill" })]),
    el("span", { class: "cell-n", text: k.split("_")[1] }),
  ])));

  // flags
  $("flags").replaceChildren(...FLAG_KEYS.filter((k) => state.meta[k]).map((k) =>
    el("li", { "data-key": k }, [el("span", { text: label(k) }), el("span", { class: "flag", text: "–" })])));

  // info
  $("info-list").replaceChildren(...INFO_KEYS.filter((k) => state.meta[k]).flatMap((k) =>
    [el("dt", { text: label(k) }), el("dd", { "data-key": k, text: "–" })]));

  // chart tabs
  $("chart-tabs").replaceChildren(...CHARTS.map((c) => el("button", {
    type: "button", role: "tab", "data-chart": c.id, class: c.id === state.chart ? "active" : "", text: t(c.label),
  })));

  // all signals table (every device, including future ones)
  const rows = [];
  for (const d of state.devices) for (const s of d.signals) {
    const title = deviceTitle(d.id);
    rows.push(el("tr", { "data-key": s.key, "data-search": `${title} ${label(s.key)} ${s.key}`.toLowerCase() }, [
      el("td", { text: title }), el("td", { text: label(s.key) }), el("td", { class: "v", text: "–" }),
      el("td", { class: "mono", text: s.key }),
    ]));
  }
  $("all-table").querySelector("tbody").replaceChildren(...rows);
  $("all-count").textContent = t("all.count", { n: rows.length });
  filterSignals();
}

function filterSignals() {
  const q = $("all-search").value.trim().toLowerCase();
  $("all-table").querySelectorAll("tbody tr").forEach((tr) => { tr.hidden = !!q && !tr.dataset.search.includes(q); });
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
  const snap = state.snap;
  if (!snap) return;
  const online = state.wsOpen && !!snap.devices?.bms?.online;
  document.body.classList.toggle("offline", !online);

  // overview
  const soc = val("bms.soc");
  $("soc-value").textContent = typeof soc === "number" ? `${num(soc, 0)} %` : "–";
  const arc = $("soc-arc");
  arc.style.strokeDashoffset = String(326.7 * (1 - Math.max(0, Math.min(100, soc ?? 0)) / 100));
  const socLevel = level("bms.soc", soc);
  arc.style.stroke = socLevel === "alarm" ? "var(--alarm)" : socLevel === "warning" ? "var(--warn)" : "var(--ok)";

  const st = val("bms.state");
  const chip = $("state-chip");
  chip.textContent = online ? code(st) : code("offline");
  chip.dataset.state = !online ? "unknown" : st === "charging" ? "charging" : st === "discharging" ? "discharging"
    : st === "charger_connected" ? "charger" : "idle";
  $("capacity-text").textContent = t("cap.remaining", {
    a: fmt("bms.remaining_ah", val("bms.remaining_ah")), b: fmt("bms.nominal_ah", val("bms.nominal_ah")),
  });

  $("kpi-voltage").textContent = fmt("bms.pack_voltage", val("bms.pack_voltage"));
  $("kpi-current").textContent = fmt("bms.current", val("bms.current"));
  const hint = $("kpi-current-hint");
  hint.className = "kpi-hint" + (st === "charging" ? " charge" : st === "discharging" ? " discharge" : "");
  hint.textContent = st === "charging" ? t("kpi.into") : st === "discharging" ? t("kpi.outof") : "";
  $("kpi-power").textContent = fmt("bms.power", val("bms.power"));
  if (st === "discharging") { $("kpi-time-label").textContent = t("kpi.time.empty"); $("kpi-time").textContent = fmtHours(val("bms.time_to_empty_h")); }
  else if (st === "charging") { $("kpi-time-label").textContent = t("kpi.time.full"); $("kpi-time").textContent = fmtHours(val("bms.time_to_full_h")); }
  else { $("kpi-time-label").textContent = t("kpi.time"); $("kpi-time").textContent = "–"; }

  // temperatures
  document.querySelectorAll(".temp").forEach((node) => {
    const v = val(node.dataset.key);
    node.querySelector(".temp-val").textContent = fmt(node.dataset.key, v);
    node.querySelector(".meter-fill").style.width = `${typeof v === "number" ? Math.max(0, Math.min(100, (v / 60) * 100)) : 0}%`;
    setLevelClass(node, level(node.dataset.key, v));
  });
  $("temp-hint").textContent = t("temp.hint", { w: num(state.meta["bms.temp_pack"]?.warn_high ?? 45, 0) });

  // status flags
  document.querySelectorAll("#flags li").forEach((li) => {
    const v = val(li.dataset.key);
    const f = li.querySelector(".flag");
    f.textContent = v === undefined || v === null ? "–" : v ? t("on") : t("off");
    f.classList.toggle("on", v === true);
  });
  $("status-text").textContent = t("status.bms", { s: fmt("bms.status_flags", val("bms.status_flags")) });

  // cells
  const min = val("bms.cell_min"), max = val("bms.cell_max");
  const haveStats = typeof min === "number" && typeof max === "number";
  const spread = haveStats ? max - min : 0;
  document.querySelectorAll(".cell").forEach((node) => {
    const k = node.dataset.key, v = val(k);
    node.querySelector(".cell-v").textContent = fmt(k, v);
    const pct = typeof v !== "number" ? 0 : (haveStats && spread > 0) ? 18 + 82 * (v - min) / spread : 60;
    node.querySelector(".cell-fill").style.height = `${Math.max(0, Math.min(100, pct))}%`;
    const n = +k.split("_")[1];
    node.classList.toggle("min", haveStats && spread > 0 && n === val("bms.cell_min_index"));
    node.classList.toggle("max", haveStats && spread > 0 && n === val("bms.cell_max_index"));
    setLevelClass(node, level(k, v));
  });
  $("cell-min").textContent = fmt("bms.cell_min", min, true);
  $("cell-max").textContent = fmt("bms.cell_max", max, true);
  $("cell-avg").textContent = fmt("bms.cell_avg", val("bms.cell_avg"), true);
  const mm = val("bms.cell_mismatch_mv");
  $("cell-mismatch").textContent = `Δ ${fmt("bms.cell_mismatch_mv", mm)} mV`;
  setLevelClass($("cell-mismatch"), level("bms.cell_mismatch_mv", mm));
  $("cell-scale").textContent = haveStats
    ? t("cells.hint", { lo: fmt("bms.cell_min", min), hi: fmt("bms.cell_max", max) })
    : t("cells.wait");

  // info
  document.querySelectorAll("#info-list dd").forEach((dd) => { dd.textContent = fmt(dd.dataset.key, val(dd.dataset.key), true); });
  const pack = val("bms.pack_type"), nominal = val("bms.nominal_ah");
  $("subtitle").textContent = pack && nominal
    ? t("app.subtitle", { pack, ah: num(nominal, 0) })
    : t("app.subtitle.empty");

  // alarms
  const alarms = snap.alarms || [];
  const bar = $("alarm-bar");
  bar.hidden = alarms.length === 0;
  if (alarms.length) {
    bar.dataset.level = alarms.some((a) => a.level === "alarm") ? "alarm" : "warning";
    // Show the most important ones (alarms come first); the rest is in the event log.
    const items = alarms.slice(0, MAX_ALARMS_SHOWN).map((a) =>
      el("span", { class: "alarm-item", "data-level": a.level, text: alarmText(a) }));
    if (alarms.length > MAX_ALARMS_SHOWN) {
      items.push(el("span", { class: "alarm-more", text: t("alarm.more", { n: alarms.length - MAX_ALARMS_SHOWN }) }));
    }
    bar.replaceChildren(...items);
  }

  // diagnostics
  const src = snap.source || {};
  $("diag-source").textContent = [t(`mode.${src.mode}`), t(`state.${src.state}`), src.detail].filter(Boolean).join(" · ");
  $("diag-total").textContent = (snap.stats?.frames_total ?? 0).toLocaleString(getLang());
  const rec = snap.recorder || { state: "off" };
  $("diag-rec").textContent = t(`rec.${rec.state}`, { file: rec.file || "" });
  $("diag-ids").replaceChildren(...Object.entries(snap.stats?.ids || {}).map(([id, s]) => el("tr", {}, [
    el("td", { class: "mono", text: `0x${id}` }), el("td", { text: num(s.rate, 1) }),
    el("td", { text: s.count.toLocaleString(getLang()) }),
  ])));

  // all signals (only when the section is open)
  if ($("all-details").open) {
    $("all-table").querySelectorAll("tbody tr").forEach((tr) => {
      tr.querySelector(".v").textContent = fmt(tr.dataset.key, val(tr.dataset.key), true);
    });
  }

  if (snap.event_seq !== state.eventSeq) loadEvents();
}

function updateConnection() {
  const snap = state.snap;
  let s = "connecting", text = t("conn.connecting");
  if (!state.wsOpen) { if (state.snap || state.retry > 1000) { s = "error"; text = t("conn.noserver"); } }
  else if (snap) {
    const src = snap.source || {}, online = snap.devices?.bms?.online;
    if (src.state === "error") { s = "error"; text = t("conn.error"); }
    else if (!online) { s = "offline"; text = t("conn.offline"); }
    else if (src.mode === "replay") { s = "replay"; text = t("conn.replay"); }
    else if (src.mode === "simulate") { s = "simulate"; text = t("conn.simulate"); }
    else { s = "live"; text = t("conn.live"); }
  }
  $("conn").dataset.state = s;
  $("conn-text").textContent = text;
  if (!state.wsOpen) document.body.classList.add("offline");
}

function tickAge() {
  const snap = state.snap;
  const age = snap?.devices?.bms?.last_seen_age;
  if (!state.wsOpen || !snap || age === null || age === undefined) { $("age").textContent = "–"; return; }
  const total = age + (Date.now() - state.snapAt) / 1000;
  $("age").textContent = total < 1.5 ? t("age.now") : t("age.ago", { s: total.toFixed(0) });
}

// ---------------------------------------------------------------- event log
function renderEvents() {
  const list = $("event-list");
  if (!state.events.length) { list.replaceChildren(el("li", {}, [el("span", { class: "empty", text: t("events.empty") })])); return; }
  list.replaceChildren(...state.events.map((e) => {
    const a = e.alarm;
    const kind = e.type === "cleared" ? "cleared" : e.type === "raised" ? a.level : "info";
    const text = e.type === "started" ? t("events.started")
      : e.type === "cleared" ? t("events.cleared", { x: alarmShort(a) }) : alarmText(a);
    return el("li", { "data-kind": kind }, [el("time", { text: clockTime(e.t) }), el("span", { class: "ev-dot" }), el("span", { text })]);
  }));
}

let eventsLoading = false;
async function loadEvents() {
  if (eventsLoading) return;
  eventsLoading = true;
  try {
    const data = await (await fetch("api/events?limit=50")).json();
    state.events = data.events || [];
    state.eventSeq = data.event_seq;
    renderEvents();
  } catch { /* try again with the next snapshot */ }
  eventsLoading = false;
}

// ------------------------------------------------------------------ charts
let chart;
function drawChart() {
  const def = CHARTS.find((c) => c.id === state.chart) || CHARTS[0];
  const series = def.keys.filter((k) => state.meta[k]).map((k, i) => ({
    label: label(k),
    unit: state.meta[k].unit,
    precision: state.meta[k].precision,
    color: getComputedStyle(document.documentElement).getPropertyValue(SERIES_COLORS[i % SERIES_COLORS.length]).trim(),
    points: state.history[k] || [],
  }));
  chart.setData(series, state.rangeMin * 60, Date.now() / 1000, def.minSpan || 0, state.clockOffset);
}

function addSample(sample) {
  for (const [k, v] of Object.entries(sample.values)) {
    const arr = state.history[k] || (state.history[k] = []);
    if (arr.length && sample.t <= arr[arr.length - 1][0]) continue;   // already known (after a reconnect)
    arr.push([sample.t, v]);
    const cut = sample.t - HISTORY_KEEP_S;
    while (arr.length && arr[0][0] < cut) arr.shift();
  }
}

// --------------------------------------------------------------- networking
async function loadHistory() {
  try {
    const res = await fetch(`api/history?minutes=${HISTORY_KEEP_S / 60}`);
    const data = await res.json();
    state.history = data.series || {};
  } catch { /* server not ready yet - live samples will fill the charts */ }
}

function connect() {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const base = location.pathname.replace(/[^/]*$/, "");
  const ws = new WebSocket(`${proto}://${location.host}${base}ws`);
  ws.onopen = async () => {
    state.wsOpen = true;
    state.retry = 1000;
    await loadHistory();
    drawChart();
  };
  ws.onmessage = (ev) => {
    let msg;
    try { msg = JSON.parse(ev.data); } catch { return; }
    if (msg.type !== "snapshot") return;
    state.snap = msg;
    state.snapAt = Date.now();
    const offset = Date.now() / 1000 - msg.server_time;
    if (Math.abs(offset - state.clockOffset) > 2) state.clockOffset = offset;   // ignore small network jitter
    if (msg.sample) { addSample(msg.sample); drawChart(); }
    render();
  };
  ws.onclose = () => {
    state.wsOpen = false;
    state.retry = Math.min(state.retry * 2, 10000);
    updateConnection();
    tickAge();
    setTimeout(connect, state.retry);
  };
  ws.onerror = () => ws.close();
}

async function init() {
  initLang();
  chart = new LineChart($("chart"));
  initTheme();
  bindEvents();
  refreshLanguage();
  for (;;) {
    try {
      const meta = await (await fetch("api/meta")).json();
      state.devices = meta.devices;
      state.version = meta.version || "";
      for (const d of meta.devices) for (const s of d.signals) state.meta[s.key] = s;
      break;
    } catch {
      $("conn").dataset.state = "error";
      $("conn-text").textContent = t("conn.noserver");
      await new Promise((r) => setTimeout(r, 3000));
    }
  }
  refreshLanguage();
  connect();
  setInterval(tickAge, 500);
  setInterval(drawChart, 2000);   // keep the time axis moving even without new samples
}

init();
