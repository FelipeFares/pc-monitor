"use strict";
const $ = (id) => document.getElementById(id);
const HIST = 120;                    // 2 min a 1 s
const LIM = { gpu: { warm: 75, hot: 83 }, cpu: { warm: 80, hot: 90 } };
const hist = { gpu: { t: [], u: [] }, cpu: { t: [], u: [] }, fps: { f: [], l: [] } };

$("ip").textContent = location.host || "local";

/* ---------------------------------------------------------- utilidades */
const fmt = (v, d = 0) => (v == null || isNaN(v) ? "--" : Number(v).toFixed(d));
function heat(v, lim) { if (v == null) return "none"; return v >= lim.hot ? "hot" : v >= lim.warm ? "warm" : "ok"; }
const heatColor = (h) => (h === "hot" ? "var(--alert)" : h === "warm" ? "var(--accent)" : "var(--mint)");
function bar(id, pct, color) {
  const el = $(id); if (!el) return;
  el.style.width = Math.max(0, Math.min(100, pct || 0)) + "%";
  el.style.background = color || (pct >= 90 ? "var(--accent)" : "var(--mint)");
}
function push(arr, v) { arr.push(v); if (arr.length > HIST) arr.shift(); }
function dur(s) {
  s = Math.floor(s); const d = Math.floor(s / 86400), h = Math.floor(s % 86400 / 3600), m = Math.floor(s % 3600 / 60);
  return d ? `${d}d ${h}h` : h ? `${h}h ${m}m` : `${m}m`;
}

/* ---------------------------------------------------------- medidor */
const G_MIN = 25, G_MAX = 100, SEGS = 30, A0 = 135, SPAN = 270;
function polar(cx, cy, r, deg) { const a = (deg * Math.PI) / 180; return [cx + r * Math.cos(a), cy + r * Math.sin(a)]; }
function buildGauge(el, lim) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", "0 0 200 200");
  let html = "";
  // zonas de limite (anel externo fino)
  const zone = (from, to, color) => {
    const a = A0 + ((from - G_MIN) / (G_MAX - G_MIN)) * SPAN, b = A0 + ((to - G_MIN) / (G_MAX - G_MIN)) * SPAN;
    const [x1, y1] = polar(100, 100, 96, a), [x2, y2] = polar(100, 100, 96, b);
    return `<path d="M${x1} ${y1} A96 96 0 ${b - a > 180 ? 1 : 0} 1 ${x2} ${y2}" stroke="${color}" stroke-width="3" fill="none"/>`;
  };
  html += zone(G_MIN, lim.warm, "rgba(94,227,155,.35)") + zone(lim.warm, lim.hot, "rgba(240,135,36,.7)") + zone(lim.hot, G_MAX, "rgba(227,28,24,.85)");
  // segmentos
  for (let i = 0; i < SEGS; i++) {
    const a = A0 + (i / SEGS) * SPAN + 1.6, b = A0 + ((i + 1) / SEGS) * SPAN - 1.6;
    const [x1, y1] = polar(100, 100, 88, a), [x2, y2] = polar(100, 100, 88, b);
    const [x3, y3] = polar(100, 100, 72, b), [x4, y4] = polar(100, 100, 72, a);
    html += `<path class="seg" d="M${x1} ${y1} A88 88 0 0 1 ${x2} ${y2} L${x3} ${y3} A72 72 0 0 0 ${x4} ${y4}Z" fill="rgba(240,135,36,.1)"/>`;
  }
  // rótulos da escala
  for (const t of [30, 50, 70, 90]) {
    const [x, y] = polar(100, 100, 60, A0 + ((t - G_MIN) / (G_MAX - G_MIN)) * SPAN);
    html += `<text x="${x}" y="${y + 3}" text-anchor="middle" font-family="Share Tech Mono" font-size="8" fill="rgba(244,232,220,.4)">${t}</text>`;
  }
  html += `<line class="pico" x1="0" y1="0" x2="0" y2="0" stroke="#f4e8dc" stroke-width="2" opacity="0"/>`;
  html += `<text class="tval" x="100" y="112" text-anchor="middle" font-family="League Gothic" font-size="58" fill="#5ee39b">--</text>`;
  html += `<text x="100" y="128" text-anchor="middle" font-family="Barlow Condensed" font-weight="700" font-size="10" letter-spacing="1" fill="#f08724">°C · TEMPERATURA 温度</text>`;
  html += `<text class="tsub" x="100" y="146" text-anchor="middle" font-family="Share Tech Mono" font-size="8.5" fill="rgba(244,232,220,.62)"></text>`;
  svg.innerHTML = html;
  el.appendChild(svg);
  return { segs: [...svg.querySelectorAll(".seg")], val: svg.querySelector(".tval"), sub: svg.querySelector(".tsub"), pico: svg.querySelector(".pico"), lim };
}
function setGauge(g, v, sub, peak) {
  const h = heat(v, g.lim), col = { hot: "#e31c18", warm: "#f08724", ok: "#5ee39b", none: "rgba(244,232,220,.36)" }[h];
  const lit = v == null ? 0 : Math.round(((Math.min(Math.max(v, G_MIN), G_MAX) - G_MIN) / (G_MAX - G_MIN)) * SEGS);
  g.segs.forEach((s, i) => {
    let c = "rgba(240,135,36,.1)";
    if (i < lit) {
      const t = G_MIN + ((i + 1) / SEGS) * (G_MAX - G_MIN);
      c = t > g.lim.hot ? "#e31c18" : t > g.lim.warm ? "#f08724" : "#5ee39b";
    }
    s.setAttribute("fill", c);
  });
  g.val.textContent = v == null ? "--" : Math.round(v);
  g.val.setAttribute("fill", col);
  g.sub.textContent = sub || "";
  if (peak != null) {
    const a = A0 + ((Math.min(Math.max(peak, G_MIN), G_MAX) - G_MIN) / (G_MAX - G_MIN)) * SPAN;
    const [x1, y1] = polar(100, 100, 70, a), [x2, y2] = polar(100, 100, 99, a);
    Object.entries({ x1, y1, x2, y2, opacity: 0.9 }).forEach(([k, val]) => g.pico.setAttribute(k, val));
  }
}
const gGpu = buildGauge($("gGpu"), LIM.gpu), gCpu = buildGauge($("gCpu"), LIM.cpu);

/* ---------------------------------------------------------- gráfico */
function draw(canvas, h) {
  const dpr = window.devicePixelRatio || 1, w = canvas.clientWidth, ht = canvas.clientHeight;
  if (!w || !ht) return;
  if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(ht * dpr)) {
    canvas.width = Math.round(w * dpr); canvas.height = Math.round(ht * dpr);
  }
  const c = canvas.getContext("2d");
  c.setTransform(dpr, 0, 0, dpr, 0, 0);
  c.clearRect(0, 0, w, ht);
  const pad = 3, H = ht - pad * 2, step = w / (HIST - 1), x0 = w - (h.u.length - 1) * step;
  c.strokeStyle = "rgba(240,135,36,.1)"; c.lineWidth = 1;
  for (const f of [0.25, 0.5, 0.75]) { c.beginPath(); c.moveTo(0, pad + H * f + 0.5); c.lineTo(w, pad + H * f + 0.5); c.stroke(); }
  for (let x = w; x > 0; x -= step * 30) { c.beginPath(); c.moveTo(x - 0.5, pad); c.lineTo(x - 0.5, ht - pad); c.stroke(); }
  // uso (área)
  if (h.u.length > 1) {
    c.beginPath(); c.moveTo(x0, ht);
    h.u.forEach((v, i) => c.lineTo(x0 + i * step, pad + H * (1 - (v || 0) / 100)));
    c.lineTo(w, ht); c.closePath();
    const gr = c.createLinearGradient(0, 0, 0, ht); gr.addColorStop(0, "rgba(94,227,155,.32)"); gr.addColorStop(1, "rgba(94,227,155,.02)");
    c.fillStyle = gr; c.fill();
    c.beginPath(); h.u.forEach((v, i) => { const y = pad + H * (1 - (v || 0) / 100); i ? c.lineTo(x0 + i * step, y) : c.moveTo(x0, y); });
    c.strokeStyle = "rgba(94,227,155,.85)"; c.lineWidth = 1.3; c.stroke();
  }
  // temperatura (linha, escala 25–100 °C)
  if (h.t.some((v) => v != null)) {
    c.beginPath(); let started = false;
    h.t.forEach((v, i) => {
      if (v == null) { started = false; return; }
      const y = pad + H * (1 - (Math.min(Math.max(v, G_MIN), G_MAX) - G_MIN) / (G_MAX - G_MIN));
      started ? c.lineTo(x0 + i * step, y) : c.moveTo(x0 + i * step, y); started = true;
    });
    c.strokeStyle = "#f08724"; c.lineWidth = 2; c.stroke();
  }
}

