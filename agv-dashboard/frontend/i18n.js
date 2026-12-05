// Translations (English + German) and locale-aware number formatting.
// To add a language: copy the "en" block, translate it, and add it to LANGS.

export const LANGS = ["en", "de"];

const TEXT = {
  en: {
    "app.title": "AGV Battery Monitor",
    "app.subtitle": "Battery {pack} · {ah} Ah · battery management system",
    "app.subtitle.empty": "Battery management system · live CAN data",
    "app.footer": "AGV Monitor · read-only · nothing is sent to the CAN bus",
    "btn.theme": "Switch light / dark theme",
    "btn.lang": "Sprache: Deutsch",
    "conn.connecting": "Connecting…",
    "conn.live": "Live",
    "conn.replay": "Replay (recorded data)",
    "conn.simulate": "Simulation",
    "conn.offline": "BMS offline",
    "conn.error": "CAN interface error",
    "conn.noserver": "Server not reachable",
    "age.now": "updated just now",
    "age.ago": "updated {s} s ago",
    "soc.label": "state of charge",
    "cap.remaining": "{a} / {b} Ah remaining",
    "kpi.voltage": "Pack voltage",
    "kpi.current": "Current",
    "kpi.power": "Power",
    "kpi.time": "Time remaining",
    "kpi.time.empty": "Time to empty",
    "kpi.time.full": "Time to full",
    "kpi.into": "▲ into the battery",
    "kpi.outof": "▼ out of the battery",
    "temp.title": "Temperature",
    "temp.battery": "Battery",
    "temp.ambient": "Ambient",
    "temp.hint": "Scale 0–60 °C · warning above {w} °C",
    "status.title": "Status",
    "status.bms": "BMS status: {s}",
    "on": "ON",
    "off": "OFF",
    "cells.title": "Cell voltages",
    "cells.min": "min",
    "cells.max": "max",
    "cells.avg": "avg",
    "cells.hint": "Zoomed view: bars show each cell between the lowest ({lo} V) and highest ({hi} V) cell. Blue = lowest, orange = highest.",
    "cells.wait": "Waiting for cell data…",
    "trends.title": "Trends",
    "trends.csv": "Download CSV",
    "trends.wait": "Waiting for data…",
    "chart.voltage": "Voltage",
    "chart.current": "Current",
    "chart.power": "Power",
    "chart.soc": "State of charge",
    "chart.temp": "Temperature",
    "chart.cells": "Cell min / max",
    "chart.mismatch": "Cell mismatch",
    "info.title": "Battery information",
    "events.title": "Event log",
    "events.empty": "No events yet.",
    "events.started": "Dashboard server started",
    "events.cleared": "Cleared: {x}",
    "diag.title": "CAN diagnostics",
    "diag.source": "Data source",
    "diag.frames": "Frames received",
    "diag.recording": "Recording",
    "diag.id": "CAN ID",
    "diag.rate": "Frames/s",
    "diag.total": "Total",
    "all.title": "All signals",
    "all.count": "{n} signals",
    "all.filter": "Filter signals…",
    "all.device": "Device",
    "all.signal": "Signal",
    "all.value": "Value",
    "all.key": "Key",
    "alarm.below": "below",
    "alarm.above": "above",
    "alarm.limit": "{label}: {value} ({word} {limit})",
    "alarm.offline": "{device} offline – no data for {s} s",
    "alarm.offline.never": "{device} offline – no data received yet",
    "alarm.stale": "{device}: {n} values are not updating ({list})",
    "alarm.source": "CAN interface problem: {detail}",
    "alarm.more": "+{n} more (see event log)",
    "alarm.recorder.low_disk": "Recording paused – disk almost full ({detail})",
    "alarm.recorder.error": "Recording problem: {detail}",
    "mode.live": "Live",
    "mode.replay": "Replay",
    "mode.simulate": "Simulation",
    "state.ok": "OK",
    "state.error": "error",
    "state.starting": "starting",
    "state.finished": "finished",
    "rec.off": "off",
    "rec.starting": "starting",
    "rec.recording": "recording → {file}",
    "rec.low_disk": "paused (disk almost full)",
    "rec.error": "error",
    "time.hm": "{h} h {m} min",
    // language-neutral codes sent by the backend
    "code.charging": "Charging",
    "code.discharging": "Discharging",
    "code.idle": "Idle",
    "code.charger_connected": "Charger connected",
    "code.idle_charge": "Idle (charge)",
    "code.idle_discharge": "Idle (discharge)",
    "code.power_on": "Power on",
    "code.power_off": "Power off",
    "code.going_to_sleep": "Going to sleep",
    "code.workshop_mode": "Workshop mode",
    "code.collision": "Collision",
    "code.recuperating": "Recuperating",
    "code.offline": "Offline",
  },
  de: {
    "app.title": "AGV Batteriemonitor",
    "app.subtitle": "Batterie {pack} · {ah} Ah · Batteriemanagementsystem",
    "app.subtitle.empty": "Batteriemanagementsystem · Live-CAN-Daten",
    "app.footer": "AGV Monitor · nur lesend · es wird nichts auf den CAN-Bus gesendet",
    "btn.theme": "Helles / dunkles Design wechseln",
    "btn.lang": "Language: English",
    "conn.connecting": "Verbinde…",
    "conn.live": "Live",
    "conn.replay": "Wiedergabe (Aufzeichnung)",
    "conn.simulate": "Simulation",
    "conn.offline": "BMS offline",
    "conn.error": "CAN-Schnittstellenfehler",
    "conn.noserver": "Server nicht erreichbar",
    "age.now": "gerade aktualisiert",
    "age.ago": "vor {s} s aktualisiert",
    "soc.label": "Ladezustand",
    "cap.remaining": "{a} / {b} Ah verfügbar",
    "kpi.voltage": "Packspannung",
    "kpi.current": "Strom",
    "kpi.power": "Leistung",
    "kpi.time": "Restzeit",
    "kpi.time.empty": "Restlaufzeit",
    "kpi.time.full": "Zeit bis voll",
    "kpi.into": "▲ in die Batterie",
    "kpi.outof": "▼ aus der Batterie",
    "temp.title": "Temperatur",
    "temp.battery": "Batterie",
    "temp.ambient": "Umgebung",
    "temp.hint": "Skala 0–60 °C · Warnung über {w} °C",
    "status.title": "Status",
    "status.bms": "BMS-Status: {s}",
    "on": "EIN",
    "off": "AUS",
    "cells.title": "Zellspannungen",
    "cells.min": "min",
    "cells.max": "max",
    "cells.avg": "Ø",
    "cells.hint": "Vergrößerte Ansicht: Die Balken zeigen jede Zelle zwischen der niedrigsten ({lo} V) und der höchsten ({hi} V) Zelle. Blau = niedrigste, Orange = höchste.",
    "cells.wait": "Warte auf Zelldaten…",
    "trends.title": "Verläufe",
    "trends.csv": "CSV herunterladen",
    "trends.wait": "Warte auf Daten…",
    "chart.voltage": "Spannung",
    "chart.current": "Strom",
    "chart.power": "Leistung",
    "chart.soc": "Ladezustand",
    "chart.temp": "Temperatur",
    "chart.cells": "Zelle min / max",
    "chart.mismatch": "Zelldifferenz",
    "info.title": "Batterieinformationen",
    "events.title": "Ereignisprotokoll",
    "events.empty": "Noch keine Ereignisse.",
    "events.started": "Dashboard-Server gestartet",
    "events.cleared": "Behoben: {x}",
    "diag.title": "CAN-Diagnose",
    "diag.source": "Datenquelle",
    "diag.frames": "Empfangene Frames",
    "diag.recording": "Aufzeichnung",
    "diag.id": "CAN-ID",
    "diag.rate": "Frames/s",
    "diag.total": "Gesamt",
    "all.title": "Alle Signale",
    "all.count": "{n} Signale",
    "all.filter": "Signale filtern…",
    "all.device": "Gerät",
    "all.signal": "Signal",
    "all.value": "Wert",
    "all.key": "Schlüssel",
    "alarm.below": "unter",
    "alarm.above": "über",
    "alarm.limit": "{label}: {value} ({word} {limit})",
    "alarm.offline": "{device} offline – seit {s} s keine Daten",
    "alarm.offline.never": "{device} offline – noch keine Daten empfangen",
    "alarm.stale": "{device}: {n} Werte werden nicht mehr aktualisiert ({list})",
    "alarm.source": "Problem mit der CAN-Schnittstelle: {detail}",
    "alarm.more": "+{n} weitere (siehe Ereignisprotokoll)",
    "alarm.recorder.low_disk": "Aufzeichnung pausiert – Speicher fast voll ({detail})",
    "alarm.recorder.error": "Problem bei der Aufzeichnung: {detail}",
    "mode.live": "Live",
    "mode.replay": "Wiedergabe",
    "mode.simulate": "Simulation",
    "state.ok": "OK",
    "state.error": "Fehler",
    "state.starting": "startet",
    "state.finished": "beendet",
    "rec.off": "aus",
    "rec.starting": "startet",
    "rec.recording": "läuft → {file}",
    "rec.low_disk": "pausiert (Speicher fast voll)",
    "rec.error": "Fehler",
    "time.hm": "{h} h {m} min",
    "code.charging": "Lädt",
    "code.discharging": "Entlädt",
    "code.idle": "Leerlauf",
    "code.charger_connected": "Ladegerät verbunden",
    "code.idle_charge": "Leerlauf (Laden)",
    "code.idle_discharge": "Leerlauf (Entladen)",
    "code.power_on": "Eingeschaltet",
    "code.power_off": "Ausgeschaltet",
    "code.going_to_sleep": "Geht in den Ruhezustand",
    "code.workshop_mode": "Werkstattmodus",
    "code.collision": "Kollision",
    "code.recuperating": "Rekuperation",
    "code.offline": "Offline",
  },
};

