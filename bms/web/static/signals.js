// Signal descriptions for the team data contract (the JSON line of `bms_live.py --json`).
// Names (English / German), units, decimals and alarm limits live here - the backend
// stays untouched. To change a limit or a name, edit this file only.

// Limits for NMC Li-ion cells (12S). Ask which cell type the battery uses and adjust if needed.
export const CELL_LIMITS = { alarm_low: 3.0, warn_low: 3.3, warn_high: 4.15, alarm_high: 4.2 };

// Below this current (A) the battery counts as idle.
export const IDLE_CURRENT_A = 0.3;

export const SIGNALS = {
  soc: { en: "State of charge", de: "Ladezustand", unit: "%", precision: 0, warn_low: 20, alarm_low: 10 },
  pack_voltage: { en: "Pack voltage", de: "Packspannung", unit: "V", precision: 2,
    alarm_low: 36.0, warn_low: 38.4, warn_high: 49.8, alarm_high: 50.4 },
  current: { en: "Pack current", de: "Packstrom", unit: "A", precision: 2 },
  power: { en: "Power", de: "Leistung", unit: "W", precision: 0 },
  remaining_ah: { en: "Remaining capacity", de: "Restkapazität", unit: "Ah", precision: 2 },
  nominal_ah: { en: "Nominal capacity", de: "Nennkapazität", unit: "Ah", precision: 0 },
  temp_pack: { en: "Battery temperature", de: "Batterietemperatur", unit: "°C", precision: 1,
    alarm_low: 0, warn_low: 5, warn_high: 45, alarm_high: 55 },
  temp_ambient: { en: "Ambient temperature", de: "Umgebungstemperatur", unit: "°C", precision: 1,
    warn_high: 40, alarm_high: 50 },
  cell: { en: "Cell", de: "Zelle", unit: "V", precision: 3, ...CELL_LIMITS },
  cell_min: { en: "Lowest cell", de: "Niedrigste Zelle", unit: "V", precision: 3 },
  cell_max: { en: "Highest cell", de: "Höchste Zelle", unit: "V", precision: 3 },
  cell_avg: { en: "Average cell", de: "Mittlere Zellspannung", unit: "V", precision: 3 },
  cell_mismatch_mv: { en: "Cell mismatch", de: "Zelldifferenz", unit: "mV", precision: 0, warn_high: 30, alarm_high: 60 },
  pack_voltage_bq: { en: "Pack voltage (BQ)", de: "Packspannung (BQ)", unit: "V", precision: 3 },
  ubatt: { en: "Battery voltage (MSP)", de: "Batteriespannung (MSP)", unit: "V", precision: 3 },
  terminal_voltage: { en: "Terminal voltage", de: "Klemmenspannung", unit: "V", precision: 3 },
  bq_current: { en: "Current (BQ)", de: "Strom (BQ)", unit: "A", precision: 3 },
  fet_charge: { en: "Charge FET", de: "Lade-FET", kind: "bool" },
  fet_discharge: { en: "Discharge FET", de: "Entlade-FET", kind: "bool" },
  precharge_ok: { en: "Precharge OK", de: "Vorladung OK", kind: "bool" },
  charger_connected: { en: "Charger connected", de: "Ladegerät verbunden", kind: "bool" },
  bms_online: { en: "BMS online", de: "BMS online", kind: "bool" },
  status: { en: "System status", de: "Systemstatus", kind: "flags" },
  status_raw: { en: "System status (raw)", de: "Systemstatus (roh)", precision: 0 },
  pack_type: { en: "Pack type", de: "Packtyp", kind: "text" },
  serial: { en: "Serial number", de: "Seriennummer", kind: "text" },
  sw_version: { en: "Software version", de: "Softwareversion", kind: "text" },
  num_cells: { en: "Cells in series", de: "Zellen in Reihe", precision: 0 },
  charge_cycles: { en: "Charge cycles", de: "Ladezyklen", precision: 1 },
  hours_discharge: { en: "Hours discharging", de: "Entladestunden", unit: "h", precision: 1 },
  hours_charge: { en: "Hours charging", de: "Ladestunden", unit: "h", precision: 1 },
  hours_idle: { en: "Hours idle", de: "Ruhestunden", unit: "h", precision: 1 },
  event_count: { en: "Event counter", de: "Ereigniszähler", precision: 0 },
  bms_clock: { en: "BMS clock", de: "BMS-Uhr", kind: "text" },
  info17: { en: "Info 0x17 (raw)", de: "Info 0x17 (roh)", kind: "text" },
  info1b: { en: "Info 0x1B (raw)", de: "Info 0x1B (roh)", kind: "text" },
  ts: { en: "Time stamp (backend)", de: "Zeitstempel (Backend)", kind: "text" },
};

// Data contract key -> key used in the dashboard (for names in the "All signals" table).
export const CONTRACT_KEYS = {
  ts: "ts", soc_pct: "soc", pack_voltage_v: "pack_voltage", pack_voltage_bq_v: "pack_voltage_bq", ubatt_msp_v: "ubatt",
  terminal_voltage_v: "terminal_voltage", current_a: "current", current_bq_a: "bq_current", power_w: "power",
  cell_mismatch_mv: "cell_mismatch_mv", remaining_capacity_ah: "remaining_ah", nominal_capacity_ah: "nominal_ah",
  fet_charge_on: "fet_charge", fet_discharge_on: "fet_discharge", precharge_ok: "precharge_ok",
  status: "status", status_raw: "status_raw", charger_connected: "charger_connected", charge_cycles: "charge_cycles",
  hours_idle: "hours_idle", hours_discharge: "hours_discharge", hours_charge: "hours_charge", event_count: "event_count",
  sw_version: "sw_version", num_cells: "num_cells", serial_number: "serial", pack_type: "pack_type",
  bms_clock: "bms_clock", info17_hex: "info17", info1b_hex: "info1b", bms_online: "bms_online",
};