/* gráfico do FPS: linha verde = FPS, linha laranja tracejada = 1% low, escala automática */
function drawFps(canvas, h) {
  const dpr = window.devicePixelRatio || 1, w = canvas.clientWidth, ht = canvas.clientHeight;
  if (!w || !ht) return;
  if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(ht * dpr)) {
    canvas.width = Math.round(w * dpr); canvas.height = Math.round(ht * dpr);
  }
  const c = canvas.getContext("2d");
  c.setTransform(dpr, 0, 0, dpr, 0, 0);
  c.clearRect(0, 0, w, ht);
  const vals = h.f.filter((v) => v != null);
  const top = Math.max(60, Math.ceil((Math.max(0, ...vals) * 1.12) / 30) * 30);
  const pad = 4, H = ht - pad * 2, step = w / (HIST - 1), x0 = w - (h.f.length - 1) * step;
  const y = (v) => pad + H * (1 - Math.min(v, top) / top);
  // linhas de referência (30 / 60 / 120 / 144 / 240) com rótulo
  c.font = "9px 'Share Tech Mono', monospace"; c.textAlign = "left"; c.textBaseline = "bottom";
  for (const ref of [30, 60, 120, 144, 240]) {
    if (ref >= top) continue;
    const yy = Math.round(y(ref)) + 0.5;
    c.strokeStyle = "rgba(240,135,36,.13)"; c.lineWidth = 1;
    c.beginPath(); c.moveTo(0, yy); c.lineTo(w, yy); c.stroke();
    c.fillStyle = "rgba(244,232,220,.38)"; c.fillText(ref, 3, yy - 1);
  }
  if (!vals.length) {
    c.fillStyle = "rgba(244,232,220,.3)"; c.textAlign = "center"; c.textBaseline = "middle";
    c.fillText("aguardando um jogo…", w / 2, ht / 2); return;
  }
  // trechos contínuos (o FPS some quando não há jogo)
  const trechos = (arr) => {
    const out = []; let cur = [];
    arr.forEach((v, i) => { if (v == null) { if (cur.length) out.push(cur); cur = []; } else cur.push([x0 + i * step, y(v)]); });
    if (cur.length) out.push(cur); return out;
  };
  const gr = c.createLinearGradient(0, 0, 0, ht); gr.addColorStop(0, "rgba(94,227,155,.3)"); gr.addColorStop(1, "rgba(94,227,155,.02)");
  for (const t of trechos(h.f)) {
    c.beginPath(); c.moveTo(t[0][0], ht); t.forEach(([x, yy]) => c.lineTo(x, yy)); c.lineTo(t[t.length - 1][0], ht); c.closePath();
    c.fillStyle = gr; c.fill();
    c.beginPath(); t.forEach(([x, yy], i) => (i ? c.lineTo(x, yy) : c.moveTo(x, yy)));
    c.strokeStyle = "#5ee39b"; c.lineWidth = 1.8; c.stroke();
  }
  c.setLineDash([4, 3]);
  for (const t of trechos(h.l)) {
    c.beginPath(); t.forEach(([x, yy], i) => (i ? c.lineTo(x, yy) : c.moveTo(x, yy)));
    c.strokeStyle = "rgba(240,135,36,.9)"; c.lineWidth = 1.3; c.stroke();
  }
  c.setLineDash([]);
}

/* ---------------------------------------------------------- pico da sessão */
let pico = JSON.parse(localStorage.getItem("pico") || "null") || { gpu: null, cpu: null, desde: Date.now() };
function savePico() { localStorage.setItem("pico", JSON.stringify(pico)); }
$("btnZerar").onclick = () => { pico = { gpu: null, cpu: null, desde: Date.now() }; savePico(); };

/* ---------------------------------------------------------- núcleos */
let coreEls = [];
function cores(list, cpu) {
  const box = $("nucleos");
  if (coreEls.length !== list.length) {
    box.innerHTML = ""; coreEls = [];
    const pThreads = cpu.threads && cpu.cores && cpu.threads > cpu.cores ? (cpu.threads - cpu.cores) * 2 : list.length;
    list.forEach((_, i) => { const el = document.createElement("i"); if (i >= pThreads) el.className = "e"; box.appendChild(el); coreEls.push(el); });
  }
  list.forEach((v, i) => {
    coreEls[i].style.height = Math.max(4, v) + "%";
    coreEls[i].style.background = v >= 95 ? "var(--accent)" : "var(--mint)";
  });
}