let lang = "en";

export function getLang() { return lang; }

export function initLang() {
  let saved = null;
  try { saved = localStorage.getItem("agv-lang"); } catch { /* storage blocked */ }
  const browser = (navigator.language || "en").slice(0, 2).toLowerCase();
  lang = LANGS.includes(saved) ? saved : LANGS.includes(browser) ? browser : "en";
  document.documentElement.lang = lang;
  return lang;
}

export function setLang(next) {
  lang = LANGS.includes(next) ? next : "en";
  document.documentElement.lang = lang;
  try { localStorage.setItem("agv-lang", lang); } catch { /* ignore */ }
}

// t("age.ago", { s: 4 })  ->  "updated 4 s ago" / "vor 4 s aktualisiert"
export function t(key, params) {
  let text = TEXT[lang][key] ?? TEXT.en[key] ?? key;
  if (params) for (const [k, v] of Object.entries(params)) text = text.replaceAll(`{${k}}`, v);
  return text;
}

// Translate a backend code ("idle_charge"); unknown codes are shown readable.
export function code(value) {
  if (!value) return "–";
  const key = `code.${value}`;
  return TEXT[lang][key] ?? TEXT.en[key] ?? String(value).replaceAll("_", " ");
}

// 43.81 -> "43.81" (en) / "43,81" (de)
export function num(value, decimals = 2) {
  if (typeof value !== "number" || !isFinite(value)) return "–";
  return value.toLocaleString(lang, { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
}

// Fill every element that has data-i18n / data-i18n-title / data-i18n-placeholder.
export function applyStatic(root = document) {
  root.querySelectorAll("[data-i18n]").forEach((el) => { el.textContent = t(el.dataset.i18n); });
  root.querySelectorAll("[data-i18n-title]").forEach((el) => {
    el.title = t(el.dataset.i18nTitle);
    el.setAttribute("aria-label", t(el.dataset.i18nTitle));
  });
  root.querySelectorAll("[data-i18n-placeholder]").forEach((el) => { el.placeholder = t(el.dataset.i18nPlaceholder); });
  document.title = t("app.title");
}
