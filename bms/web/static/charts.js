// Small dependency-free time-series chart (canvas). Works offline on the AGV.
// series: [{ label, color, unit, precision, points: [[t, v], ...] }]

const NICE = [1, 2, 2.5, 5, 10];
const TIME_STEPS = [5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600];

function niceStep(range, ticks) {
  const raw = range / Math.max(ticks, 1);
  const mag = Math.pow(10, Math.floor(Math.log10(raw)));
  for (const n of NICE) if (n * mag >= raw) return n * mag;
  return 10 * mag;
}

function cssVar(name, fallback) {
  const v = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return v || fallback;
}

function fmtTime(t, withSeconds) {
  const d = new Date(t * 1000);
  const p = (n) => String(n).padStart(2, "0");
  return withSeconds ? `${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}` : `${p(d.getHours())}:${p(d.getMinutes())}`;
}

export class LineChart {
  constructor(canvas) {
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d");
    this.series = [];
    this.windowS = 900;
    this.now = Date.now() / 1000;
    this.timeOffset = 0;                       // added to every time stamp (server clock -> viewer clock)
    this.minSpan = 0;
    this.hoverX = null;
    this.emptyText = "";
    this.formatNumber = (v, decimals) => v.toFixed(decimals);
    new ResizeObserver(() => this.draw()).observe(canvas);
    const move = (clientX) => {
      this.hoverX = clientX - canvas.getBoundingClientRect().left;
      this.draw();
    };
    const leave = () => { this.hoverX = null; this.draw(); };
    canvas.addEventListener("mousemove", (e) => move(e.clientX));
    canvas.addEventListener("mouseleave", leave);
    canvas.addEventListener("touchstart", (e) => move(e.touches[0].clientX), { passive: true });
    canvas.addEventListener("touchmove", (e) => move(e.touches[0].clientX), { passive: true });
    canvas.addEventListener("touchend", leave);
  }

  // minSpan: smallest visible y-range, so sensor noise is not blown up to full height
  setData(series, windowS, now, minSpan = 0, timeOffset = 0) {
    this.series = series;
    this.windowS = windowS;
    this.now = now;
    this.minSpan = minSpan;
    this.timeOffset = timeOffset;
    this.draw();
  }