/* ---------------------------------------------------------- baterias (BatteryHub) */
const ICON = {
  mouse: '<rect x="7" y="3" width="10" height="18" rx="5"/><path d="M12 3v6"/>',
  keyboard: '<rect x="2.5" y="6" width="19" height="12" rx="1.5"/><path d="M6 10h.01M9.5 10h.01M13 10h.01M16.5 10h.01M6 13.5h.01M18 13.5h.01M8.5 14.5h7"/>',
  gamepad: '<path d="M7 8h10a4.5 4.5 0 0 1 4.3 5.8l-1 3.3a2.2 2.2 0 0 1-3.7.9L14.5 16h-5l-2.1 2a2.2 2.2 0 0 1-3.7-.9l-1-3.3A4.5 4.5 0 0 1 7 8z"/><path d="M7.5 11v3M6 12.5h3M15.5 12h.01M17.5 13.5h.01"/>',
  headset: '<path d="M4 15v-3a8 8 0 0 1 16 0v3"/><rect x="3" y="14" width="4" height="6" rx="1.5"/><rect x="17" y="14" width="4" height="6" rx="1.5"/>',
  outro: '<rect x="3" y="7" width="16" height="10" rx="1.5"/><path d="M21 10.5v3"/>',
};
const KIND = { mouse: "mouse", keyboard: "keyboard", gamepad: "gamepad", controller: "gamepad", headset: "headset", headphones: "headset" };
let batAssin = "";
function baterias(b) {
  const tile = $("tBat"), devs = (b && b.devices) || [];
  const tem = devs.length > 0;
  tile.hidden = !tem;
  document.querySelector(".faixa").classList.toggle("com-bat", tem);
  if (!tem) return;
  const assin = JSON.stringify(devs);
  if (assin === batAssin) return;          // só redesenha quando algo muda
  batAssin = assin;
  $("batLista").innerHTML = devs.map((d) => {
    const pct = d.percent, off = d.connected === false || d.asleep || pct == null;
    const st = off ? "off" : d.charging ? "carregando" : d.low || pct <= 20 ? "baixa" : pct <= 40 ? "meio" : "ok";
    const extra = d.connected === false ? "desconectado" : d.asleep ? "dormindo" : d.charging ? "⚡ carregando" : pct == null ? "sem leitura" : "";
    const curto = (d.name || "").replace(/\b(wireless|keyboard|mouse|gaming|controller|headset|teclado|sem fio)\b/gi, "").replace(/\s+/g, " ").trim() || d.name;
    const svg = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICON[KIND[d.kind] || "outro"]}</svg>`;
    return `<div class="bat" data-st="${st}" title="${esc(d.name)} · ${esc(d.via || "")}">${svg}
      <span class="nome">${esc(curto)}${extra ? " · " + esc(extra) : ""}</span>
      <span class="pct">${pct == null ? "--" : pct}<small>%</small></span>
      <span class="bb"><i style="width:${Math.max(0, Math.min(100, pct || 0))}%"></i></span></div>`;
  }).join("");
}

/* ---------------------------------------------------------- atualização */
const PARADO_S = 8;
let falhas = 0, cpuPowerMax = 65;
function render(s) {
  const g = s.gpu || {}, c = s.cpu || {}, hw = s.hw || {}, m = s.mem || {};
  $("aviso").hidden = !!s.hwinfo;

  /* GPU */
  $("gpuNome").textContent = `${g.name || "--"} · ${g.pstate || ""}`;
  const gh = heat(g.temp, LIM.gpu);
  $("uGpu").dataset.heat = gh;
  const gsub = [hw.gpuHotspot != null && `hotspot ${fmt(hw.gpuHotspot)}`, hw.gpuMemJunction != null && `mem ${fmt(hw.gpuMemJunction)}`]
    .filter(Boolean).join(" · ") || (pico.gpu != null ? `pico ${fmt(pico.gpu)}°` : "");
  if (g.temp != null) pico.gpu = Math.max(pico.gpu ?? 0, g.temp);
  setGauge(gGpu, g.temp, gsub, pico.gpu);
  $("gpuUtil").textContent = fmt(g.util); bar("gpuUtilBar", g.util);
  $("gpuClock").textContent = fmt(g.clock);
  $("gpuClockSub").textContent = `mem ${fmt(g.memClock)} · máx ${fmt(g.clockMax)}`;
  $("gpuPower").textContent = fmt(g.power);
  bar("gpuPowerBar", g.powerLimit ? (g.power / g.powerLimit) * 100 : 0, "var(--accent)");
  $("gpuVram").textContent = fmt(g.vramUsed, 1);
  $("gpuVramTot").textContent = `/ ${fmt(g.vramTotal, 0)} GB`;
  bar("gpuVramBar", g.vramTotal ? (g.vramUsed / g.vramTotal) * 100 : 0);
  $("gpuExtra").textContent = `ventoinha ${fmt(g.fan)}% · limite ${fmt(g.powerLimit)} W${g.encoder ? ` · encoder ${fmt(g.encoder)}%` : ""}`;
  $("gpuTags").innerHTML = (g.limits || []).map((l) => `<span class="tag ${l === "TÉRMICO" ? "hot" : "on"}">${l}</span>`).join("") +
    (gh === "hot" ? `<span class="tag hot">警告 QUENTE</span>` : "");

  /* CPU */
  $("cpuNome").textContent = `${c.name || "--"} · ${c.cores || "-"}C/${c.threads || "-"}T`;
  const ch = heat(c.temp, LIM.cpu);
  $("uCpu").dataset.heat = ch;
  if (c.temp != null) pico.cpu = Math.max(pico.cpu ?? 0, c.temp);
  setGauge(gCpu, c.temp, s.hwinfo ? (pico.cpu != null ? `pico ${fmt(pico.cpu)}°` : "") : "sem sensores", pico.cpu);
  $("cpuUtil").textContent = fmt(c.util); bar("cpuUtilBar", c.util);
  $("cpuClock").textContent = fmt(c.pClock ?? c.clock);
  $("cpuClockSub").textContent = c.pClock != null ? `P ${fmt(c.pClock)} · E ${fmt(c.eClock)}` : "efetivo (Windows)";
  $("cpuPower").textContent = fmt(c.power);
  // escala da barra: maior consumo visto na sessão (mín. 65 W) — serve para qualquer CPU
  if (c.power != null) cpuPowerMax = Math.max(cpuPowerMax, c.power);
  bar("cpuPowerBar", c.power ? (c.power / cpuPowerMax) * 100 : 0, "var(--accent)");
  $("ram").textContent = fmt(m.used, 1);
  $("ramTot").textContent = `/ ${fmt(m.total, 0)} GB`;
  bar("ramBar", m.pct);
  $("cpuTags").innerHTML = hw.cpuVcore != null ? `<span class="tag">${fmt(hw.cpuVcore, 3)} V</span>` : "";
  if (ch === "hot") $("cpuTags").innerHTML += `<span class="tag hot">警告 QUENTE</span>`;
  cores(c.coreUtil || [], c);

  /* histórico */
  push(hist.gpu.t, g.temp); push(hist.gpu.u, g.util);
  push(hist.cpu.t, c.temp ?? null); push(hist.cpu.u, c.util);
  draw($("cGpu"), hist.gpu); draw($("cCpu"), hist.cpu);

  /* faixa */
  const pm = s.fps || {};
  const fv = pm.fps ?? hw.fps, low = pm.fps != null ? pm.low1 : hw.fps1, ftm = pm.fps != null ? pm.frametime : hw.frametime;
  const fpsOn = fv != null;
  $("tFps").toggleAttribute("data-off", !fpsOn);
  $("fps").textContent = fpsOn ? fmt(fv) : "--";
  push(hist.fps.f, fpsOn ? fv : null); push(hist.fps.l, fpsOn && low != null ? low : null);
  drawFps($("cFps"), hist.fps);
  $("fpsLow").textContent = fpsOn && low != null ? `1% ${fmt(low)}` : "";
  $("fpsSub").textContent = fpsOn
    ? [s.sessao && s.sessao.jogo === (pm.titulo || pm.app) ? s.sessao.nome : pm.titulo || pm.app, ftm != null && `${fmt(ftm, 1)} ms`, s.sessao && s.sessao.jogo === (pm.titulo || pm.app) && `sessão ${dur(s.sessao.dur)}`].filter(Boolean).join(" · ")
    : pm.erro && /acess|access|admin|elev|privil|Performance Log/i.test(pm.erro) ? "sem permissão: reinicie o Windows" : pm.erro ? `leitor de FPS com erro: ${pm.erro}` : "nenhum jogo na tela";
  $("sensFonte").textContent = `${s.fonte === "lhm" ? "LibreHardwareMonitor" : s.fonte === "hwinfo" ? "HWiNFO" : "sem fonte"} · atual / mín / máx`;
  $("pkGpu").textContent = fmt(pico.gpu); $("pkCpu").textContent = fmt(pico.cpu);
  $("pkDesde").textContent = new Date(pico.desde).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
  savePico();

  const fans = (hw.fans || []).map((f) => `<span>${f.label.replace(/^Chassis|^System/i, "Gab.").slice(0, 12)}</span> <em>${f.rpm}</em>`);
  fans.unshift(`<span>GPU</span> <em>${fmt(g.fan)}%</em>`);
  $("fans").innerHTML = fans.slice(0, 3).join("<br>");

  $("netRx").textContent = fmt(s.net?.rx, s.net?.rx < 10 ? 1 : 0);
  $("netTx").textContent = `↑ ${fmt(s.net?.tx, 1)} Mb/s`;
  const dsk = [`<span>L</span> <em>${fmt(s.disk?.read, 1)}</em> <span>E</span> <em>${fmt(s.disk?.write, 1)}</em> <span>MB/s</span>`];
  (hw.drives || []).slice(0, 2).forEach((d) => dsk.push(`<span>${d.name.slice(0, 14)}</span> <em>${d.temp}°</em>${d.vida != null ? ` <em title="vida restante">♥${d.vida}%</em>` : ""}`));
  $("disco").innerHTML = dsk.join("<br>");

  baterias(s.baterias);
  if (!$("ssds").hidden) renderSsds(hw.drives || []);
  ultimoStats = s;
  ctlRender(s);
  verOcioso(s);

  /* placa de status */
  const p = $("plate");
  if (gh === "hot" || ch === "hot") { p.dataset.tone = "alert"; p.innerHTML = "TEMP. ALTA <i>警告</i>"; }
  else if (gh === "warm" || ch === "warm") { p.dataset.tone = "warn"; p.innerHTML = "ATENÇÃO <i>注意</i>"; }
  else { p.dataset.tone = "ok"; p.innerHTML = "TUDO NO AR <i>稼働</i>"; }
  // o servidor responde, mas a coleta parou: os números da tela são velhos
  const parado = s.idade > PARADO_S;
  document.body.toggleAttribute("data-parado", parado);
  if (parado) { p.dataset.tone = "alert"; p.innerHTML = `DADOS PARADOS HÁ ${dur(s.idade)} <i>停止</i>`; }
  if ((s.alertas || []).length && p.dataset.tone !== "alert") { p.dataset.tone = "alert"; p.innerHTML = "ALERTA <i>警報</i>"; }

  alarmes(s.alertas || []);
}

/* ---------------------------------------------------------- alarme */
/* O servidor diz quais alertas estão ativos; aqui ficam o som, o pisca e o silêncio.
   Tocar na tela silencia os alertas mostrados por 5 min (cada um pelo seu id). */
const SILENCIO_MS = 5 * 60 * 1000;
let silencio = JSON.parse(localStorage.getItem("silencio") || "{}");
let alarmeAtivo = [], audio = null, somTimer = null;

function alarmes(lista) {
  const agora = Date.now();
  for (const id in silencio) if (silencio[id] < agora) delete silencio[id];
  alarmeAtivo = lista.filter((a) => !silencio[a.id]);
  const el = $("alarme");
  if (!alarmeAtivo.length) { el.hidden = true; pararSom(); return; }
  el.dataset.nivel = alarmeAtivo.some((a) => a.nivel === "critico") ? "critico" : "aviso";
  $("alarmeTitulo").textContent = el.dataset.nivel === "critico" ? "ALERTA" : "ATENÇÃO";
  $("alarmeLista").innerHTML = alarmeAtivo.map((a) => `<li>${esc(a.titulo)}<small>${esc(a.detalhe || "")}</small></li>`).join("");
  el.hidden = false;
  tocarSom();
}

function silenciar() {
  const ate = Date.now() + SILENCIO_MS;
  alarmeAtivo.forEach((a) => (silencio[a.id] = ate));
  localStorage.setItem("silencio", JSON.stringify(silencio));
  alarmeAtivo = [];
  $("alarme").hidden = true;
  pararSom();
}
$("alarme").addEventListener("click", silenciar);

/* som sintetizado (sem arquivo): sirene de dois tons; o aviso é um bipe mais calmo */
function liberarAudio() {
  if (!audio) { try { audio = new (window.AudioContext || window.webkitAudioContext)(); } catch (e) { return; } }
  if (audio.state === "suspended") audio.resume();
}
addEventListener("pointerdown", liberarAudio, { passive: true });

function bip(freq, ini, dur, vol) {
  const o = audio.createOscillator(), g = audio.createGain();
  o.type = "square"; o.frequency.value = freq;
  g.gain.setValueAtTime(0, ini);
  g.gain.linearRampToValueAtTime(vol, ini + 0.01);
  g.gain.setValueAtTime(vol, ini + dur - 0.03);
  g.gain.linearRampToValueAtTime(0, ini + dur);
  o.connect(g).connect(audio.destination);
  o.start(ini); o.stop(ini + dur + 0.02);
}

function cicloSom() {
  if (!audio || audio.state !== "running") { $("alarmeSom").hidden = false; return; }
  $("alarmeSom").hidden = true;
  const t = audio.currentTime + 0.02;
  if ($("alarme").dataset.nivel === "critico") {
    for (let i = 0; i < 4; i++) bip(i % 2 ? 740 : 988, t + i * 0.22, 0.2, 0.12);
  } else {
    bip(880, t, 0.12, 0.08); bip(880, t + 0.2, 0.12, 0.08);
  }
}

function tocarSom() {
  if (somTimer) return;
  cicloSom();
  somTimer = setInterval(cicloSom, 1600);
}
function pararSom() { clearInterval(somTimer); somTimer = null; }

async function tick() {
  try {
    const r = await fetch("/api/stats", { cache: "no-store", signal: AbortSignal.timeout(5000) });
    const s = await r.json();
    falhas = 0;
    if (s.ts) render(s);
  } catch (e) {
    if (++falhas >= 3) { document.body.toggleAttribute("data-parado", true); const p = $("plate"); p.dataset.tone = "alert"; p.innerHTML = "SEM SINAL <i>切断</i>"; }
  } finally {
    setTimeout(tick, 1000);
  }
}
tick();

/* relógio */
function relogio() {
  $("relogioTxt").textContent = (() => { const d = new Date(); return `${String(d.getDate()).padStart(2, "0")} ${["jan","fev","mar","abr","mai","jun","jul","ago","set","out","nov","dez"][d.getMonth()]} · ${d.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" })}`; })();
}
relogio(); setInterval(relogio, 10000);
addEventListener("resize", () => { draw($("cGpu"), hist.gpu); draw($("cCpu"), hist.cpu); drawFps($("cFps"), hist.fps); });

/* ---------------------------------------------------------- tela acesa */
/* Sempre ligado (no site e no app). Dois jeitos:
   1) Wake Lock do navegador — só existe em endereço seguro (app instalado ou flag do Chrome);
   2) senão, um vídeo mudo em loop, que faz o Android não apagar a tela. */
let lock = null, modoAcesa = "off";
let querAcesa = localStorage.getItem("acesa") !== "0";
function mostrarAcesa() {
  const b = $("btnAcesa");
  b.dataset.modo = querAcesa ? modoAcesa : "desligado";
  b.innerHTML = !querAcesa ? "TELA NORMAL <i>通常</i>" : modoAcesa === "off" ? "TOQUE P/ TELA ACESA <i>常時</i>" : "TELA ACESA <i>常時</i>";
  b.title = { lock: "tela acesa pelo Wake Lock", video: "tela acesa pelo vídeo em loop", off: "toque na tela para ativar", desligado: "a tela pode apagar" }[b.dataset.modo];
}
async function manterAcesa() {
  if (!querAcesa || document.hidden) return mostrarAcesa();
  if ("wakeLock" in navigator && window.isSecureContext) {
    try {
      if (!lock || lock.released) {
        lock = await navigator.wakeLock.request("screen");
        lock.addEventListener("release", () => { modoAcesa = "off"; mostrarAcesa(); if (!document.hidden) setTimeout(manterAcesa, 1000); });
      }
      modoAcesa = "lock"; return mostrarAcesa();
    } catch (e) { /* cai para o vídeo */ }
  }
  const v = $("awake");
  try { if (v.paused) await v.play(); modoAcesa = "video"; } catch (e) { modoAcesa = "off"; }
  mostrarAcesa();
}
function soltarAcesa() { lock?.release(); lock = null; $("awake").pause(); modoAcesa = "off"; mostrarAcesa(); }
$("btnAcesa").onclick = () => {
  querAcesa = !(querAcesa && modoAcesa !== "off");
  localStorage.setItem("acesa", querAcesa ? "1" : "0");
  querAcesa ? manterAcesa() : soltarAcesa();
};
manterAcesa();
// o navegador pode exigir um toque antes de tocar vídeo: tenta de novo no primeiro toque
addEventListener("pointerdown", () => { if (querAcesa && modoAcesa === "off") manterAcesa(); }, { passive: true });
document.addEventListener("visibilitychange", () => { if (!document.hidden) manterAcesa(); });
setInterval(() => { if (querAcesa && !document.hidden && modoAcesa === "video" && $("awake").paused) manterAcesa(); }, 10000);

/* ---------------------------------------------------------- modo jogo */
$("btnJogo").onclick = async () => {
  try { document.fullscreenElement ? await document.exitFullscreen() : await document.documentElement.requestFullscreen({ navigationUI: "hide" }); } catch (e) {}
  manterAcesa();
};
document.addEventListener("fullscreenchange", () => {
  $("btnJogo").innerHTML = document.fullscreenElement ? "SAIR <i>戻る</i>" : "MODO JOGO <i>全画面</i>";
});

/* aberto como app instalado (tela cheia) */
function comoApp() { return matchMedia("(display-mode: fullscreen), (display-mode: standalone)").matches; }
if (comoApp()) $("btnJogo").hidden = true;
if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js").catch(() => {});

/* ---------------------------------------------------------- sensores */
let sensTimer = null, sensDados = [];
function renderSens() {
  const q = $("busca").value.trim().toLowerCase();
  if (!sensDados.length) { $("sensLista").innerHTML = `<p class="vazio">Nenhum sensor. Abra o LibreHardwareMonitor (ou o HWiNFO64 com Shared Memory).</p>`; return; }
  const grupos = {};
  for (const r of sensDados) {
    if (q && !(r.label + " " + r.sensor).toLowerCase().includes(q)) continue;
    (grupos[r.sensor] ||= []).push(r);
  }
  const casas = (u) => (u === "V" ? 3 : u === "W" || u === "A" || u === "%" ? 1 : 0);
  $("sensLista").innerHTML = Object.entries(grupos).map(([nome, rs]) =>
    `<section class="sens-grupo"><h3>${esc(nome)}</h3>${rs.map((r) =>
      `<div>${esc(r.label)}<b>${fmt(r.value, casas(r.unit))} ${esc(r.unit)}</b><span>${fmt(r.min, casas(r.unit))}</span><span>${fmt(r.max, casas(r.unit))}</span></div>`).join("")}</section>`).join("");
}
function esc(t) { return String(t).replace(/[&<>"]/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[ch])); }
async function puxarSens() {
  try { sensDados = await (await fetch("/api/sensors", { cache: "no-store" })).json(); } catch (e) {}
  renderSens();
}
$("btnSensores").onclick = () => { $("sensores").hidden = false; puxarSens(); sensTimer = setInterval(puxarSens, 2000); };
$("btnFechar").onclick = () => { $("sensores").hidden = true; clearInterval(sensTimer); };
$("busca").oninput = renderSens;

/* ---------------------------------------------------------- saúde dos SSDs */
function renderSsds(lista) {
  const n = (k, v, un, cl = "") => (v == null ? "" : `<div><span class="k">${k}</span><span class="v ${cl}">${v}${un ? `<small>${un}</small>` : ""}</span></div>`);
  const num = (v) => (v == null ? null : v.toLocaleString("pt-BR"));
  $("ssdLista").innerHTML = lista.map((d) => {
    const usado = d.totalGB ? 100 - (d.livreGB / d.totalGB) * 100 : null;
    return `<section class="ssd"><h3>${esc(d.name)}</h3>
      ${d.vida == null ? "" : `<span class="bar"><i style="width:${d.vida}%;background:${d.vida <= 10 ? "var(--alert)" : d.vida <= 30 ? "var(--accent)" : "var(--mint)"}"></i></span>`}
      <div class="ses-num">
        ${n("VIDA RESTANTE", num(d.vida), "%", d.vida <= 10 ? "quente" : d.vida <= 30 ? "morno" : "")}
        ${n("TEMPERATURA", num(d.temp), "°C", d.temp >= 75 ? "quente" : d.temp >= 65 ? "morno" : "")}
        ${n("ESPAÇO LIVRE", num(d.livreGB), `GB de ${num(d.totalGB)}`, usado >= 95 ? "quente" : usado >= 85 ? "morno" : "")}
        ${n("GRAVADOS", num(d.gravadoTB), "TB")}${n("LIDOS", num(d.lidoTB), "TB")}
        ${n("TEMPO LIGADO", d.horas == null ? null : num(Math.round(d.horas / 24)), "dias")}
        ${n("RESERVA", num(d.reserva), d.reservaMin != null ? `% · mín. ${d.reservaMin}%` : "%", d.reserva < d.reservaMin ? "quente" : "")}
      </div>${d.vida == null ? `<p class="vazio">Só a temperatura: a saúde vem do LibreHardwareMonitor.</p>` : ""}</section>`;
  }).join("") || `<p class="vazio">Nenhum SSD informado. Abra o LibreHardwareMonitor.</p>`;
}
$("tDisco").onclick = () => { renderSsds(((ultimoStats || {}).hw || {}).drives || []); $("ssds").hidden = false; };
$("tDisco").onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); $("tDisco").click(); } };
$("btnFecharSsds").onclick = () => ($("ssds").hidden = true);

/* ---------------------------------------------------------- sessões de jogo */
let sesMes = "", sesSel = null, sesTimer = null, sesDados = null;
const dataCurta = (t) => new Date(t * 1000).toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
const horas = (s) => (s >= 3600 ? `${(s / 3600).toFixed(1).replace(".", ",")} h` : `${Math.max(1, Math.round(s / 60))} min`);
const reais = (v) => (v == null ? null : v.toLocaleString("pt-BR", { style: "currency", currency: "BRL" }));

const nomeMes = (m, longo) => { const [a, n] = m.split("-"); return `${MESES[n - 1].toUpperCase()} ${longo ? a : a.slice(2)}`; };
const resumoSoma = (t) => `<div class="soma">${horas(t.seg)}<span>${t.n} ${t.n === 1 ? "sessão" : "sessões"} · ${((t.wh || 0) / 1000).toFixed(2).replace(".", ",")} kWh${t.custo != null ? " · " + reais(t.custo) : ""}</span></div>`;

/* outras sessões do mesmo jogo, com a diferença de FPS desta para cada uma */
function comparar(d) {
  if (!d.outras.length) return "";
  const difs = (a, b) => {
    if (a == null || !b) return "";
    const p = Math.round((a / b - 1) * 100);
    return `<small class="${p > 0 ? "mais" : p < 0 ? "menos" : ""}">${p > 0 ? "+" : ""}${p}%</small>`;
  };
  const linha = (x, esta) => `<tr ${esta ? 'class="esta"' : `data-id="${x.id}"`}><td>${esta ? "ESTA" : dataCurta(x.inicio)}</td><td>${dur(x.dur)}</td>
    <td>${fmt(x.fps_med)}${esta ? "" : difs(d.fps_med, x.fps_med)}</td><td>${fmt(x.fps_low1)}${esta ? "" : difs(d.fps_low1, x.fps_low1)}</td>
    <td>${fmt(x.gpu_tmax)}°</td><td>${fmt(x.gpu_wmed)} W</td><td>${esc(x.driver || "--")}</td></tr>`;
  return `<div class="ses-comp"><h4>COMPARAR COM AS OUTRAS SESSÕES · 比較</h4><table>
    <thead><tr><th>QUANDO</th><th>DURAÇÃO</th><th>FPS</th><th>1% LOW</th><th>GPU MÁX</th><th>GPU MÉD</th><th>DRIVER</th></tr></thead>
    <tbody>${linha(d, true)}${d.outras.map((x) => linha(x)).join("")}</tbody></table>
    <p>+% quer dizer que esta sessão foi mais rápida que aquela.</p></div>`;
}

async function puxarSessoes() {
  try {
    const pedido = sesMes, r = await (await fetch("/api/sessoes" + (pedido ? `?mes=${pedido}` : ""), { cache: "no-store" })).json();
    if (pedido !== sesMes) return;     // trocou de mês enquanto carregava
    sesDados = r;
  } catch (e) { return; }
  const L = sesDados;
  $("sesInfo").textContent = L.candidato
    ? `detectando ${L.candidato.jogo}… começa em ${L.candidato.falta} s`
    : L.precoKwh ? `energia a R$ ${L.precoKwh.toLocaleString("pt-BR", { minimumFractionDigits: 3, maximumFractionDigits: 3 })}/kWh` : "";
  $("sesMeses").hidden = !L.meses.length;
  $("sesMeses").innerHTML = [["", "TUDO"], ...L.meses.map((m) => [m.mes, nomeMes(m.mes)])]
    .map(([m, t]) => `<button type="button" class="mini" data-mes="${m}" aria-pressed="${m === sesMes}">${t}</button>`).join("");
  $("sesJogos").innerHTML = L.jogos.length
    ? `<h3>${sesMes ? nomeMes(sesMes, true) : "TUDO"} · 合計</h3>` + resumoSoma(L.total) + L.jogos.map((j) => `<div>${esc(j.nome)}<span>${horas(j.seg)} · ${j.n}×${j.custo != null ? " · " + reais(j.custo) : ""}</span></div>`).join("")
    : "";
  if (L.ignorados.length) $("sesJogos").innerHTML += `<h3>NÃO SÃO JOGOS</h3>` + L.ignorados.map((a) =>
    `<div class="ign">${esc(a)}<button type="button" class="mini" data-ejogo="${esc(a)}">é jogo</button></div>`).join("");
  $("sesJogos").hidden = !L.jogos.length && !L.ignorados.length;
  $("sesLista").innerHTML = L.sessoes.map((x) => `<li data-id="${x.id}" aria-current="${x.id === sesSel}">
      <b>${esc(x.nome)}</b><em>${fmt(x.fps_med)} fps</em>
      <span>${x.aoVivo ? `<span class="vivo">● AO VIVO</span>` : dataCurta(x.inicio)} · ${dur(x.dur)}</span><em>${x.gpu_tmax != null ? fmt(x.gpu_tmax) + "°" : ""}</em></li>`).join("");
  if (sesSel == null && L.sessoes.length) sesSel = L.sessoes[0].id;
  if (sesSel != null && !L.sessoes.some((x) => x.id === sesSel)) sesSel = L.sessoes.length ? L.sessoes[0].id : null;
  if (sesSel != null) abrirSessao(sesSel, true);
  else $("sesDet").innerHTML = `<p class="ses-vazio">Nenhuma sessão ainda. Uma sessão começa quando um jogo fica 30 s com FPS na tela.</p>`;
}

async function abrirSessao(id, silencioso) {
  sesSel = id;
  document.querySelectorAll("#sesLista li").forEach((li) => li.setAttribute("aria-current", String(+li.dataset.id === id)));
  let d;
  try { d = await (await fetch(`/api/sessoes/${id}`, { cache: "no-store" })).json(); } catch (e) { return; }
  const quente = (v, lim) => (v == null ? "" : v >= lim.hot ? "quente" : v >= lim.warm ? "morno" : "");
  const n = (k, v, un, cls = "") => `<div><span class="k">${k}</span><span class="v ${cls}">${v}${un ? `<small>${un}</small>` : ""}</span></div>`;
  const kwh = d.wh != null ? (d.wh / 1000).toFixed(2).replace(".", ",") : "--";
  const lim = [d.lim_power_s && `energia ${dur(d.lim_power_s)}`, d.lim_term_s && `temperatura ${dur(d.lim_term_s)}`].filter(Boolean).join(" · ");
  const rolagem = $("sesDet").scrollTop;
  $("sesDet").innerHTML = `
    <h3>${esc(d.nome)}<button type="button" class="mini ses-acao" data-renomear="${esc(d.jogo)}" data-nome="${esc(d.nome)}">renomear</button><button type="button" class="mini ses-acao" data-naojogo="${esc(d.jogo)}">não é jogo</button><small>${d.aoVivo ? "● ao vivo · " : ""}${dataCurta(d.inicio)} · ${dur(d.dur)}</small></h3>
    <div class="ses-num">
      ${n("FPS MÉDIO", fmt(d.fps_med))}${n("1% LOW", fmt(d.fps_low1))}${n("MÍNIMO", fmt(d.fps_min), "média 5 s")}
      ${n("GPU MÁX / MÉD", `${fmt(d.gpu_tmax)}°`, `${fmt(d.gpu_tmed)}°`, quente(d.gpu_tmax, LIM.gpu))}
      ${n("CPU MÁX / MÉD", `${fmt(d.cpu_tmax)}°`, `${fmt(d.cpu_tmed)}°`, quente(d.cpu_tmax, LIM.cpu))}
      ${n("CONSUMO MÉDIO", fmt((d.gpu_wmed || 0) + (d.cpu_wmed || 0)), "W GPU+CPU")}
      ${n("ENERGIA", kwh, "kWh")}${d.custo != null ? n("CUSTO", reais(d.custo), "estimado") : ""}
      ${n("LIMITADA", lim ? dur((d.lim_power_s || 0) + (d.lim_term_s || 0)) : "não", lim, lim ? "morno" : "")}
    </div>
    <canvas class="ses-graf" id="cSes"></canvas>
    <div class="ses-leg"><span><i style="background:#5ee39b"></i>FPS</span><span><i style="background:#f08724"></i>GPU °C</span><span><i style="background:#4c96ff"></i>CPU °C</span><span>${d.pontos.length ? "" : "gráfico apagado (mais de 90 dias)"}</span></div>
    ${comparar(d)}`;
  $("sesDet").scrollTop = rolagem;
  desenharSessao($("cSes"), d.pontos);
  if (!silencioso) $("sesDet").scrollTop = 0;
}

/* gráfico da sessão inteira: FPS (área verde, escala à esquerda) e temperaturas (linhas, 25–100 °C) */
function desenharSessao(canvas, pts) {
  const dpr = window.devicePixelRatio || 1, w = canvas.clientWidth, ht = canvas.clientHeight;
  if (!w || !ht) return;
  canvas.width = Math.round(w * dpr); canvas.height = Math.round(ht * dpr);
  const c = canvas.getContext("2d");
  c.setTransform(dpr, 0, 0, dpr, 0, 0);
  c.font = "10px 'Share Tech Mono', monospace";
  if (pts.length < 2) { c.fillStyle = "rgba(244,232,220,.3)"; c.textAlign = "center"; c.fillText("sem pontos ainda", w / 2, ht / 2); return; }
  const padL = 30, padR = 30, padT = 6, padB = 16, W = w - padL - padR, H = ht - padT - padB;
  const t0 = pts[0][0], t1 = pts[pts.length - 1][0], span = Math.max(1, t1 - t0);
  const x = (t) => padL + ((t - t0) / span) * W;
  const fpsVals = pts.map((p) => p[1]).filter((v) => v != null);
  const top = Math.max(60, Math.ceil((Math.max(0, ...fpsVals) * 1.1) / 30) * 30);
  const yF = (v) => padT + H * (1 - Math.min(v, top) / top);
  const yT = (v) => padT + H * (1 - (Math.min(Math.max(v, G_MIN), G_MAX) - G_MIN) / (G_MAX - G_MIN));
  // grade e escalas
  c.strokeStyle = "rgba(240,135,36,.12)"; c.lineWidth = 1; c.fillStyle = "rgba(244,232,220,.4)";
  c.textBaseline = "middle";
  for (const ref of [30, 60, 120, 144, 240].filter((r) => r < top)) {
    const yy = Math.round(yF(ref)) + 0.5; c.beginPath(); c.moveTo(padL, yy); c.lineTo(w - padR, yy); c.stroke();
    c.textAlign = "right"; c.fillText(ref, padL - 4, yy);
  }
  c.textAlign = "left";
  for (const t of [40, 60, 80]) c.fillText(t + "°", w - padR + 4, yT(t));
  // eixo do tempo: minutos desde o começo
  c.textAlign = "center"; c.textBaseline = "top";
  const passo = [60, 300, 600, 900, 1800, 3600, 7200].find((s) => span / s <= 8) || 14400;
  for (let s = passo; s < span; s += passo) {
    const xx = Math.round(x(t0 + s)) + 0.5;
    c.beginPath(); c.moveTo(xx, padT); c.lineTo(xx, padT + H); c.stroke();
    c.fillText(s >= 3600 ? `${(s / 3600).toFixed(s % 3600 ? 1 : 0)}h` : `${s / 60}m`, xx, padT + H + 3);
  }
  // linhas (quebram onde não há dado ou o tempo pula mais de 30 s)
  const linha = (idx, y, cor, larg, area) => {
    let seg = [];
    const fecha = () => {
      if (seg.length > 1) {
        if (area) {
          c.beginPath(); c.moveTo(seg[0][0], padT + H); seg.forEach(([a, b]) => c.lineTo(a, b)); c.lineTo(seg[seg.length - 1][0], padT + H); c.closePath();
          const gr = c.createLinearGradient(0, padT, 0, padT + H); gr.addColorStop(0, "rgba(94,227,155,.28)"); gr.addColorStop(1, "rgba(94,227,155,.02)");
          c.fillStyle = gr; c.fill();
        }
        c.beginPath(); seg.forEach(([a, b], i) => (i ? c.lineTo(a, b) : c.moveTo(a, b))); c.strokeStyle = cor; c.lineWidth = larg; c.stroke();
      }
      seg = [];
    };
    pts.forEach((p, i) => {
      if (p[idx] == null || (i && p[0] - pts[i - 1][0] > 30)) fecha();
      if (p[idx] != null) seg.push([x(p[0]), y(p[idx])]);
    });
    fecha();
  };
  linha(1, yF, "#5ee39b", 1.6, true);
  linha(3, yT, "#f08724", 1.6);
  linha(4, yT, "#4c96ff", 1.3);
}

$("sesLista").addEventListener("click", (e) => { const li = e.target.closest("li[data-id]"); if (li) abrirSessao(+li.dataset.id); });

/* "não é jogo": o programa some do histórico e não conta mais; dá para voltar atrás na lista ao lado */
$("telaSessoes").addEventListener("click", async (e) => {
  const mes = e.target.closest("[data-mes]"), outra = e.target.closest(".ses-comp [data-id]"), ren = e.target.closest("[data-renomear]");
  if (mes) { sesMes = mes.dataset.mes; sesSel = null; return puxarSessoes(); }
  if (outra) return abrirSessao(+outra.dataset.id);
  if (ren) {
    const nome = await perguntar("NOME DO JOGO", `Programa: <b>${esc(ren.dataset.renomear)}</b><br>Deixe vazio para voltar ao nome automático.`, { valor: ren.dataset.nome });
    if (nome != null) { await controle("renomear", { app: ren.dataset.renomear, nome }); puxarSessoes(); }
    return;
  }
  const nao = e.target.closest("[data-naojogo]"), sim = e.target.closest("[data-ejogo]");
  if (nao && await confirmar(`<b>${esc(nao.dataset.naojogo)}</b> não é um jogo?<br>As sessões dele somem do histórico e ele não conta mais.<br>Dá para desfazer na lista "Não são jogos".`, "NÃO É JOGO")) {
    await controle("nao_e_jogo", nao.dataset.naojogo); puxarSessoes();
  } else if (sim) { await controle("e_jogo", sim.dataset.ejogo); puxarSessoes(); }
});

/* ---------------------------------------------------------- telas */
/* As telas ficam lado a lado num contêiner com scroll-snap: desliza com o dedo ou toca na aba. */
const telas = $("telas");
let telaAtual = 0;
function irTela(i, suave = true) {
  const alvo = i * telas.clientWidth;
  if (i !== telaAtual) mudouTela(i);
  telas.scrollTo({ left: alvo, behavior: suave ? "smooth" : "auto" });
  // garantia: se a animação não terminar (aba em segundo plano, economia de energia), pula direto
  if (suave) setTimeout(() => { if (Math.abs(telas.scrollLeft - alvo) > 2) telas.scrollLeft = alvo; }, 700);
}
function mudouTela(i) {
  telaAtual = i;
  document.querySelectorAll("#abas [data-ir]").forEach((b) => b.setAttribute("aria-current", String(+b.dataset.ir === i)));
  if (i === 1) { puxarSessoes(); sesTimer = sesTimer || setInterval(puxarSessoes, 10000); }
  else { clearInterval(sesTimer); sesTimer = null; }
}
$("abas").addEventListener("click", (e) => { const b = e.target.closest("[data-ir]"); if (b) irTela(+b.dataset.ir); });
telas.addEventListener("scroll", () => {
  const i = Math.round(telas.scrollLeft / Math.max(1, telas.clientWidth));
  if (i !== telaAtual) mudouTela(i);
}, { passive: true });
addEventListener("resize", () => {
  irTela(telaAtual, false);
  if (telaAtual === 1 && sesSel != null) abrirSessao(sesSel, true);
});

/* ---------------------------------------------------------- modo ocioso */
/* Sem jogo há 2 min, a tela Jogo vira relógio + resumo do PC + servidor + última sessão.
   Um jogo na tela volta ao painel completo (e para a tela Jogo). */
const OCIOSO_MS = 2 * 60 * 1000;
let ultimoJogo = Date.now(), ocioso = false, completoAte = 0, ultimaPuxada = 0, forcado = false, tinhaJogo = false, ultimoStats = null;
const MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];
const DIAS = ["domingo", "segunda", "terça", "quarta", "quinta", "sexta", "sábado"];

function verOcioso(s) {
  const agora = Date.now(), temJogo = !!(s.fps && s.fps.fps != null);
  if (temJogo) ultimoJogo = agora;
  if (temJogo && !tinhaJogo) forcado = false;   // um jogo novo sempre traz o painel completo
  if (s.fps) tinhaJogo = temJogo;
  const deve = forcado || (agora - ultimoJogo > OCIOSO_MS && agora > completoAte);
  if (deve !== ocioso) {
    ocioso = deve;
    $("ocioso").hidden = !deve;
    $("telaJogo").toggleAttribute("data-ocioso", deve);
    $("relogio").setAttribute("aria-pressed", String(deve));
    if (deve) { ultimaPuxada = 0; if (ultimoStats) renderOcioso(ultimoStats); }
    else {
      if (temJogo) irTela(0);
      requestAnimationFrame(() => { draw($("cGpu"), hist.gpu); draw($("cCpu"), hist.cpu); drawFps($("cFps"), hist.fps); });
    }
  }
  if (ocioso) renderOcioso(s);
}
function painelCompleto() { forcado = false; completoAte = Date.now() + 10 * 60 * 1000; ultimoJogo = 0; verOcioso({}); }
$("btnCompleto").onclick = painelCompleto;
// a data do topo é o botão do modo ocioso: entra na hora (e sai, se já estiver nele)
$("relogio").onclick = () => {
  if (ocioso) return painelCompleto();
  forcado = true; completoAte = 0; irTela(0); verOcioso(ultimoStats || {});
};

function quando(t) {
  const d = new Date(t * 1000), hoje = new Date(), ontem = new Date(Date.now() - 86400000);
  const hm = d.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
  if (d.toDateString() === hoje.toDateString()) return `hoje ${hm}`;
  if (d.toDateString() === ontem.toDateString()) return `ontem ${hm}`;
  return `${String(d.getDate()).padStart(2, "0")} ${MESES[d.getMonth()]} ${hm}`;
}

function renderOcioso(s) {
  const d = new Date(), g = s.gpu || {}, c = s.cpu || {}, m = s.mem || {};
  $("ocHora").textContent = d.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
  $("ocData").textContent = `${DIAS[d.getDay()]}, ${d.getDate()} de ${MESES[d.getMonth()]}`;
  const cls = (v, lim) => (v == null ? "" : v >= lim.hot ? "quente" : v >= lim.warm ? "morno" : "");
  $("ocPc").innerHTML = [
    `GPU <b class="${cls(g.temp, LIM.gpu)}">${fmt(g.temp)}°</b> ${fmt(g.util)}%`,
    `CPU <b class="${cls(c.temp, LIM.cpu)}">${fmt(c.temp)}°</b> ${fmt(c.util)}%`,
    `RAM <b>${fmt(m.used, 1)}</b>/${fmt(m.total, 0)} GB`,
    `REDE <b>${fmt(s.net?.rx, 1)}</b> Mb/s`,
  ].map((x) => `<span>${x}</span>`).join("");
  servidor(s.g5);
  if (Date.now() - ultimaPuxada > 60000) { ultimaPuxada = Date.now(); ultimaSessao(); }
}

function servidor(g) {
  const el = $("ocG5");
  el.hidden = !g;
  if (!g) return;
  const ct = g.containers || {}, tor = g.torrent || {}, baix = (tor.baixando || []).length;
  const ok = g.online && !(ct.parados || []).length && !g.foraDoAr.length;
  const n = (k, v, un, cl = "") => `<div><span class="k">${k}</span><b class="${cl}">${v}${un ? `<small>${un}</small>` : ""}</b></div>`;
  const tc = g.temp == null ? "" : g.temp >= 80 ? "quente" : g.temp >= 65 ? "morno" : "";
  el.innerHTML = `
    <div class="oc-tit"><span class="jp">サーバー</span>${esc(g.nome || "Servidor")}
      <small class="${ok ? "ok" : "mal"}">${!g.online ? "SEM RESPOSTA" : ok ? "NO AR" : "PROBLEMA"}</small></div>
    ${g.online ? `
    <div class="oc-num">
      ${n("TEMP", fmt(g.temp), "°C", tc)}${n("CPU", fmt(g.cpu), "%")}
      ${n("CONTAINERS", `${fmt(ct.rodando)}/${fmt(ct.total)}`, "", (ct.parados || []).length ? "quente" : "")}
    </div>
    <div class="oc-linha">serviços: ${g.foraDoAr.length ? `<span class="mal">fora: ${esc(g.foraDoAr.join(", "))}</span>` : "<b>todos no ar</b>"}</div>
    ${Object.entries(g.discos || {}).map(([nm, pct]) => `<div class="oc-disco"><span>${esc(nm)}</span><span class="bar"><i style="width:${pct || 0}%;background:${pct >= 90 ? "var(--alert)" : pct >= 75 ? "var(--accent)" : "var(--mint)"}"></i></span><em>${fmt(pct)}%</em></div>`).join("")}
    <div class="oc-linha">torrent: ${baix ? `<b>${baix} baixando</b> · ↓ ${fmt((tor.down_kbs || 0) / 1024, 1)} MB/s` : "nada baixando"}${tor.tl ? ` · ${fmt(tor.tl.semeando)} semeando` : ""}</div>`
    : `<p class="oc-vazio">O portal do servidor não responde há ${g.idade != null ? dur(g.idade) : "algum tempo"}.</p>`}`;
}

async function ultimaSessao() {
  let L;
  try { L = await (await fetch("/api/sessoes", { cache: "no-store" })).json(); } catch (e) { return; }
  const x = (L.sessoes || []).find((v) => !v.aoVivo);
  const el = $("ocUltima");
  if (!x) { el.innerHTML = `<div class="oc-tit"><span class="jp">前回</span>Última sessão</div><p class="oc-vazio">Nenhuma sessão de jogo ainda.</p>`; el.dataset.id = ""; return; }
  el.dataset.id = x.id;
  const cl = (v, lim) => (v == null ? "" : v >= lim.hot ? "quente" : v >= lim.warm ? "morno" : "");
  const n = (k, v, un, c = "") => `<div><span class="k">${k}</span><b class="${c}">${v}${un ? `<small>${un}</small>` : ""}</b></div>`;
  el.innerHTML = `
    <div class="oc-tit"><span class="jp">前回</span>Última sessão</div>
    <div class="oc-jogo">${esc(x.nome)}</div>
    <div class="oc-linha">${quando(x.inicio)} · ${dur(x.dur)}</div>
    <div class="oc-num">
      ${n("FPS MÉDIO", fmt(x.fps_med))}${n("1% LOW", fmt(x.fps_low1))}${n("GPU MÁX", fmt(x.gpu_tmax), "°", cl(x.gpu_tmax, LIM.gpu))}
      ${n("CPU MÁX", fmt(x.cpu_tmax), "°", cl(x.cpu_tmax, LIM.cpu))}${n("ENERGIA", x.wh != null ? (x.wh / 1000).toFixed(2).replace(".", ",") : "--", "kWh")}${x.custo != null ? n("CUSTO", reais(x.custo)) : ""}
    </div>
    <div class="oc-linha">toque para ver a sessão</div>`;
}
$("ocUltima").addEventListener("click", () => { const id = +$("ocUltima").dataset.id; if (!id) return; sesSel = id; irTela(1); });

/* ---------------------------------------------------------- controles e mídia */
const ICO = {
  prev: '<svg viewBox="0 0 24 24"><path d="M6 5h2.2v14H6zM20 5v14L9.5 12z"/></svg>',
  next: '<svg viewBox="0 0 24 24"><path d="M15.8 5H18v14h-2.2zM4 5l10.5 7L4 19z"/></svg>',
  play: '<svg viewBox="0 0 24 24"><path d="M7 4l13 8-13 8z"/></svg>',
  pause: '<svg viewBox="0 0 24 24"><path d="M6 4h4.2v16H6zM13.8 4H18v16h-4.2z"/></svg>',
};
let ctl = { ligado: false }, midia = null, chaveMidia = "", avisoTimer = null, arrastandoVol = false, arrastandoSom = false;

function avisar(texto, erro) {
  const el = $("avisoRapido");
  el.textContent = texto; el.classList.toggle("erro", !!erro); el.hidden = false;
  clearTimeout(avisoTimer); avisoTimer = setTimeout(() => (el.hidden = true), erro ? 4500 : 2500);
}

/* campo de texto na tela inteira; devolve o texto, ou null se cancelar */
let responderTexto = null;
function perguntar(titulo, html, { valor = "", pin = false } = {}) {
  if (responderTexto) responderTexto(null);
  const c = $("pergCampo");
  $("pergTitulo").textContent = titulo; $("pergTexto").innerHTML = html;
  c.type = pin ? "password" : "text"; c.inputMode = pin ? "numeric" : "text"; c.maxLength = pin ? 8 : 80; c.value = valor;
  $("pergunta").hidden = false; c.focus(); c.select();
  return new Promise((ok) => (responderTexto = ok));
}
function respostaTexto(v) { $("pergunta").hidden = true; const r = responderTexto; responderTexto = null; if (r) r(v); }
$("pergunta").onsubmit = (e) => { e.preventDefault(); respostaTexto($("pergCampo").value); };
$("pergNao").onclick = () => respostaTexto(null);

/* PIN: criado no próprio PC; os outros aparelhos digitam uma vez e guardam */
function pinRender(p) {
  $("ctlPin").hidden = !p.local;
  $("btnPin").textContent = p.existe ? "TROCAR PIN" : "CRIAR PIN";
  $("btnPinTirar").hidden = !p.existe;
  $("ctlInfo").textContent = !ctl.ligado ? "desligados" : p.existe ? "protegidos por PIN" : "sem PIN: qualquer aparelho da rede pode usar" + (p.local ? "" : " (crie o PIN no PC)");
}
$("btnPin").onclick = async () => {
  const p = await perguntar("PIN DOS CONTROLES", "De 4 a 8 números.<br>Os outros aparelhos pedem o PIN uma vez; este PC não pede.", { pin: true });
  if (p != null) controle("criar_pin", p);
};
$("btnPinTirar").onclick = async () => {
  if (await confirmar("Remover o PIN?<br>Qualquer aparelho da sua rede vai poder usar os controles.", "REMOVER")) controle("remover_pin");
};

async function controle(acao, valor) {
  try {
    const r = await fetch("/api/controle", {
      method: "POST", headers: { "Content-Type": "application/json", "X-PC-Monitor": "1", "X-PC-Monitor-Pin": localStorage.getItem("pin") || "" },
      body: JSON.stringify({ acao, valor }),
    });
    const d = await r.json().catch(() => ({ ok: false, msg: `erro ${r.status}` }));
    if (d.pin) {
      const tinha = localStorage.getItem("pin");
      localStorage.removeItem("pin");
      if (responderTexto) return;        // já está perguntando (ex.: vários toques seguidos)
      const p = await perguntar("PIN DOS CONTROLES", tinha ? "PIN errado. Tente de novo." : "Digite o PIN criado no PC.<br>Este aparelho guarda para as próximas vezes.", { pin: true });
      if (!p) return;
      localStorage.setItem("pin", p.replace(/[^0-9]/g, ""));
      return controle(acao, valor);
    }
    if (!d.ok) avisar(d.msg || "não deu certo", true);
    else if (d.msg && d.msg !== "ok") avisar(d.msg);
    setTimeout(tickJa, 350);
  } catch (e) { avisar("sem conexão com o PC", true); }
}
// atualiza logo depois de um comando, sem esperar o próximo segundo
async function tickJa() { try { const s = await (await fetch("/api/stats", { cache: "no-store" })).json(); if (s.ts) render(s); } catch (e) { /* o tick normal cuida */ } }

const mmss = (s) => { s = Math.max(0, Math.round(s || 0)); const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), ss = String(s % 60).padStart(2, "0"); return h ? `${h}:${String(m).padStart(2, "0")}:${ss}` : `${m}:${ss}`; };

