/* WLAN-Tracking Demo — frontend.
 *
 * Connects to /ws, renders three things:
 *   1. Per-AP RSSI heatmaps (the "RF-Karte")
 *   2. Cell-distinctness heatmap
 *   3. Live inference probability heatmap
 *
 * Plus a clickable training grid on the left rail.
 */

const conn = document.getElementById("conn");
const connText = document.getElementById("conn-text");
const cellGridEl = document.getElementById("cell-grid");
const apGridEl = document.getElementById("ap-grid");
const apEmptyEl = document.getElementById("ap-empty");

const statActive = document.getElementById("stat-active");
const statLive = document.getElementById("stat-live");
const statBssidsTotal = document.getElementById("stat-bssids-total");
const statBssidsStable = document.getElementById("stat-bssids-stable");
const statBest = document.getElementById("stat-best");

const rowsInput = document.getElementById("rows");
const colsInput = document.getElementById("cols");
const applyShapeBtn = document.getElementById("apply-shape");
const resetBtn = document.getElementById("btn-reset");

let lastSnapshot = null;

// ---------------------------------------------------------------- HTTP helpers

async function api(path, body) {
  const opts = body
    ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }
    : { method: "POST" };
  try {
    const r = await fetch(path, opts);
    return await r.json();
  } catch (e) {
    console.error("api err", path, e);
    return null;
  }
}

async function setActiveCell(cellId) {
  await api("/api/active-cell", { cell_id: cellId });
}

async function reshape(rows, cols) {
  await api("/api/reshape", { rows, cols });
}

async function resetAll() {
  if (!confirm("Wirklich alle gesammelten Scans löschen?")) return;
  await api("/api/reset");
}

// ---------------------------------------------------------------- cell grid

function buildCellGrid(rows, cols, status) {
  cellGridEl.style.gridTemplateColumns = `repeat(${cols}, 1fr)`;
  cellGridEl.innerHTML = "";
  const byId = new Map((status.cells || []).map((c) => [c.cell_id, c]));
  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < cols; c++) {
      const cid = `${r}-${c}`;
      const info = byId.get(cid);
      const el = document.createElement("div");
      el.className = "cell";
      if (info && info.n_scans > 0) el.classList.add("trained");
      if (status.active_cell === cid) el.classList.add("active");
      el.dataset.cell = cid;
      el.innerHTML = `
        <div class="label">${info ? info.label : `R${r + 1} P${c + 1}`}</div>
        <div class="count">${info ? info.n_scans : 0}</div>
      `;
      el.addEventListener("click", () => {
        if (status.active_cell === cid) setActiveCell(null);
        else setActiveCell(cid);
      });
      cellGridEl.appendChild(el);
    }
  }
}

// ---------------------------------------------------------------- big plots

const heatmapBaseLayout = (title) => ({
  paper_bgcolor: "rgba(0,0,0,0)",
  plot_bgcolor: "rgba(0,0,0,0)",
  font: { color: "#e6edf6", family: "Inter, -apple-system, sans-serif", size: 11 },
  margin: { l: 28, r: 16, t: 6, b: 24 },
  xaxis: { showgrid: false, zeroline: false, ticks: "", tickfont: { size: 10 } },
  yaxis: { showgrid: false, zeroline: false, ticks: "", tickfont: { size: 10 }, autorange: "reversed" },
});

function xyLabels(rows, cols) {
  const xs = Array.from({ length: cols }, (_, i) => `P${i + 1}`);
  const ys = Array.from({ length: rows }, (_, i) => `R${i + 1}`);
  return { xs, ys };
}

