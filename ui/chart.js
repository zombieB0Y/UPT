/* Zero-dependency high-DPI HTML5 Canvas charts for UPT */

class LatencyChart {
  constructor(canvas, tooltipEl) {
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d");
    this.tooltipEl = tooltipEl;
    this.data = []; // [{ seq, rtt_ms, timestamp }]
    this.maxPoints = 90;
    this.hoverIndex = -1;
    this._points = [];

    this._bindEvents();
    this.resize();
  }

  _bindEvents() {
    window.addEventListener("resize", () => this.resize());
    this.canvas.addEventListener("mousemove", (e) => this._onMove(e));
    this.canvas.addEventListener("mouseleave", () => {
      this.hoverIndex = -1;
      if (this.tooltipEl) this.tooltipEl.classList.add("hidden");
      this.draw();
    });
  }

  resize() {
    const rect = this.canvas.parentElement.getBoundingClientRect();
    const dpr = window.devicePixelRatio || 1;
    this.width = Math.max(200, Math.floor(rect.width));
    this.height = Math.max(120, Math.floor(rect.height));
    this.canvas.width = this.width * dpr;
    this.canvas.height = this.height * dpr;
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    this.draw();
  }

  clear() {
    this.data = [];
    this.hoverIndex = -1;
    if (this.tooltipEl) this.tooltipEl.classList.add("hidden");
    this.draw();
  }

  push(sample) {
    this.data.push(sample);
    if (this.data.length > this.maxPoints) {
      this.data.shift();
    }
    this.draw();
  }

  _onMove(e) {
    if (!this._points.length) return;
    const rect = this.canvas.getBoundingClientRect();
    const mx = e.clientX - rect.left;
    let nearestIdx = -1;
    let bestDist = Infinity;

    for (let i = 0; i < this._points.length; i++) {
      const d = Math.abs(this._points[i].x - mx);
      if (d < bestDist) {
        bestDist = d;
        nearestIdx = i;
      }
    }

    if (nearestIdx !== -1 && bestDist < 28) {
      this.hoverIndex = nearestIdx;
      const pt = this._points[nearestIdx];
      if (this.tooltipEl) {
        const label = pt.sample.rtt_ms === null ? "Packet Loss" : `${pt.sample.rtt_ms.toFixed(1)} ms`;
        const ts = pt.sample.timestamp ? new Date(pt.sample.timestamp).toLocaleTimeString() : "";
        this.tooltipEl.textContent = `#${pt.sample.seq} • ${label}${ts ? " • " + ts : ""}`;
        const tx = Math.min(this.width - 170, Math.max(8, pt.x + 12));
        const ty = Math.max(8, (pt.y ?? 30) - 34);
        this.tooltipEl.style.left = `${tx}px`;
        this.tooltipEl.style.top = `${ty}px`;
        this.tooltipEl.classList.remove("hidden");
      }
    } else {
      this.hoverIndex = -1;
      if (this.tooltipEl) this.tooltipEl.classList.add("hidden");
    }
    this.draw();
  }

