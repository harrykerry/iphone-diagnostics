/* iDevice Dashboard - front end. No build step, no dependencies. */

const $ = (sel) => document.querySelector(sel);
const CIRC = 2 * Math.PI * 44;      // r=44 ring circumference

let pollTimer = null;
let appsTimer = null;
let backupTimer = null;
let logSource = null;
let logLines = [];
let appsData = [];

/* ------------------------------------------------------------- helpers */

const esc = (s) =>
  String(s ?? "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

function gb(bytes, digits = 2) {
  if (bytes === null || bytes === undefined) return null;
  return (bytes / 1e9).toFixed(digits) + " GB";
}

/** Status band shared by the meters and the checks list. */
function band(value, goodAt, warnAt) {
  if (value === null || value === undefined) return "unknown";
  if (value >= goodAt) return "ok";
  if (value >= warnAt) return "warn";
  return "bad";
}

const STATUS_VAR = {
  ok: "--status-good",
  warn: "--status-warning",
  bad: "--status-critical",
  unknown: "--baseline",
};

function statusColor(status) {
  return getComputedStyle(document.documentElement)
    .getPropertyValue(STATUS_VAR[status] || "--baseline").trim();
}

/** Key/value rows. `copy` makes the value click-to-copy. */
function kvRows(target, rows) {
  target.innerHTML = rows
    .filter((r) => r.value !== null && r.value !== undefined && r.value !== "")
    .map((r) => {
      const cls = [r.mono ? "mono" : "", r.copy ? "copyable" : ""].join(" ").trim();
      const attr = r.copy ? ` data-copy="${esc(r.value)}" title="Click to copy"` : "";
      return `<div><dt>${esc(r.label)}</dt>` +
             `<dd class="${cls}"${attr}>${esc(r.value)}</dd></div>`;
    })
    .join("");
}

function meter(el, pct, status, big, small) {
  const safe = Math.max(0, Math.min(100, pct ?? 0));
  const dash = (safe / 100) * CIRC;
  const color = statusColor(status);
  el.innerHTML = `
    <svg viewBox="0 0 100 100" role="img" aria-label="${esc(big)} ${esc(small)}">
      <circle class="track-ring" cx="50" cy="50" r="44"></circle>
      <circle class="value-ring" cx="50" cy="50" r="44"
              stroke="${color}"
              stroke-dasharray="${dash} ${CIRC - dash}"></circle>
    </svg>
    <div class="cap"><b>${esc(big)}</b><small>${esc(small)}</small></div>`;
}

/* -------------------------------------------------------------- render */

function renderDevice(d) {
  $("#dev-name").textContent = d.name || d.marketing_name || "iOS device";
  $("#dev-model").textContent = [d.marketing_name, d.ios_version ? "iOS " + d.ios_version : null]
    .filter(Boolean).join(" · ") || "—";

  kvRows($("#kv-device"), [
    { label: "iOS Version", value: d.ios_version && `${d.ios_version} (${d.build || "?"})` },
    { label: "Serial Number", value: d.serial, mono: true, copy: true },
    { label: "IMEI", value: d.imei, mono: true, copy: true },
    { label: "IMEI 2", value: d.imei2, mono: true, copy: true },
    { label: "MEID", value: d.meid, mono: true, copy: true },
    { label: "UDID", value: d.udid, mono: true, copy: true },
    { label: "Model Identifier", value: d.product_type },
    { label: "Model Number", value: d.model_number },
    { label: "Hardware Model", value: d.hardware_model },
    { label: "Sales Region", value: d.sales_region || d.region_code },
    { label: "Activation", value: d.activation },
    { label: "Passcode Set", value: d.passcode_set ? "Yes" : "No" },
    { label: "Phone Number", value: d.phone_number },
    { label: "Baseband", value: d.baseband },
    { label: "Wi‑Fi MAC", value: d.wifi_mac, mono: true, copy: true },
    { label: "Bluetooth MAC", value: d.bluetooth_mac, mono: true, copy: true },
    { label: "CPU", value: d.cpu },
    { label: "Time Zone", value: d.timezone },
  ]);
}

function renderBattery(b) {
  // Top strip
  const lvl = b.level;
  if (lvl !== null && lvl !== undefined) {
    $("#batt-text").textContent = lvl + "%";
    $("#batt-fill").style.width = lvl + "%";
    $("#batt-fill").style.background = statusColor(band(lvl, 25, 10));
  }
  let power = "On battery";
  if (b.charging) power = "Charging";
  else if (b.external) power = "Plugged in";
  if (b.adapter && b.adapter.watts) power += ` · ${b.adapter.watts} W`;
  if (!b.charging && b.time_remaining_min)
    power += ` · ~${Math.floor(b.time_remaining_min / 60)}h ${b.time_remaining_min % 60}m left`;
  $("#dev-power").textContent = power;

  // Meter
  const h = b.health_pct;
  if (h === null || h === undefined) {
    meter($("#batt-meter"), 0, "unknown", "—", "health");
  } else {
    meter($("#batt-meter"), h, band(h, 80, 70), h + "%", "health");
  }

  kvRows($("#kv-batt"), [
    { label: "Charge", value: lvl !== null && lvl !== undefined ? lvl + "%" : null },
    { label: "Charge Cycles", value: b.cycles },
    { label: "Design Capacity", value: b.design_mah && b.design_mah + " mAh" },
    { label: "Full Charge Now", value: b.nominal_mah && b.nominal_mah + " mAh" },
    { label: "Voltage", value: b.voltage_v && b.voltage_v + " V" },
    { label: "Battery Serial", value: b.serial, mono: true, copy: true },
    { label: "Status", value: b.error ? "Health unavailable" : null },
  ]);
}

function renderStorage(s) {
  const pct = s.pct_free;
  meter($("#stor-meter"), pct ?? 0, band(pct, 15, 5),
        pct !== null && pct !== undefined ? pct + "%" : "—", "free");

  kvRows($("#kv-stor"), [
    { label: "Capacity", value: s.nominal || s.total_h },
    { label: "Free now", value: s.free_h },
    { label: "Free incl. purgeable", value: s.free_purgeable_h },
    { label: "System", value: s.system_h },
  ]);

  // Segmented bar across the whole disk: System | Apps & Data | Purgeable | Free
  const total = s.total_bytes;
  if (!total) { $("#stor-bar").innerHTML = ""; $("#stor-legend").innerHTML = ""; return; }
  const sys = s.system_bytes || 0;
  const purge = s.purgeable_bytes || 0;
  const free = s.free_bytes || 0;
  const used = Math.max(0, total - sys - purge - free);

  const segs = [
    { label: "System", bytes: sys, color: "var(--seg-system)" },
    { label: "Apps & Data", bytes: used, color: "var(--seg-used)" },
    { label: "Purgeable", bytes: purge, color: "var(--seg-purge)" },
    { label: "Free", bytes: free, color: "var(--track)" },
  ].filter((x) => x.bytes > 0);

  $("#stor-bar").innerHTML = segs
    .map((x) => `<i style="width:${(x.bytes / total) * 100}%;background:${x.color}"></i>`)
    .join("");
  $("#stor-legend").innerHTML = segs
    .map((x) => `<span><b style="background:${x.color}"></b>${esc(x.label)} ${esc(gb(x.bytes, 1))}</span>`)
    .join("");
}

const ICON = { ok: "✓", warn: "!", bad: "✕", unknown: "?" };

function renderChecks(checks) {
  $("#checks").innerHTML = checks
    .map((c) => `<li>
        <span class="ico ${c.status}" aria-hidden="true">${ICON[c.status] || "?"}</span>
        <span class="body">
          <span class="label">${esc(c.label)}</span><br>
          <span class="detail">${esc(c.detail)}</span>
        </span>
      </li>`)
    .join("");

  const bad = checks.filter((c) => c.status === "bad").length;
  const warn = checks.filter((c) => c.status === "warn").length;
  const pill = $("#checks-summary");
  if (bad) { pill.textContent = `${bad} need${bad > 1 ? "" : "s"} attention`; pill.className = "summary-pill bad"; }
  else if (warn) { pill.textContent = `${warn} warning${warn > 1 ? "s" : ""}`; pill.className = "summary-pill"; }
  else { pill.textContent = "All clear"; pill.className = "summary-pill ok"; }
}

/* ---------------------------------------------------------- data cycle */

function showState(msg, sub, isError) {
  $("#state-box").hidden = false;
  $("#state-box").className = "state-box" + (isError ? " error" : "");
  $("#state-msg").textContent = msg;
  $("#state-sub").textContent = sub || "";
  $("#main").hidden = true;
  $("#tabs").hidden = true;
  $("#devicebar").hidden = true;
}

async function refresh() {
  let data;
  try {
    data = await (await fetch("/api/device")).json();
  } catch {
    $("#conn-dot").className = "dot off";
    showState("Cannot reach the local server.", "Is server.py still running?", true);
    return;
  }

  if (!data.ok) {
    $("#conn-dot").className = "dot off";
    if (data.error === "no_device") {
      showState("No device connected.",
                "Plug in your iPhone or iPad with a USB cable, unlock it, and tap Trust.", true);
    } else {
      showState("Device not ready", data.error, true);
    }
    return;
  }

  $("#conn-dot").className = "dot live";
  $("#state-box").hidden = true;
  $("#main").hidden = false;
  $("#tabs").hidden = false;
  $("#devicebar").hidden = false;

  renderDevice(data.device);
  renderBattery(data.battery);
  renderStorage(data.storage);
  renderChecks(data.checks);
  $("#dev-capacity").textContent = data.storage.nominal || data.storage.total_h || "—";
  $("#stamp").textContent = "Last read " + (data.generated_at || "").replace("T", " ");
}

/* --------------------------------------------------------------- apps */

function paintApps() {
  const q = $("#apps-filter").value.trim().toLowerCase();
  const rows = appsData.filter(
    (a) => !q || (a.name || "").toLowerCase().includes(q) ||
           (a.bundle_id || "").toLowerCase().includes(q));
  $("#apps-table").querySelector("tbody").innerHTML = rows
    .map((a) => `<tr><td>${esc(a.name)}</td><td>${esc(a.version)}</td><td>${esc(a.bundle_id)}</td></tr>`)
    .join("");
  $("#apps-count").textContent = rows.length === appsData.length
    ? `(${appsData.length})` : `(${rows.length} of ${appsData.length})`;
}

async function loadApps(force) {
  const r = await (await fetch("/api/apps" + (force ? "?refresh=1" : ""))).json();
  if (r.state === "loading") {
    $("#apps-note").textContent = "Scanning the device… this takes 10–60 seconds.";
    clearTimeout(appsTimer);
    appsTimer = setTimeout(() => loadApps(false), 2000);
    return;
  }
  if (r.state === "error") {
    $("#apps-note").textContent = "Could not list apps: " + (r.error || "unknown error");
    return;
  }
  appsData = r.apps || [];
  const jb = r.jailbreak;
  $("#apps-note").textContent = jb && jb.detected
    ? "Jailbreak packages found: " + jb.packages.join(", ")
    : `${appsData.length} user apps. No jailbreak packages found.`;
  paintApps();
  refresh();   // refreshes the jailbreak health check
}

/* ------------------------------------------------------------- backup */

async function pollBackup() {
  const s = await (await fetch("/api/backup/status")).json();
  const log = $("#backup-log");
  if (s.lines && s.lines.length) {
    log.textContent = s.lines.join("\n");
    log.scrollTop = log.scrollHeight;
  }
  $("#backup-start").disabled = s.running;
  $("#backup-start").textContent = s.running ? "Backing up…" : "Start backup";
  if (s.running) {
    backupTimer = setTimeout(pollBackup, 1200);
  } else if (s.finished) {
    log.textContent += s.returncode === 0
      ? "\n\n✓ Backup finished successfully."
      : `\n\n✕ Backup exited with code ${s.returncode}.`;
    log.scrollTop = log.scrollHeight;
  }
}

/* ---------------------------------------------------------- live log */

function paintLog() {
  const q = $("#log-filter").value.trim().toLowerCase();
  const rows = q ? logLines.filter((l) => l.toLowerCase().includes(q)) : logLines;
  const out = $("#log-out");
  const atBottom = out.scrollHeight - out.scrollTop - out.clientHeight < 40;
  out.textContent = rows.slice(-1500).join("\n") || "(no matching lines)";
  if (atBottom) out.scrollTop = out.scrollHeight;
}

function toggleLog() {
  if (logSource) {
    logSource.close();
    logSource = null;
    $("#log-toggle").textContent = "Start";
    logLines.push("--- stopped ---");
    paintLog();
    return;
  }
  logLines = [];
  $("#log-out").textContent = "Connecting…";
  logSource = new EventSource("/api/syslog");
  $("#log-toggle").textContent = "Stop";
  logSource.onmessage = (e) => {
    try {
      logLines.push(JSON.parse(e.data).line);
      if (logLines.length > 4000) logLines.splice(0, logLines.length - 4000);
      paintLog();
    } catch { /* ignore malformed frame */ }
  };
  logSource.onerror = () => {
    logLines.push("--- stream ended ---");
    paintLog();
    if (logSource) { logSource.close(); logSource = null; }
    $("#log-toggle").textContent = "Start";
  };
}

/* ---------------------------------------------------------------- wire */

document.addEventListener("click", async (e) => {
  const copy = e.target.closest("[data-copy]");
  if (copy) {
    try {
      await navigator.clipboard.writeText(copy.dataset.copy);
      const old = copy.textContent;
      copy.textContent = "copied";
      setTimeout(() => { copy.textContent = old; }, 900);
    } catch { /* clipboard blocked */ }
  }

  const tab = e.target.closest(".tab");
  if (tab) selectTab(tab.dataset.tab);
});

/** Tabs are deep-linkable: /#apps, /#backup, /#log. */
function selectTab(name) {
  const known = ["overview", "apps", "backup", "log"];
  if (!known.includes(name)) name = "overview";
  document.querySelectorAll(".tab").forEach((t) =>
    t.classList.toggle("is-active", t.dataset.tab === name));
  document.querySelectorAll(".panel").forEach((p) =>
    p.classList.toggle("is-active", p.dataset.panel === name));
  if (location.hash.slice(1) !== name) history.replaceState(null, "", "#" + name);
  if (name === "apps" && !appsData.length) loadApps(false);
}

window.addEventListener("hashchange", () => selectTab(location.hash.slice(1)));

$("#refresh-btn").addEventListener("click", refresh);
$("#apps-refresh").addEventListener("click", () => loadApps(true));
$("#apps-filter").addEventListener("input", paintApps);
$("#log-filter").addEventListener("input", paintLog);
$("#log-toggle").addEventListener("click", toggleLog);
$("#log-clear").addEventListener("click", () => { logLines = []; paintLog(); });

$("#backup-start").addEventListener("click", async () => {
  $("#backup-start").disabled = true;
  const dest = $("#backup-dest").value.trim();
  const r = await (await fetch("/api/backup/start", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ dest: dest || null }),
  })).json();
  if (!r.ok) {
    $("#backup-log").textContent = "Could not start: " + (r.error || "unknown");
    $("#backup-start").disabled = false;
    return;
  }
  clearTimeout(backupTimer);
  pollBackup();
});