function htmlMidia(m, compacto) {
  const tit = `<span class="k">TOCANDO AGORA <i>再生中</i></span>`;
  if (!m || !m.fonte) return tit + `<p class="midia-vazio">Nada tocando agora.<br>Spotify, YouTube, Netflix, Jellyfin e outros players aparecem aqui quando estão tocando.</p>`;
  const jf = m.fonte === "jellyfin";
  const fonte = jf ? `<b>Jellyfin</b> · ${esc(m.noPc ? "este PC" : m.aparelho || "outro aparelho")}` : `<b>${esc(m.app || "Windows")}</b> · este PC`;
  const sub = jf ? [m.serie, m.episodio].filter(Boolean).join(" · ") || (m.ano || "") : m.artista || "";
  const ok = ctl.ligado && m.controlavel;
  const dis = (cond) => (ok && cond !== false ? "" : "disabled");
  const busca = jf || m.podeBuscar;
  const temLeg = jf && (m.legendas || []).length;
  const prog = m.dur > 0 ? `<div class="midia-prog"><span data-pos>${mmss(m.pos)}</span><span class="bar" data-seek title="toque para pular"><i style="width:${Math.min(100, (m.pos / m.dur) * 100)}%"></i></span><span>${mmss(m.dur)}</span></div>` : "";
  return `${compacto ? "" : tit}
    <div class="midia-topo">
      ${jf && m.imagem ? `<img class="midia-capa" src="${m.imagem}" alt="">` : ""}
      <div class="midia-info">
        <span class="midia-fonte">${fonte}</span>
        <span class="midia-tit">${esc(m.titulo || "")}</span>
        ${sub ? `<span class="midia-sub">${esc(sub)}</span>` : ""}
      </div>
    </div>
    ${prog}
    <div class="midia-botoes">
      <button class="btn-ico" type="button" data-acao="prev" ${dis(jf || m.podeAnt)} aria-label="anterior">${ICO.prev}</button>
      ${compacto ? "" : `<button class="btn-ico txt" type="button" data-acao="seek" data-valor="-10" ${dis(busca)}>−10</button>`}
      <button class="btn-ico play" type="button" data-acao="toggle" ${dis(jf || m.podePausar)} aria-label="${m.tocando ? "pausar" : "tocar"}">${m.tocando ? ICO.pause : ICO.play}</button>
      ${compacto ? "" : `<button class="btn-ico txt" type="button" data-acao="seek" data-valor="30" ${dis(busca)}>+30</button>`}
      <button class="btn-ico" type="button" data-acao="next" ${dis(jf || m.podeProx)} aria-label="próxima">${ICO.next}</button>
      ${temLeg && !compacto ? `<button class="btn-ico txt" type="button" data-acao="legenda" aria-pressed="${m.legenda >= 0}" ${dis(true)} title="escolher a legenda" aria-haspopup="dialog">CC</button>` : ""}
    </div>
    ${!m.controlavel ? `<p class="midia-ro">só informação: esse aparelho não aceita controle remoto</p>` : !ctl.ligado ? `<p class="midia-ro">controles desligados</p>` : ""}`;
}

