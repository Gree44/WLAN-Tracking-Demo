/* Sniffer demo — frontend.
 *
 * Connects to /ws/sniffer and renders:
 *   - a sorted device list (strongest RSSI on top)
 *   - a "pinned" detail card with a big bar + sparkline canvas
 *
 * No framework, no Plotly — a single Canvas does the sparkline.
 */

const conn = document.getElementById("conn");
const connText = document.getElementById("conn-text");

const statDevsNow = document.getElementById("stat-devs-now");
const statDevsEver = document.getElementById("stat-devs-ever");
const statFrames = document.getElementById("stat-frames");
const statFps = document.getElementById("stat-fps");
const statUptime = document.getElementById("stat-uptime");

const devlist = document.getElementById("devlist");
const devlistEmpty = document.getElementById("devlist-empty");

const detailEmpty = document.getElementById("detail-empty");
const detail = document.getElementById("detail");
const detailMac = document.getElementById("detail-mac");
const detailBucket = document.getElementById("detail-bucket");
const detailRssi = document.getElementById("detail-rssi");
const detailDist = document.getElementById("detail-dist");
const detailSsids = document.getElementById("detail-ssids");
const detailFrames = document.getElementById("detail-frames");
const detailFirstSeen = document.getElementById("detail-firstseen");
const bigbarFill = document.getElementById("bigbar-fill");
const spark = document.getElementById("spark");
const sparkCtx = spark.getContext("2d");

const btnCalibrate = document.getElementById("btn-calibrate");
const btnUnpin = document.getElementById("btn-unpin");
const btnReset = document.getElementById("btn-reset");

// Which MAC is currently shown in the detail card. Driven from the server
// snapshot's "pinned" flag — single source of truth.
let pinnedMac = null;
let lastSnapshot = null;

// ---------------------------------------------------------- HTTP helpers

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

// ---------------------------------------------------------- rendering

function rssiToPct(rssi) {
  // Map -90 (empty) … -30 (full) → 0 … 100 %, clamped.
  const x = (rssi + 90) / 60;
  return Math.max(0, Math.min(1, x)) * 100;
}

function fmtMac(mac) {
  return mac.toUpperCase();
}

function fmtAge(s) {
  if (s < 60) return `${s.toFixed(1)} s`;
  const m = s / 60;
  return `${m.toFixed(1)} min`;
}

function fmtUptime(s) {
  if (s < 60) return `${s.toFixed(0)} s`;
  const m = Math.floor(s / 60);
  const sec = Math.floor(s % 60);
  return `${m}:${sec.toString().padStart(2, "0")}`;
}

function bucketLevel(bucket) {
  // For CSS-attribute styling.
  return bucket.replace(/\s+/g, "-");
}

function renderList(snap) {
  const devs = snap.devices;
  if (!devs.length) {
    devlistEmpty.classList.remove("hidden");
    devlist.innerHTML = "";
    return;
  }
  devlistEmpty.classList.add("hidden");

  // Reuse existing rows by MAC to avoid jitter and to preserve hover state.
  const existing = new Map();
  for (const node of devlist.children) {
    existing.set(node.dataset.mac, node);
  }

  const frag = document.createDocumentFragment();
  for (const d of devs) {
    let row = existing.get(d.mac);
    if (!row) {
      row = document.createElement("div");
      row.className = "devrow";
      row.dataset.mac = d.mac;
      row.innerHTML = `
        <div class="mac"></div>
        <div class="ssid"></div>
        <div class="small-bar"><div></div></div>
        <div class="rssi"></div>
        <div class="age"></div>
      `;
      row.addEventListener("click", () => onRowClick(d.mac));
    }
    row.classList.toggle("pinned", !!d.pinned);
    row.querySelector(".mac").textContent = fmtMac(d.mac);
    row.querySelector(".ssid").textContent = d.ssids.length
      ? d.ssids.join(", ")
      : "—";
    row.querySelector(".small-bar > div").style.width = rssiToPct(d.rssi) + "%";
    row.querySelector(".rssi").textContent = `${d.rssi.toFixed(0)} dBm`;
    const ageEl = row.querySelector(".age");
    ageEl.textContent = `vor ${fmtAge(d.age_s)}`;
    ageEl.classList.toggle("stale", d.age_s > 10);
    frag.appendChild(row);
    existing.delete(d.mac);
  }
  devlist.innerHTML = "";
  devlist.appendChild(frag);
}