function renderInference(snap) {
  const status = snap.status;
  const grid = snap.inference.grid;
  const { xs, ys } = xyLabels(status.rows, status.cols);
  const best = snap.inference.best_cell;
  const annots = [];
  for (let r = 0; r < status.rows; r++) {
    for (let c = 0; c < status.cols; c++) {
      const p = grid[r][c];
      annots.push({
        x: c,
        y: r,
        text:
          p >= 0.005
            ? `<b>${Math.round(p * 100)}%</b>`
            : `<span style="opacity:0.4">·</span>`,
        showarrow: false,
        font: {
          size: 12,
          color: best === `${r}-${c}` ? "#0b0f17" : "#e6edf6",
        },
      });
    }
  }
  const data = [
    {
      type: "heatmap",
      z: grid,
      x: xs,
      y: ys,
      zmin: 0,
      zmax: Math.max(0.05, Math.max(...grid.flat())),
      colorscale: [
        [0, "#0e1620"],
        [0.2, "#1b2a3f"],
        [0.5, "#7a3e9d"],
        [0.8, "#ff7ab6"],
        [1, "#ffd2e3"],
      ],
      showscale: false,
      hovertemplate: "%{y} · %{x}<br>P = %{z:.3f}<extra></extra>",
    },
  ];
  Plotly.react(
    "plot-inference",
    data,
    { ...heatmapBaseLayout(), annotations: annots },
    { displayModeBar: false, responsive: true }
  );
}

function renderDistinct(snap) {
  const status = snap.status;
  const grid = snap.distinctness;
  const { xs, ys } = xyLabels(status.rows, status.cols);
  // Determine zmax dynamically.
  const flat = grid.flat().filter((v) => v !== null);
  const zmax = flat.length ? Math.max(...flat) : 1;
  const annots = [];
  for (let r = 0; r < status.rows; r++) {
    for (let c = 0; c < status.cols; c++) {
      const v = grid[r][c];
      annots.push({
        x: c,
        y: r,
        text: v == null ? `<span style="opacity:0.4">·</span>` : v.toFixed(1),
        showarrow: false,
        font: { size: 11, color: "#e6edf6" },
      });
    }
  }
  const data = [
    {
      type: "heatmap",
      z: grid,
      x: xs,
      y: ys,
      zmin: 0,
      zmax: Math.max(1, zmax),
      colorscale: [
        [0, "#0e1620"],
        [0.3, "#1b3a4e"],
        [0.7, "#3aa2b8"],
        [1, "#a6f0d8"],
      ],
      showscale: false,
      hovertemplate: "%{y} · %{x}<br>Eindeutigkeit %{z:.2f}<extra></extra>",
    },
  ];
  Plotly.react(
    "plot-distinct",
    data,
    { ...heatmapBaseLayout(), annotations: annots },
    { displayModeBar: false, responsive: true }
  );
}

// ---------------------------------------------------------------- AP cards

const apLayout = () => ({
  paper_bgcolor: "rgba(0,0,0,0)",
  plot_bgcolor: "rgba(0,0,0,0)",
  font: { color: "#8794a8", family: "Inter, sans-serif", size: 9 },
  margin: { l: 22, r: 6, t: 4, b: 18 },
  xaxis: { showgrid: false, zeroline: false, ticks: "", tickfont: { size: 9 } },
  yaxis: {
    showgrid: false,
    zeroline: false,
    ticks: "",
    tickfont: { size: 9 },
    autorange: "reversed",
  },
});

function shortBssid(b) {
  return b.length > 8 ? b.slice(-8) : b;
}