function atualizarProgresso(el, m) {
  const i = el.querySelector("[data-seek] i"), p = el.querySelector("[data-pos]");
  if (i && m && m.dur > 0) i.style.width = Math.min(100, (m.pos / m.dur) * 100) + "%";
  if (p && m) p.textContent = mmss(m.pos);
}

function ctlRender(s) {
  ctl = s.controles || { ligado: false };
  midia = s.midia;
  const m = midia && midia.fonte ? midia : null;
  // cartão de mídia: só redesenha quando algo além do tempo muda (os botões não piscam)
  const chave = JSON.stringify([ctl.ligado, m && [m.fonte, m.titulo, m.serie, m.episodio, m.artista, m.app, m.tocando, m.controlavel, m.legenda, m.legendas, m.imagem, m.aparelho, !!m.dur]]);
  if (chave !== chaveMidia) {
    chaveMidia = chave;
    $("ctlMidia").innerHTML = htmlMidia(m, false);
    $("ocMidia").innerHTML = m ? htmlMidia(m, true) : "";
  } else {
    atualizarProgresso($("ctlMidia"), m); atualizarProgresso($("ocMidia"), m);
  }
  $("ocMidia").hidden = !m;
  if (!$("escolhaLeg").hidden) legendasRender();

  $("telaControles").toggleAttribute("data-off", !ctl.ligado);
  $("ctlOff").hidden = !!ctl.ligado;
  const vol = midia ? midia.volume : null;
  $("volNum").textContent = vol == null ? "--" : vol;
  $("volNum").classList.toggle("mudo", !!(midia && midia.mudo));
  $("btnMudo").setAttribute("aria-pressed", String(!!(midia && midia.mudo)));
  if (!arrastandoVol && vol != null) $("volBarra").value = vol;

  const som = ctl.som, temSom = !!som && som.volume != null;
  $("somNome").textContent = !som ? "nenhum jogo aberto" : temSom ? som.nome || som.app : (som.nome || som.app) + ": ainda sem som";
  $("somNum").textContent = temSom ? som.volume : "--";
  $("somNum").classList.toggle("mudo", temSom && som.mudo);
  $("btnMudoJogo").setAttribute("aria-pressed", String(temSom && som.mudo));
  $("ctlSom").querySelectorAll("button,input").forEach((e) => (e.disabled = !temSom));
  if (!arrastandoSom && temSom) $("somBarra").value = som.volume;

  const en = ctl.energia || {};
  $("nomeDesempenho").textContent = en.desempenho || "não encontrado";
  $("nomeEquilibrado").textContent = en.equilibrado || "não encontrado";
  $("btnDesempenho").disabled = !en.desempenho; $("btnEquilibrado").disabled = !en.equilibrado;
  $("btnDesempenho").setAttribute("aria-pressed", String(en.ativo === "desempenho"));
  $("btnEquilibrado").setAttribute("aria-pressed", String(en.ativo === "equilibrado"));

  const v = ctl.ventoinhas || { modo: "bios", lista: [] };
  $("btnVentPadrao").setAttribute("aria-pressed", String(v.modo !== "maximo"));
  $("btnVentMax").setAttribute("aria-pressed", String(v.modo === "maximo"));
  $("ventPadraoTxt").textContent = v.modo === "bios" ? "curva da placa" : "curva do painel";
  const nums = (v.lista || []).filter((f) => f.alvo != null).map((f) => `${f.nome.replace(/^Fan #/, "#")} ${Math.round(f.alvo)}%`);
  $("ventInfo").textContent = v.erro ? "erro: " + v.erro : nums.length ? nums.join(" · ") : v.modo === "bios" ? "a placa-mãe controla" : "assumindo…";
  $("ventInfo").classList.toggle("erro", !!v.erro);

  const j = ctl.jogo;
  $("btnFecharJogo").disabled = !j;
  $("fecharNome").textContent = j ? j.app : "nenhum jogo na tela";
  $("btnFecharJogo").dataset.pid = j ? j.pid : "";
  $("btnFecharJogo").dataset.app = j ? j.app : "";
  pinRender(s.pin || { existe: false, local: false });
}