  draw() {
    const ctx = this.ctx;
    const w = this.width;
    const h = this.height;
    const pad = { top: 20, right: 18, bottom: 26, left: 48 };
    const plotW = w - pad.left - pad.right;
    const plotH = h - pad.top - pad.bottom;

    ctx.clearRect(0, 0, w, h);

    // Determine Y scale
    const valid = this.data.map((d) => d.rtt_ms).filter((v) => v !== null && v !== undefined);
    const maxVal = valid.length ? Math.max(...valid, 60) : 100;
    const yMax = Math.ceil((maxVal * 1.18) / 10) * 10;

    const toY = (val) => pad.top + plotH - (Math.min(yMax, Math.max(0, val)) / yMax) * plotH;

    // Horizontal gridlines
    ctx.font = "11px 'Segoe UI', system-ui, sans-serif";
    ctx.textAlign = "right";
    ctx.textBaseline = "middle";
    const steps = 4;
    for (let i = 0; i <= steps; i++) {
      const val = (yMax / steps) * i;
      const y = toY(val);
      ctx.strokeStyle = "rgba(100, 116, 139, 0.16)";
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(pad.left, y);
      ctx.lineTo(w - pad.right, y);
      ctx.stroke();

      ctx.fillStyle = "#64748b";
      ctx.fillText(`${Math.round(val)}`, pad.left - 8, y);
    }

    // Threshold guides at 40ms and 80ms
    const drawGuide = (ms, color, label) => {
      if (ms > yMax) return;
      const y = toY(ms);
      ctx.save();
      ctx.setLineDash([4, 4]);
      ctx.strokeStyle = color;
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(pad.left, y);
      ctx.lineTo(w - pad.right, y);
      ctx.stroke();
      ctx.fillStyle = color;
      ctx.textAlign = "right";
      ctx.fillText(label, w - pad.right - 2, y - 8);
      ctx.restore();
    };
    drawGuide(40, "rgba(34, 197, 94, 0.45)", "40ms");
    drawGuide(80, "rgba(245, 158, 11, 0.45)", "80ms");

    if (!this.data.length) {
      ctx.fillStyle = "#64748b";
      ctx.textAlign = "center";
      ctx.font = "13px 'Segoe UI', system-ui, sans-serif";
      ctx.fillText("Start monitoring to stream live latency", pad.left + plotW / 2, pad.top + plotH / 2);
      this._points = [];
      return;
    }

    const denom = Math.max(1, this.data.length - 1);
    this._points = this.data.map((sample, idx) => {
      const x = this.data.length === 1 ? pad.left + plotW / 2 : pad.left + (idx / denom) * plotW;
      const y = sample.rtt_ms === null ? null : toY(sample.rtt_ms);
      return { x, y, sample };
    });

    // Loss vertical markers
    for (const pt of this._points) {
      if (pt.sample.rtt_ms === null) {
        ctx.strokeStyle = "rgba(239, 68, 68, 0.65)";
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.moveTo(pt.x, pad.top);
        ctx.lineTo(pt.x, pad.top + plotH);
        ctx.stroke();

        ctx.fillStyle = "#ef4444";
        ctx.beginPath();
        ctx.arc(pt.x, pad.top + 8, 3.5, 0, Math.PI * 2);
        ctx.fill();
      }
    }

    // Area fill under contiguous valid segments
    const segments = [];
    let current = [];
    for (const pt of this._points) {
      if (pt.y !== null) {
        current.push(pt);
      } else if (current.length) {
        segments.push(current);
        current = [];
      }
    }
    if (current.length) segments.push(current);

    for (const seg of segments) {
      if (seg.length >= 2) {
        const grad = ctx.createLinearGradient(0, pad.top, 0, pad.top + plotH);
        grad.addColorStop(0, "rgba(56, 189, 248, 0.28)");
        grad.addColorStop(1, "rgba(56, 189, 248, 0.01)");
        ctx.fillStyle = grad;
        ctx.beginPath();
        ctx.moveTo(seg[0].x, pad.top + plotH);
        for (const p of seg) ctx.lineTo(p.x, p.y);
        ctx.lineTo(seg[seg.length - 1].x, pad.top + plotH);
        ctx.closePath();
        ctx.fill();

        ctx.strokeStyle = "#38bdf8";
        ctx.lineWidth = 2;
        ctx.lineJoin = "round";
        ctx.beginPath();
        ctx.moveTo(seg[0].x, seg[0].y);
        for (let i = 1; i < seg.length; i++) ctx.lineTo(seg[i].x, seg[i].y);
        ctx.stroke();
      }
      for (const p of seg) {
        const color = p.sample.rtt_ms < 40 ? "#22c55e" : p.sample.rtt_ms <= 80 ? "#f59e0b" : "#ef4444";
        ctx.fillStyle = color;
        ctx.beginPath();
        ctx.arc(p.x, p.y, seg.length < 40 ? 2.8 : 2.1, 0, Math.PI * 2);
        ctx.fill();
      }
    }

    // Hover marker
    if (this.hoverIndex >= 0 && this._points[this.hoverIndex]) {
      const hp = this._points[this.hoverIndex];
      ctx.strokeStyle = "rgba(226, 232, 240, 0.3)";
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(hp.x, pad.top);
      ctx.lineTo(hp.x, pad.top + plotH);
      ctx.stroke();
      if (hp.y !== null) {
        ctx.fillStyle = "#fff";
        ctx.beginPath();
        ctx.arc(hp.x, hp.y, 4.5, 0, Math.PI * 2);
        ctx.fill();
      }
    }

    // X-axis sequence labels
    ctx.fillStyle = "#64748b";
    ctx.font = "11px 'Segoe UI', system-ui, sans-serif";
    ctx.textAlign = "left";
    ctx.textBaseline = "top";
    ctx.fillText(`#${this.data[0].seq}`, pad.left, pad.top + plotH + 7);
    ctx.textAlign = "right";
    ctx.fillText(`#${this.data[this.data.length - 1].seq}`, w - pad.right, pad.top + plotH + 7);
  }
}