// Backend status names -> language-neutral codes used by i18n.js
const STATUS_CODES = {
  CHARGING: "charging", DISCHARGING: "discharging", IDLE_CHARGE: "idle_charge", POWER_OFF: "power_off",
  GO_TO_SLEEP: "going_to_sleep", WORKSHOP_MODE: "workshop_mode", COLLISION: "collision",
  IDLE_DISCHARGE: "idle_discharge", POWER_ON: "power_on", RECUPERATE: "recuperating", UNKNOWN: "unknown",
};

const number = (v) => (typeof v === "number" && isFinite(v) ? v : null);

// Turn one contract line into the values the dashboard shows (plus computed ones).
export function adapt(c) {
  const cells = Array.isArray(c.cell_v) ? c.cell_v.filter((x) => typeof x === "number") : [];
  const temps = Array.isArray(c.temp_c) ? c.temp_c : [];
  const v = {
    soc: number(c.soc_pct),
    pack_voltage: number(c.pack_voltage_v),
    current: number(c.current_a),
    power: number(c.power_w),
    remaining_ah: number(c.remaining_capacity_ah),
    nominal_ah: number(c.nominal_capacity_ah),
    temp_pack: number(temps[0]),
    temp_ambient: number(temps[1]),
    cell_mismatch_mv: number(c.cell_mismatch_mv),
    pack_voltage_bq: number(c.pack_voltage_bq_v),
    ubatt: number(c.ubatt_msp_v),
    terminal_voltage: number(c.terminal_voltage_v),
    bq_current: number(c.current_bq_a),
    fet_charge: typeof c.fet_charge_on === "boolean" ? c.fet_charge_on : null,
    fet_discharge: typeof c.fet_discharge_on === "boolean" ? c.fet_discharge_on : null,
    precharge_ok: typeof c.precharge_ok === "boolean" ? c.precharge_ok : null,
    charger_connected: typeof c.charger_connected === "boolean" ? c.charger_connected : null,
    status: Array.isArray(c.status) ? c.status.map((s) => STATUS_CODES[s] || String(s).toLowerCase()).join(",") : "",
    pack_type: c.pack_type || null,
    serial: c.serial_number || null,
    sw_version: c.sw_version || null,
    num_cells: number(c.num_cells),
    charge_cycles: number(c.charge_cycles),
    hours_discharge: number(c.hours_discharge),
    hours_charge: number(c.hours_charge),
    hours_idle: number(c.hours_idle),
    event_count: number(c.event_count),
    bms_clock: c.bms_clock || null,
    cells,
    state: null, time_to_empty_h: null, time_to_full_h: null,
    cell_min: null, cell_max: null, cell_avg: null, cell_min_index: null, cell_max_index: null,
  };
  if (v.current !== null) {
    v.state = v.current > IDLE_CURRENT_A ? "charging" : v.current < -IDLE_CURRENT_A ? "discharging"
      : v.charger_connected ? "charger_connected" : "idle";
    if (v.remaining_ah !== null && v.current < -IDLE_CURRENT_A) v.time_to_empty_h = v.remaining_ah / -v.current;
    if (v.remaining_ah !== null && v.nominal_ah && v.current > IDLE_CURRENT_A) {
      v.time_to_full_h = Math.max(v.nominal_ah - v.remaining_ah, 0) / v.current;
    }
  }
  if (cells.length) {
    v.cell_min = Math.min(...cells);
    v.cell_max = Math.max(...cells);
    v.cell_avg = cells.reduce((a, b) => a + b, 0) / cells.length;
    v.cell_min_index = cells.indexOf(v.cell_min) + 1;
    v.cell_max_index = cells.indexOf(v.cell_max) + 1;
    if (v.cell_mismatch_mv === null) v.cell_mismatch_mv = Math.round((v.cell_max - v.cell_min) * 1000);
  }
  return v;
}

// "alarm", "warning" or null for a value, using the limits above.
export function levelOf(meta, value) {
  if (!meta || typeof value !== "number") return null;
  if ((meta.alarm_low !== undefined && value < meta.alarm_low) || (meta.alarm_high !== undefined && value > meta.alarm_high)) {
    return { level: "alarm", direction: (meta.alarm_low !== undefined && value < meta.alarm_low) ? "low" : "high",
      limit: (meta.alarm_low !== undefined && value < meta.alarm_low) ? meta.alarm_low : meta.alarm_high };
  }
  if ((meta.warn_low !== undefined && value < meta.warn_low) || (meta.warn_high !== undefined && value > meta.warn_high)) {
    return { level: "warning", direction: (meta.warn_low !== undefined && value < meta.warn_low) ? "low" : "high",
      limit: (meta.warn_low !== undefined && value < meta.warn_low) ? meta.warn_low : meta.warn_high };
  }
  return null;
}