// um só ouvinte para todos os botões com data-acao (tela Controles e modo ocioso)
document.addEventListener("click", (e) => {
  const seek = e.target.closest("[data-seek]");
  if (seek && midia && midia.dur > 0 && ctl.ligado && midia.controlavel && (midia.fonte === "jellyfin" || midia.podeBuscar)) {
    const r = seek.getBoundingClientRect(), alvo = ((e.clientX - r.left) / r.width) * midia.dur;
    return controle("seek", Math.round(alvo - midia.pos));
  }
  const b = e.target.closest("[data-acao]");
  if (!b || b.disabled) return;
  const a = b.dataset.acao;
  if (a === "volume") {
    const atual = midia && midia.volume != null ? midia.volume : +$("volBarra").value;
    return controle("volume", Math.max(0, Math.min(100, atual + +b.dataset.passo)));
  }
  if (a === "volume_jogo") return volumeJogo((ctl.som ? ctl.som.volume : 0) + +b.dataset.passo);
  if (a === "mudo_jogo") return ctl.som && controle(a, ctl.som.pid);
  if (a === "legenda") return abrirLegendas();
  if (a === "clipe") avisar("salvando o clipe…");
  controle(a, b.dataset.valor);
});
$("volBarra").addEventListener("pointerdown", () => (arrastandoVol = true));
$("volBarra").addEventListener("change", () => { arrastandoVol = false; controle("volume", +$("volBarra").value); });