  draw() {
    const { canvas, ctx } = this;
    const dpr = window.devicePixelRatio || 1;
    const w = canvas.clientWidth, h = canvas.clientHeight;
    if (!w || !h) return;
    if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
      canvas.width = Math.round(w * dpr);
      canvas.height = Math.round(h * dpr);
    }
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);

    const text = cssVar("--muted", "#888"), grid = cssVar("--grid", "#ddd"), fg = cssVar("--text", "#111");
    const font = getComputedStyle(document.body).fontFamily;
    ctx.font = `12px ${font}`;

    const off = this.timeOffset;
    const pad = { l: 58, r: 14, t: 28, b: 26 };
    const pw = w - pad.l - pad.r, ph = h - pad.t - pad.b;
    const t1 = this.now, t0 = t1 - this.windowS;

    // visible values -> y range
    let lo = Infinity, hi = -Infinity;
    for (const s of this.series) for (const [ts, v] of s.points) {
      if (ts + off < t0 || v === null || v === undefined) continue;
      if (v < lo) lo = v;
      if (v > hi) hi = v;
    }
    const hasData = lo !== Infinity;
    if (!hasData) { lo = 0; hi = 1; }
    if (hi - lo < (this.minSpan || 0)) { const mid = (hi + lo) / 2; lo = mid - this.minSpan / 2; hi = mid + this.minSpan / 2; }
    if (hi - lo < 1e-9) { const d = Math.abs(hi) * 0.01 || 1; lo -= d; hi += d; }
    const span = hi - lo;
    lo -= span * 0.08; hi += span * 0.08;
    const step = niceStep(hi - lo, 5);
    const yStart = Math.ceil(lo / step) * step;
    const mag = Math.floor(Math.log10(step));
    const decimals = Math.max(0, -mag + (Math.abs(step / Math.pow(10, mag) - 2.5) < 1e-9 ? 1 : 0));

    const x = (t) => pad.l + ((t - t0) / (t1 - t0)) * pw;
    const y = (v) => pad.t + (1 - (v - lo) / (hi - lo)) * ph;

    // grid + y labels
    ctx.strokeStyle = grid; ctx.lineWidth = 1; ctx.fillStyle = text;
    ctx.textAlign = "right"; ctx.textBaseline = "middle";
    for (let v = yStart; v <= hi + 1e-9; v += step) {
      const yy = Math.round(y(v)) + 0.5;
      ctx.beginPath(); ctx.moveTo(pad.l, yy); ctx.lineTo(w - pad.r, yy); ctx.stroke();
      ctx.fillText(this.formatNumber(Math.abs(v) < step / 1000 ? 0 : v, decimals), pad.l - 8, yy);
    }
    // time labels
    const tStep = TIME_STEPS.find((s) => this.windowS / s <= 6) || 3600;
    ctx.textAlign = "center"; ctx.textBaseline = "top";
    for (let t = Math.ceil(t0 / tStep) * tStep; t <= t1; t += tStep) {
      const xx = Math.round(x(t)) + 0.5;
      ctx.beginPath(); ctx.moveTo(xx, pad.t); ctx.lineTo(xx, pad.t + ph); ctx.stroke();
      ctx.fillText(fmtTime(t, tStep < 60), xx, pad.t + ph + 7);
    }

    // legend
    ctx.textAlign = "left"; ctx.textBaseline = "middle";
    let lx = pad.l;
    for (const s of this.series) {
      ctx.fillStyle = s.color; ctx.fillRect(lx, 9, 12, 4);
      ctx.fillStyle = fg;
      const label = s.unit ? `${s.label} (${s.unit})` : s.label;
      ctx.fillText(label, lx + 18, 11);
      lx += ctx.measureText(label).width + 36;
    }

    if (!hasData) {
      ctx.fillStyle = text; ctx.textAlign = "center";
      ctx.fillText(this.emptyText, pad.l + pw / 2, pad.t + ph / 2);
      return;
    }

    // lines (null values break the line)
    ctx.save();
    ctx.beginPath(); ctx.rect(pad.l, pad.t, pw, ph); ctx.clip();
    for (const s of this.series) {
      ctx.strokeStyle = s.color; ctx.lineWidth = 2; ctx.lineJoin = "round";
      ctx.beginPath();
      let pen = false;
      for (const [ts, v] of s.points) {
        const t = ts + off;
        if (t < t0 - 2 || v === null || v === undefined) { pen = false; continue; }
        const xx = x(t), yy = y(v);
        if (pen) ctx.lineTo(xx, yy); else { ctx.moveTo(xx, yy); pen = true; }
      }
      ctx.stroke();
    }
    ctx.restore();

    // hover / touch readout
    if (this.hoverX !== null && this.hoverX >= pad.l && this.hoverX <= w - pad.r) {
      const th = t0 + ((this.hoverX - pad.l) / pw) * (t1 - t0) - off;
      const rows = [];
      for (const s of this.series) {
        let best = null;
        for (const p of s.points) if (p[1] !== null && (!best || Math.abs(p[0] - th) < Math.abs(best[0] - th))) best = p;
        if (best && Math.abs(best[0] - th) < this.windowS / 50 + 2) rows.push([s, best]);
      }
      if (rows.length) {
        const tx = x(rows[0][1][0] + off);
        ctx.strokeStyle = text; ctx.setLineDash([4, 4]);
        ctx.beginPath(); ctx.moveTo(tx, pad.t); ctx.lineTo(tx, pad.t + ph); ctx.stroke();
        ctx.setLineDash([]);
        const lines = [fmtTime(rows[0][1][0] + off, true),
          ...rows.map(([s, p]) => `${s.label}: ${this.formatNumber(p[1], s.precision ?? 2)} ${s.unit || ""}`)];
        const bw = Math.max(...lines.map((l) => ctx.measureText(l).width)) + 20, bh = lines.length * 18 + 10;
        let bx = tx + 12; if (bx + bw > w - pad.r) bx = tx - 12 - bw;
        ctx.fillStyle = cssVar("--card", "#fff"); ctx.strokeStyle = grid;
        ctx.beginPath(); ctx.rect(bx, pad.t + 6, bw, bh); ctx.fill(); ctx.stroke();
        ctx.textAlign = "left";
        lines.forEach((l, i) => {
          ctx.fillStyle = i === 0 ? text : rows[i - 1][0].color;
          ctx.fillText(l, bx + 10, pad.t + 20 + i * 18);
        });
        for (const [s, p] of rows) {
          ctx.fillStyle = s.color; ctx.beginPath(); ctx.arc(x(p[0] + off), y(p[1]), 3.5, 0, Math.PI * 2); ctx.fill();
        }
      }
    }
  }
}
