// StrataChart v4.3 XSS-safe DOM + Canvas renderer (zero innerHTML interpolation)
"use strict";

export function setSafeText(el, value) {
  if (!el) return;
  el.textContent = String(value ?? "");
}

export function createStatusChip(label, value, tone = "neutral") {
  const chip = document.createElement("span");
  chip.className = `sc-chip sc-chip-${["ok", "warn", "err", "neutral"].includes(tone) ? tone : "neutral"}`;
  const k = document.createElement("strong");
  k.textContent = String(label);
  const v = document.createElement("span");
  v.textContent = ` ${String(value ?? "")}`;
  chip.appendChild(k);
  chip.appendChild(v);
  return chip;
}

export function renderCandlesticks(canvas, bars, volSeries = null) {
  if (!canvas || !bars || bars.length === 0) return;
  const ctx = canvas.getContext("2d");
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  const w = canvas.clientWidth || 960;
  const h = canvas.clientHeight || 420;
  canvas.width = Math.floor(w * dpr);
  canvas.height = Math.floor(h * dpr);
  ctx.scale(dpr, dpr);
  ctx.clearRect(0, 0, w, h);

  let minP = Infinity;
  let maxP = -Infinity;
  for (const b of bars) {
    if (b.low < minP) minP = b.low;
    if (b.high > maxP) maxP = b.high;
  }
  const pad = Math.max((maxP - minP) * 0.08, 1e-6);
  minP -= pad;
  maxP += pad;
  const yOf = (p) => h - ((p - minP) / (maxP - minP)) * (h - 24) - 12;
  const step = w / bars.length;
  const bodyW = Math.max(1, step * 0.62);

  for (let i = 0; i < bars.length; i++) {
    const b = bars[i];
    const x = i * step + step / 2;
    const up = b.close >= b.open;
    const color = up ? "#2a9d8f" : "#c44536";
    ctx.strokeStyle = color;
    ctx.fillStyle = color;
    ctx.beginPath();
    ctx.moveTo(x, yOf(b.high));
    ctx.lineTo(x, yOf(b.low));
    ctx.stroke();
    const yOpen = yOf(b.open);
    const yClose = yOf(b.close);
    ctx.fillRect(x - bodyW / 2, Math.min(yOpen, yClose), bodyW, Math.max(1.2, Math.abs(yClose - yOpen)));
  }

  if (volSeries && volSeries.length === bars.length) {
    let maxV = Math.max(...volSeries, 1e-6);
    ctx.strokeStyle = "rgba(38, 70, 83, 0.75)";
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    for (let i = 0; i < volSeries.length; i++) {
      const x = i * step + step / 2;
      const y = h - 10 - (volSeries[i] / maxV) * (h * 0.28);
      if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
    }
    ctx.stroke();
  }
}