function renderDetail(snap) {
  // Find the (single) pinned device from the snapshot. The server is the
  // source of truth — we never keep a UI-side guess.
  const pinned = snap.devices.find(d => d.pinned);
  pinnedMac = pinned ? pinned.mac : null;

  if (!pinned) {
    detailEmpty.style.display = "";
    detail.hidden = true;
    return;
  }
  detailEmpty.style.display = "none";
  detail.hidden = false;

  detailMac.textContent = fmtMac(pinned.mac);
  detailBucket.textContent = pinned.bucket;
  detailBucket.dataset.level = bucketLevel(pinned.bucket);
  detailRssi.textContent = `${pinned.rssi.toFixed(0)} dBm`;
  if (pinned.distance_m !== null && pinned.distance_m !== undefined) {
    detailDist.textContent = `≈ ${pinned.distance_m.toFixed(1)} m`;
    btnCalibrate.textContent = "Neu kalibrieren (1 m)";
  } else {
    detailDist.textContent = "Distanz: nicht kalibriert";
    btnCalibrate.textContent = "Hier kalibrieren (1 m)";
  }

  detailSsids.textContent = pinned.ssids.length ? pinned.ssids.join(", ") : "—";
  detailFrames.textContent = pinned.n_frames;
  detailFirstSeen.textContent = fmtAge(snap.ts - pinned.first_seen) + " her";

  bigbarFill.style.width = rssiToPct(pinned.rssi) + "%";
  drawSparkline(pinned.rssi_recent);
}

function drawSparkline(samples) {
  const w = spark.clientWidth;
  const h = spark.clientHeight;
  // Match the canvas backing store to its CSS size so the line is crisp.
  if (spark.width !== w || spark.height !== h) {
    spark.width = w;
    spark.height = h;
  }
  sparkCtx.clearRect(0, 0, w, h);
  if (samples.length < 2) return;

  const minR = -90, maxR = -30;
  const padL = 4, padR = 4, padT = 6, padB = 6;
  const innerW = w - padL - padR;
  const innerH = h - padT - padB;

  // Grid line at -60 dBm.
  sparkCtx.strokeStyle = "#1f2a3d";
  sparkCtx.lineWidth = 1;
  sparkCtx.beginPath();
  const y60 = padT + (innerH * (maxR - (-60))) / (maxR - minR);
  sparkCtx.moveTo(padL, y60);
  sparkCtx.lineTo(w - padR, y60);
  sparkCtx.stroke();

  // The trace.
  sparkCtx.strokeStyle = "#5cc8ff";
  sparkCtx.lineWidth = 2;
  sparkCtx.beginPath();
  for (let i = 0; i < samples.length; i++) {
    const x = padL + (innerW * i) / Math.max(1, samples.length - 1);
    const r = Math.max(minR, Math.min(maxR, samples[i]));
    const y = padT + (innerH * (maxR - r)) / (maxR - minR);
    if (i === 0) sparkCtx.moveTo(x, y);
    else sparkCtx.lineTo(x, y);
  }
  sparkCtx.stroke();
}

function renderStats(snap) {
  const s = snap.stats;
  statDevsNow.textContent = s.n_devices_now;
  statDevsEver.textContent = s.n_devices_ever;
  statFrames.textContent = s.n_frames_total;
  statFps.textContent = `${s.fps.toFixed(1)} / s`;
  statUptime.textContent = fmtUptime(s.uptime_s);
}

function applySnapshot(snap) {
  lastSnapshot = snap;
  renderStats(snap);
  renderList(snap);
  renderDetail(snap);
}

// ---------------------------------------------------------- actions

async function onRowClick(mac) {
  // Behavior: clicking a row pins THAT mac, unpinning whatever was pinned.
  // The server then decides; we just send the requests.
  if (pinnedMac && pinnedMac !== mac) {
    await api("/api/sniffer/pin", { mac: pinnedMac, pinned: false });
  }
  if (pinnedMac === mac) {
    await api("/api/sniffer/pin", { mac, pinned: false });
  } else {
    await api("/api/sniffer/pin", { mac, pinned: true });
  }
}

btnCalibrate.addEventListener("click", async () => {
  if (!pinnedMac) return;
  await api("/api/sniffer/calibrate", { mac: pinnedMac });
});

btnUnpin.addEventListener("click", async () => {
  if (!pinnedMac) return;
  await api("/api/sniffer/pin", { mac: pinnedMac, pinned: false });
});

btnReset.addEventListener("click", async () => {
  if (!confirm("Wirklich alle Sniffer-Daten löschen?")) return;
  await api("/api/sniffer/reset");
});

// ---------------------------------------------------------- websocket

function setConn(state, label) {
  conn.classList.remove("ok", "bad");
  if (state === "ok") conn.classList.add("ok");
  if (state === "bad") conn.classList.add("bad");
  connText.textContent = label;
}

function connect() {
  const url = (location.protocol === "https:" ? "wss://" : "ws://")
    + location.host + "/ws/sniffer";
  const ws = new WebSocket(url);
  setConn("", "verbinde…");
  ws.addEventListener("open",  () => setConn("ok", "verbunden"));
  ws.addEventListener("close", () => {
    setConn("bad", "getrennt — versuche erneut…");
    setTimeout(connect, 1000);
  });
  ws.addEventListener("error", () => setConn("bad", "Fehler"));
  ws.addEventListener("message", ev => {
    try {
      const snap = JSON.parse(ev.data);
      applySnapshot(snap);
    } catch (e) {
      console.error("bad ws payload", e);
    }
  });
}

// Redraw sparkline on window resize so the canvas stays crisp.
window.addEventListener("resize", () => {
  if (lastSnapshot) {
    const pinned = lastSnapshot.devices.find(d => d.pinned);
    if (pinned) drawSparkline(pinned.rssi_recent);
  }
});

connect();