function renderApCards(snap) {
  const heatmaps = snap.heatmaps || [];
  const status = snap.status;
  const { xs, ys } = xyLabels(status.rows, status.cols);
  if (!heatmaps.length) {
    apEmptyEl.classList.remove("hidden");
    apGridEl.innerHTML = "";
    return;
  }
  apEmptyEl.classList.add("hidden");

  const existing = new Map();
  for (const c of apGridEl.children) existing.set(c.dataset.bssid, c);
  const keep = new Set();

  for (const h of heatmaps.slice(0, 18)) {
    keep.add(h.bssid);
    let card = existing.get(h.bssid);
    let plotEl;
    if (!card) {
      card = document.createElement("div");
      card.className = "ap-card";
      card.dataset.bssid = h.bssid;
      card.innerHTML = `
        <div class="ap-meta">
          <span class="ap-ssid" title="${h.bssid}">${h.ssid || "(hidden)"}</span>
          <span><span class="muted">max</span> ${h.rssi_max.toFixed(0)} dBm</span>
        </div>
        <div class="ap-plot"></div>
      `;
      apGridEl.appendChild(card);
      plotEl = card.querySelector(".ap-plot");
    } else {
      card.querySelector(".ap-ssid").textContent = h.ssid || "(hidden)";
      card.querySelector(".ap-ssid").title = h.bssid;
      card.querySelector(".ap-meta span:last-child").innerHTML = `<span class="muted">max</span> ${h.rssi_max.toFixed(0)} dBm`;
      plotEl = card.querySelector(".ap-plot");
    }
    // Build z-grid; nulls remain null for transparent cells.
    Plotly.react(
      plotEl,
      [
        {
          type: "heatmap",
          z: h.grid,
          x: xs,
          y: ys,
          zmin: -90,
          zmax: -30,
          colorscale: [
            [0, "#0e1620"],
            [0.2, "#1d3955"],
            [0.45, "#5cc8ff"],
            [0.7, "#ffd34a"],
            [1, "#ff5e5e"],
          ],
          showscale: false,
          hovertemplate:
            "%{y} · %{x}<br>RSSI %{z:.0f} dBm<br>" +
            `BSSID ${h.bssid}<extra></extra>`,
        },
      ],
      apLayout(),
      { displayModeBar: false, responsive: true }
    );
  }

  // Remove cards that are no longer in the snapshot.
  for (const [bssid, el] of existing.entries()) {
    if (!keep.has(bssid)) el.remove();
  }
}

// ---------------------------------------------------------------- snapshot

function applySnapshot(snap) {
  lastSnapshot = snap;
  const status = snap.status;

  buildCellGrid(status.rows, status.cols, status);

  statActive.textContent = status.active_cell
    ? cellLabel(status.active_cell, status)
    : "—";
  statLive.textContent = status.live_buffer;
  statBssidsTotal.textContent = status.n_bssids_seen;
  statBssidsStable.textContent = status.n_bssids_stable;
  statBest.textContent = snap.inference.best_cell
    ? cellLabel(snap.inference.best_cell, status)
    : "—";

  rowsInput.value = status.rows;
  colsInput.value = status.cols;

  renderInference(snap);
  renderDistinct(snap);
  renderApCards(snap);
}

function cellLabel(cellId, status) {
  const c = (status.cells || []).find((c) => c.cell_id === cellId);
  return c ? c.label : cellId;
}

// ---------------------------------------------------------------- WebSocket

function connect() {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const ws = new WebSocket(`${proto}://${location.host}/ws`);
  ws.addEventListener("open", () => {
    conn.classList.remove("bad");
    conn.classList.add("ok");
    connText.textContent = "verbunden";
  });
  ws.addEventListener("message", (ev) => {
    try {
      applySnapshot(JSON.parse(ev.data));
    } catch (e) {
      console.warn("bad ws frame", e);
    }
  });
  ws.addEventListener("close", () => {
    conn.classList.add("bad");
    conn.classList.remove("ok");
    connText.textContent = "getrennt — neuer Versuch in 1 s";
    setTimeout(connect, 1000);
  });
  ws.addEventListener("error", () => ws.close());
}

// ---------------------------------------------------------------- keyboard

document.addEventListener("keydown", (e) => {
  if (e.target.tagName === "INPUT" || e.target.tagName === "TEXTAREA") return;
  if (e.key === "Escape") {
    setActiveCell(null);
    return;
  }
  if (e.key >= "1" && e.key <= "9") {
    if (!lastSnapshot) return;
    const idx = parseInt(e.key, 10) - 1;
    const cells = lastSnapshot.status.cells || [];
    const target = cells[idx];
    if (target) setActiveCell(target.cell_id);
  }
});

// ---------------------------------------------------------------- buttons

applyShapeBtn.addEventListener("click", () => {
  const r = parseInt(rowsInput.value, 10);
  const c = parseInt(colsInput.value, 10);
  if (r >= 1 && c >= 1) reshape(r, c);
});

resetBtn.addEventListener("click", resetAll);

// boot
connect();