class SpeedSparkline {
  constructor(canvas) {
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d");
    this.down = [];
    this.up = [];
    window.addEventListener("resize", () => this.resize());
    this.resize();
  }

  resize() {
    const rect = this.canvas.parentElement.getBoundingClientRect();
    const dpr = window.devicePixelRatio || 1;
    this.width = Math.max(200, Math.floor(rect.width));
    this.height = Math.max(100, Math.floor(rect.height));
    this.canvas.width = this.width * dpr;
    this.canvas.height = this.height * dpr;
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    this.draw();
  }

  clear() {
    this.down = [];
    this.up = [];
    this.draw();
  }

  pushDown(mbps) {
    this.down.push(mbps);
    this.draw();
  }

  pushUp(mbps) {
    this.up.push(mbps);
    this.draw();
  }

  draw() {
    const ctx = this.ctx;
    const w = this.width;
    const h = this.height;
    const pad = { top: 18, right: 18, bottom: 20, left: 54 };
    const plotW = w - pad.left - pad.right;
    const plotH = h - pad.top - pad.bottom;

    ctx.clearRect(0, 0, w, h);

    const all = [...this.down, ...this.up];
    const maxVal = all.length ? Math.max(...all, 25) : 100;
    const yMax = Math.ceil((maxVal * 1.15) / 10) * 10;
    const toY = (v) => pad.top + plotH - (Math.min(yMax, Math.max(0, v)) / yMax) * plotH;

    ctx.font = "11px 'Segoe UI', system-ui, sans-serif";
    ctx.textAlign = "right";
    ctx.textBaseline = "middle";
    for (let i = 0; i <= 3; i++) {
      const val = (yMax / 3) * i;
      const y = toY(val);
      ctx.strokeStyle = "rgba(100, 116, 139, 0.16)";
      ctx.beginPath();
      ctx.moveTo(pad.left, y);
      ctx.lineTo(w - pad.right, y);
      ctx.stroke();
      ctx.fillStyle = "#64748b";
      ctx.fillText(`${Math.round(val)}`, pad.left - 8, y);
    }

    if (!all.length) {
      ctx.fillStyle = "#64748b";
      ctx.textAlign = "center";
      ctx.font = "13px 'Segoe UI', system-ui, sans-serif";
      ctx.fillText("Throughput samples appear here during a test", pad.left + plotW / 2, pad.top + plotH / 2);
      return;
    }

    const drawSeries = (arr, color, fillRgba, xOffset, spanW) => {
      if (!arr.length) return;
      const denom = Math.max(1, arr.length - 1);
      const pts = arr.map((v, i) => ({
        x: xOffset + (arr.length === 1 ? spanW / 2 : (i / denom) * spanW),
        y: toY(v),
      }));
      if (pts.length >= 2) {
        ctx.fillStyle = fillRgba;
        ctx.beginPath();
        ctx.moveTo(pts[0].x, pad.top + plotH);
        for (const p of pts) ctx.lineTo(p.x, p.y);
        ctx.lineTo(pts[pts.length - 1].x, pad.top + plotH);
        ctx.closePath();
        ctx.fill();

        ctx.strokeStyle = color;
        ctx.lineWidth = 2.2;
        ctx.lineJoin = "round";
        ctx.beginPath();
        ctx.moveTo(pts[0].x, pts[0].y);
        for (let i = 1; i < pts.length; i++) ctx.lineTo(pts[i].x, pts[i].y);
        ctx.stroke();
      } else {
        ctx.fillStyle = color;
        ctx.beginPath();
        ctx.arc(pts[0].x, pts[0].y, 3.5, 0, Math.PI * 2);
        ctx.fill();
      }
    };

    const half = plotW / 2 - 6;
    drawSeries(this.down, "#38bdf8", "rgba(56, 189, 248, 0.18)", pad.left, half);
    drawSeries(this.up, "#818cf8", "rgba(129, 140, 248, 0.18)", pad.left + half + 12, half);
  }
}

window.LatencyChart = LatencyChart;
window.SpeedSparkline = SpeedSparkline;