$("#copy-all").addEventListener("click", async () => {
  const text = [...$("#kv-device").querySelectorAll("div")]
    .map((row) => {
      const dt = row.querySelector("dt"), dd = row.querySelector("dd");
      return dt && dd ? `${dt.textContent}: ${dd.dataset.copy || dd.textContent}` : "";
    })
    .filter(Boolean).join("\n");
  try {
    await navigator.clipboard.writeText(text);
    $("#copy-all").textContent = "Copied";
    setTimeout(() => { $("#copy-all").textContent = "Copy all"; }, 1200);
  } catch { /* clipboard blocked */ }
});

$("#theme-btn").addEventListener("click", () => {
  const cur = document.documentElement.getAttribute("data-theme");
  const next = cur === "dark" ? "light" : cur === "light" ? "auto" : "dark";
  if (next === "auto") document.documentElement.removeAttribute("data-theme");
  else document.documentElement.setAttribute("data-theme", next);
  localStorage.setItem("idd-theme", next);
  refresh();   // re-resolve the ring colors for the new surface
});

const savedTheme = localStorage.getItem("idd-theme");
if (savedTheme && savedTheme !== "auto")
  document.documentElement.setAttribute("data-theme", savedTheme);

selectTab(location.hash.slice(1) || "overview");
refresh();
pollTimer = setInterval(refresh, 10000);