function volumeJogo(v) { if (ctl.som) controle("volume_jogo", { pid: ctl.som.pid, volume: Math.max(0, Math.min(100, v)) }); }
$("somBarra").addEventListener("pointerdown", () => (arrastandoSom = true));
$("somBarra").addEventListener("change", () => { arrastandoSom = false; volumeJogo(+$("somBarra").value); });

/* escolha da legenda (Jellyfin): a lista some se o episódio mudar, para não trocar a do seguinte */
let legDe = null, legHtml = "";
const legChave = (m) => (m && m.fonte === "jellyfin" ? [m.sessao, m.serie, m.episodio, m.titulo].join("|") : null);
function abrirLegendas() {
  legDe = legChave(midia); legHtml = "";
  if (!legDe) return;
  $("escolhaLeg").hidden = false;
  legendasRender();
}
function legendasRender() {
  if (legChave(midia) !== legDe || !ctl.ligado || !midia.controlavel) { $("escolhaLeg").hidden = true; return; }
  const html = [{ index: -1, nome: "Sem legenda" }, ...(midia.legendas || [])]
    .map((l) => `<button type="button" data-leg="${l.index}" aria-pressed="${l.index === -1 ? midia.legenda < 0 : l.index === midia.legenda}">${esc(l.nome)}</button>`).join("");
  if (html !== legHtml) $("legLista").innerHTML = legHtml = html;   // só redesenha se mudou: não perde o toque nem a rolagem
}
$("escolhaLeg").onclick = (e) => {
  const b = e.target.closest("[data-leg]");
  if (b) controle("legenda", +b.dataset.leg);
  if (b || e.target === $("escolhaLeg") || e.target.closest("#legFechar")) $("escolhaLeg").hidden = true;
};

/* pergunta na tela inteira; devolve true ou false */
let responder = null;
function confirmar(html, sim) {
  $("confTexto").innerHTML = html; $("confSim").textContent = sim; $("confirma").hidden = false;
  if (responder) responder(false);
  return new Promise((ok) => (responder = ok));
}
function resposta(v) { $("confirma").hidden = true; if (responder) responder(v); responder = null; }
$("confNao").onclick = () => resposta(false);
$("confSim").onclick = () => resposta(true);

/* fechar o jogo pede confirmação */
$("btnFecharJogo").onclick = async (e) => {
  e.stopPropagation();
  const b = $("btnFecharJogo");
  const pid = +b.dataset.pid;
  if (await confirmar(`Fechar <b>${esc(b.dataset.app)}</b> à força?<br>O que não foi salvo no jogo será perdido.`, "FECHAR")) controle("fechar_jogo", pid);
};
