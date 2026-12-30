/* UPT Frontend Controller */

const VIEW_META = {
  ping: {
    title: "Game Ping Tester",
    subtitle: "Concurrent ICMP & TCP fallback latency probes sorted by lowest ping",
  },
  monitor: {
    title: "Continuous Monitor",
    subtitle: "Live latency tracking with rolling jitter, packet loss markers, and pre-resolved DNS",
  },
  speedtest: {
    title: "Speed Test & Bufferbloat",
    subtitle: "Cloudflare /__down & /__up with isolated loaded-latency probes",
  },
};

const FILTER_STORAGE_KEYS = {
  game: "upt.selectedGame",
  region: "upt.selectedRegion",
};

const state = {
  games: [],
  servers: [],
  selectedGame: "all",
  selectedRegion: "all",
  pingResultsById: new Map(),
  pingingServerIds: new Set(),
  pingRunning: false,
  monitorRunning: false,
  speedRunning: false,
  traceRunning: false,
  traceHops: [],
};

function loadSavedFilters() {
  try {
    const savedGame = localStorage.getItem(FILTER_STORAGE_KEYS.game);
    const savedRegion = localStorage.getItem(FILTER_STORAGE_KEYS.region);
    state.selectedGame = savedGame || "all";
    state.selectedRegion = savedRegion || "all";
  } catch {
    state.selectedGame = "all";
    state.selectedRegion = "all";
  }
}

function saveFilters() {
  try {
    localStorage.setItem(FILTER_STORAGE_KEYS.game, state.selectedGame);
    localStorage.setItem(FILTER_STORAGE_KEYS.region, state.selectedRegion);
  } catch {
    // ignore storage errors
  }
}

function validateFilters() {
  if (state.selectedGame !== "all" && !state.games.some((g) => g.id === state.selectedGame)) {
    state.selectedGame = "all";
    state.selectedRegion = "all";
    saveFilters();
    return;
  }
  if (state.selectedRegion !== "all") {
    const scoped = state.selectedGame === "all"
      ? state.servers
      : state.servers.filter((s) => s.game_id === state.selectedGame);
    const validRegions = new Set(scoped.map((s) => s.region));
    if (!validRegions.has(state.selectedRegion)) {
      state.selectedRegion = "all";
      saveFilters();
    }
  }
}

function updateRunPingButton() {
  const btn = $("btn-run-ping");
  if (!btn) return;
  const count = getFilteredServers().length;
  btn.textContent = `Run Ping Test (${count})`;
  btn.disabled = count === 0;
}

let monitorChart = null;
let speedChart = null;

function $(id) {
  return document.getElementById(id);
}

function api() {
  return window.pywebview && window.pywebview.api;
}

function showToast(message, kind = "info") {
  const container = $("toast-container");
  const el = document.createElement("div");
  el.className = `toast ${kind}`;
  el.textContent = message;
  container.appendChild(el);
  setTimeout(() => el.remove(), 3400);
}

function fmtMs(val) {
  if (val === null || val === undefined || Number.isNaN(val)) return "—";
  return `${Number(val).toFixed(1)} ms`;
}

function fmtLoss(val) {
  if (val === null || val === undefined) return "—";
  return `${Number(val).toFixed(val % 1 === 0 ? 0 : 1)}%`;
}

function pingClass(ms) {
  if (ms === null || ms === undefined) return "text-muted";
  if (ms < 40) return "text-good";
  if (ms <= 80) return "text-warn";
  return "text-bad";
}

function pingBadgeClass(ms) {
  if (ms === null || ms === undefined) return "badge-bad";
  if (ms < 40) return "badge-good";
  if (ms <= 80) return "badge-warn";
  return "badge-bad";
}

function gradeClass(grade) {
  if (grade === "A+" || grade === "A") return "text-good";
  if (grade === "B" || grade === "C") return "text-warn";
  if (grade === "D" || grade === "F") return "text-bad";
  return "";
}

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

/* ---------- Navigation ---------- */

function switchView(viewId) {
  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.view === viewId);
  });
  document.querySelectorAll(".view").forEach((sec) => {
    sec.classList.toggle("active", sec.id === `view-${viewId}`);
  });
  const meta = VIEW_META[viewId];
  if (meta) {
    $("view-title").textContent = meta.title;
    $("view-subtitle").textContent = meta.subtitle;
  }
  if (viewId === "monitor" && monitorChart) setTimeout(() => monitorChart.resize(), 20);
  if (viewId === "speedtest" && speedChart) setTimeout(() => speedChart.resize(), 20);
}

/* ---------- Servers & Filters ---------- */

function applyServersData(data) {
  state.games = data.games || [];
  state.servers = data.servers || [];
  validateFilters();
  $("sidebar-server-count").textContent = `${state.servers.length} servers • ${state.games.length} games`;
  renderFilters();
  renderMonitorSelect();
  renderPingTable();
  updateRunPingButton();
}

function getFilteredServers() {
  return state.servers.filter((s) => {
    if (state.selectedGame !== "all" && s.game_id !== state.selectedGame) return false;
    if (state.selectedRegion !== "all" && s.region !== state.selectedRegion) return false;
    return true;
  });
}

function renderFilters() {
  const gameRow = $("game-filter-pills");
  gameRow.innerHTML = "";

  const addPill = (parent, label, active, onClick) => {
    const btn = document.createElement("button");
    btn.className = `pill ${active ? "active" : ""}`;
    btn.textContent = label;
    btn.addEventListener("click", onClick);
    parent.appendChild(btn);
  };

  addPill(gameRow, "All Games", state.selectedGame === "all", () => {
    state.selectedGame = "all";
    state.selectedRegion = "all";
    saveFilters();
    renderFilters();
    renderPingTable();
  });

  state.games.forEach((g) => {
    addPill(gameRow, g.name, state.selectedGame === g.id, () => {
      state.selectedGame = g.id;
      state.selectedRegion = "all";
      saveFilters();
      renderFilters();
      renderPingTable();
    });
  });

  // Region sub-filter when a game with multiple regions is selected
  const regionRow = $("region-filter-pills");
  regionRow.innerHTML = "";
  const scoped = state.selectedGame === "all"
    ? state.servers
    : state.servers.filter((s) => s.game_id === state.selectedGame);
  const regions = [...new Set(scoped.map((s) => s.region))];

  if (regions.length > 1) {
    regionRow.classList.remove("hidden");
    addPill(regionRow, "All Regions", state.selectedRegion === "all", () => {
      state.selectedRegion = "all";
      saveFilters();
      renderFilters();
      renderPingTable();
    });
    regions.forEach((r) => {
      addPill(regionRow, r, state.selectedRegion === r, () => {
        state.selectedRegion = r;
        saveFilters();
        renderFilters();
        renderPingTable();
      });
    });
  } else {
    regionRow.classList.add("hidden");
  }

  updateRunPingButton();
}

function renderMonitorSelect() {
  const sel = $("monitor-server-select");
  const prev = sel.value;
  sel.innerHTML = "";
  state.games.forEach((g) => {
    const grp = document.createElement("optgroup");
    grp.label = g.name;
    g.servers.forEach((s) => {
      const opt = document.createElement("option");
      opt.value = s.id;
      opt.textContent = `${s.name} (${s.region})`;
      grp.appendChild(opt);
    });
    sel.appendChild(grp);
  });
  if (prev && state.servers.some((s) => s.id === prev)) {
    sel.value = prev;
  }
}

/* ---------- Game Ping Table ---------- */

function renderPingTable() {
  const tbody = $("ping-table-body");
  const filtered = getFilteredServers();

  if (!filtered.length) {
    tbody.innerHTML = `<tr class="empty-row"><td colspan="10">No servers match the selected filter.</td></tr>`;
    return;
  }

  // Merge server definitions with latest results and auto-sort by lowest avg ping
  const merged = filtered.map((srv) => {
    const res = state.pingResultsById.get(srv.id);
    return res ? { ...srv, ...res, _tested: true } : { ...srv, _tested: false };
  });

  merged.sort((a, b) => {
    const aHas = a._tested && a.avg_ms !== null && a.avg_ms !== undefined;
    const bHas = b._tested && b.avg_ms !== null && b.avg_ms !== undefined;
    if (aHas && bHas) return a.avg_ms - b.avg_ms;
    if (aHas !== bHas) return aHas ? -1 : 1;
    if (a._tested !== b._tested) return a._tested ? -1 : 1;
    return a.game_name.localeCompare(b.game_name) || a.name.localeCompare(b.name);
  });

  tbody.innerHTML = merged
    .map((row) => {
      const proto = row._tested
        ? `<span class="badge ${row.protocol === "TCP" ? "badge-tcp" : "badge-icmp"}">${escapeHtml(row.protocol)}</span>`
        : `<span class="badge badge-neutral">${escapeHtml((row.probe || "auto").toUpperCase())}</span>`;

      const avgHtml = row._tested
        ? row.avg_ms !== null
          ? `<span class="badge ${pingBadgeClass(row.avg_ms)}">${fmtMs(row.avg_ms)}</span>`
          : `<span class="badge badge-bad">Unreachable</span>`
        : "—";

      const lossCls = !row._tested
        ? "text-muted"
        : row.loss_pct === 0
        ? "text-good"
        : row.loss_pct < 50
        ? "text-warn"
        : "text-bad";

      const subHost = row.resolved_ip ? `${row.host} → ${row.resolved_ip}` : row.host;

      return `
        <tr>
          <td>${escapeHtml(row.game_name)}</td>
          <td><span class="badge badge-neutral">${escapeHtml(row.region)}</span></td>
          <td>
            <strong>${escapeHtml(row.name)}</strong>
            <span class="server-sub">${escapeHtml(subHost)}</span>
          </td>
          <td>${proto}</td>
          <td class="num ${row._tested ? pingClass(row.min_ms) : "text-muted"}">${row._tested ? fmtMs(row.min_ms) : "—"}</td>
          <td class="num">${avgHtml}</td>
          <td class="num ${row._tested ? "" : "text-muted"}">${row._tested ? fmtMs(row.median_ms) : "—"}</td>
          <td class="num ${row._tested ? "" : "text-muted"}">${row._tested ? fmtMs(row.jitter_ms) : "—"}</td>
          <td class="num ${lossCls}">${row._tested ? fmtLoss(row.loss_pct) : "—"}</td>
          <td class="actions-col">
            <div class="row-actions">
              <button class="btn btn-ghost btn-sm" data-action="ping" data-id="${escapeHtml(row.id)}" ${state.pingingServerIds.has(row.id) ? "disabled" : ""}>${state.pingingServerIds.has(row.id) ? "Pinging…" : "Ping"}</button>
              <button class="btn btn-ghost btn-sm" data-action="monitor" data-id="${escapeHtml(row.id)}">Monitor</button>
              <button class="btn btn-ghost btn-sm" data-action="trace" data-id="${escapeHtml(row.id)}">Trace</button>
            </div>
          </td>
        </tr>
      `;
    })
    .join("");

  tbody.querySelectorAll("button[data-action]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const srv = state.servers.find((s) => s.id === btn.dataset.id);
      if (!srv) return;
      if (btn.dataset.action === "ping") {
        pingSingleServer(srv);
      } else if (btn.dataset.action === "monitor") {
        openInMonitor(srv);
      } else if (btn.dataset.action === "trace") {
        openTraceroute(srv.host, `${srv.game_name} — ${srv.name}`);
      }
    });
  });

  updatePingSummary(merged);
}

async function pingSingleServer(srv) {
  if (!api() || state.pingingServerIds.has(srv.id)) return;
  const probes = parseInt($("ping-probe-count").value, 10) || 6;
  state.pingingServerIds.add(srv.id);
  renderPingTable();
  const res = await api().ping_single_server(srv.id, probes);
  if (!res.ok) {
    state.pingingServerIds.delete(srv.id);
    renderPingTable();
    showToast(res.error || "Failed to ping server", "error");
  }
}

function updatePingSummary(merged) {
  const tested = merged.filter((r) => r._tested);
  const reachable = tested.filter((r) => r.avg_ms !== null && r.avg_ms !== undefined);
  $("ping-tested-value").textContent = `${tested.length} / ${merged.length}`;

  if (reachable.length) {
    const best = reachable[0];
    $("ping-best-value").innerHTML = `<span class="${pingClass(best.avg_ms)}">${fmtMs(best.avg_ms)}</span>`;
    $("ping-best-meta").textContent = `${best.game_name} • ${best.name} (${best.region})`;
  } else {
    $("ping-best-value").textContent = "—";
    $("ping-best-meta").textContent = tested.length ? "No reachable servers in filter" : "Run a test to find your lowest ping";
  }

  if (tested.length) {
    const avgLoss = tested.reduce((acc, r) => acc + (r.loss_pct || 0), 0) / tested.length;
    $("ping-loss-value").innerHTML = `<span class="${avgLoss === 0 ? "text-good" : avgLoss < 20 ? "text-warn" : "text-bad"}">${fmtLoss(avgLoss)}</span>`;
  } else {
    $("ping-loss-value").textContent = "—";
  }
}

async function runPingTest() {
  if (!api()) return;
  const targets = getFilteredServers();
  if (!targets.length) {
    showToast("No servers in the current filter.", "error");
    return;
  }
  const probes = parseInt($("ping-probe-count").value, 10) || 6;
  state.pingRunning = true;
  $("btn-run-ping").classList.add("hidden");
  $("btn-stop-ping").classList.remove("hidden");
  $("ping-progress-wrap").classList.remove("hidden");
  $("ping-progress-fill").style.width = "0%";
  $("ping-progress-text").textContent = `0 / ${targets.length}`;

  const res = await api().start_ping_test(targets.map((t) => t.id), probes);
  if (!res.ok) {
    showToast(res.error || "Failed to start ping test", "error");
    finishPingUi();
  }
}

function finishPingUi() {
  state.pingRunning = false;
  $("btn-run-ping").classList.remove("hidden");
  $("btn-stop-ping").classList.add("hidden");
}

/* ---------- Continuous Monitor ---------- */

function openInMonitor(srv) {
  $("monitor-server-select").value = srv.id;
  $("monitor-custom-host").value = "";
  switchView("monitor");
  startMonitor();
}

function getMonitorTarget() {
  const custom = $("monitor-custom-host").value.trim();
  if (custom) {
    return { name: custom, host: custom, tcp_port: 443, probe: "auto" };
  }
  const id = $("monitor-server-select").value;
  return state.servers.find((s) => s.id === id) || null;
}

function resetMonitorStats() {
  if (monitorChart) monitorChart.clear();
  ["mon-current", "mon-min", "mon-avg", "mon-median", "mon-jitter", "mon-loss"].forEach((id) => {
    $(id).textContent = "—";
    $(id).className = "stat-value";
  });
}

async function startMonitor() {
  if (!api()) return;
  const target = getMonitorTarget();
  if (!target) {
    showToast("Select a server or enter a custom host.", "error");
    return;
  }
  const intervalMs = parseInt($("monitor-interval").value, 10) || 1000;
  resetMonitorStats();
  $("mon-target-label").textContent = target.game_name
    ? `${target.game_name} — ${target.name} (${target.region})`
    : target.name;
  $("mon-target-meta").textContent = `Resolving ${target.host}…`;

  const res = await api().start_monitor(target, intervalMs);
  if (!res.ok) {
    showToast(res.error || "Failed to start monitor", "error");
    return;
  }
  state.monitorRunning = true;
  $("btn-start-monitor").classList.add("hidden");
  $("btn-stop-monitor").classList.remove("hidden");
}

async function stopMonitor() {
  if (api()) await api().stop_monitor();
  state.monitorRunning = false;
  $("btn-start-monitor").classList.remove("hidden");
  $("btn-stop-monitor").classList.add("hidden");
}

/* ---------- Traceroute Drawer ---------- */

async function openTraceroute(host, label) {
  if (!api()) return;
  state.traceHops = [];
  $("trace-title").textContent = `Traceroute — ${label}`;
  $("trace-meta").textContent = host;
  $("trace-status").textContent = "Starting tracert -d…";
  $("trace-table-body").innerHTML = "";
  $("traceroute-backdrop").classList.remove("hidden");
  $("traceroute-drawer").classList.remove("hidden");
  $("btn-cancel-trace").classList.remove("hidden");
  state.traceRunning = true;

  await api().start_traceroute(host, label);
}

async function closeTraceroute() {
  if (state.traceRunning && api()) {
    await api().stop_traceroute();
  }
  state.traceRunning = false;
  $("traceroute-backdrop").classList.add("hidden");
  $("traceroute-drawer").classList.add("hidden");
}

function appendTraceHop(hop) {
  const tbody = $("trace-table-body");
  const tr = document.createElement("tr");
  const disp = hop.rtts_display || ["*", "*", "*"];
  tr.innerHTML = `
    <td>${hop.hop}</td>
    <td><span class="${hop.timed_out ? "text-muted" : ""}">${escapeHtml(hop.ip)}</span></td>
    <td class="num text-muted">${escapeHtml(disp[0])}</td>
    <td class="num text-muted">${escapeHtml(disp[1])}</td>
    <td class="num text-muted">${escapeHtml(disp[2])}</td>
    <td class="num ${hop.avg_ms !== null ? pingClass(hop.avg_ms) : "text-muted"}">${hop.avg_ms !== null ? fmtMs(hop.avg_ms) : "*"}</td>
  `;
  tbody.appendChild(tr);
}

/* ---------- Speed Test ---------- */

function resetSpeedUi() {
  if (speedChart) speedChart.clear();
  $("spd-down").textContent = "—";
  $("spd-up").textContent = "—";
  $("spd-bloat-grade").textContent = "—";
  $("spd-bloat-grade").className = "stat-value hero-value";
  $("spd-bloat-delta").textContent = "Testing…";
  $("spd-unloaded").textContent = "—";
  $("spd-unloaded-jitter").textContent = "Jitter: —";
  $("spd-loaded-down").textContent = "—";
  $("spd-loaded-down-delta").textContent = "Isolated probe client";
  $("spd-loaded-up").textContent = "—";
  $("spd-loaded-up-delta").textContent = "Isolated probe client";
  $("speed-pop-badge").textContent = "PoP: —";
  $("speed-data-badge").textContent = "Used: 0.0 MB";
  $("speed-progress-fill").style.width = "0%";
  $("speed-percent-text").textContent = "0%";
}

async function runSpeedTest() {
  if (!api()) return;
  const lowData = $("speed-low-data").checked;
  resetSpeedUi();
  state.speedRunning = true;
  $("btn-run-speedtest").classList.add("hidden");
  $("btn-stop-speedtest").classList.remove("hidden");
  $("speed-phase-text").textContent = lowData
    ? "Starting Quick / Low-Data test (~8 MB down / 2 MB up)…"
    : "Starting Cloudflare speed test…";

  const res = await api().start_speedtest(lowData);
  if (!res.ok) {
    showToast(res.error || "Failed to start speed test", "error");
    finishSpeedUi();
  }
}

function finishSpeedUi() {
  state.speedRunning = false;
  $("btn-run-speedtest").classList.remove("hidden");
  $("btn-stop-speedtest").classList.add("hidden");
}

function renderSpeedResult(result) {
  if (result.pop) $("speed-pop-badge").textContent = `PoP: ${result.pop}`;
  const totalMb = ((result.bytes_downloaded || 0) + (result.bytes_uploaded || 0)) / 1_000_000;
  $("speed-data-badge").textContent = `Used: ${totalMb.toFixed(1)} MB`;

  if (result.download_mbps !== null) $("spd-down").textContent = result.download_mbps.toFixed(1);
  if (result.upload_mbps !== null) $("spd-up").textContent = result.upload_mbps.toFixed(1);

  const unloaded = result.unloaded || {};
  $("spd-unloaded").textContent = fmtMs(unloaded.median_ms);
  $("spd-unloaded-jitter").textContent = `Jitter: ${fmtMs(unloaded.jitter_ms)}`;

  const loadedDown = result.loaded_down || {};
  const loadedUp = result.loaded_up || {};
  const bloat = result.bufferbloat || {};

  $("spd-loaded-down").textContent = fmtMs(loadedDown.median_ms);
  $("spd-loaded-down-delta").textContent = bloat.down_delta_ms !== null ? `+${bloat.down_delta_ms.toFixed(1)} ms vs unloaded` : "—";

  $("spd-loaded-up").textContent = fmtMs(loadedUp.median_ms);
  $("spd-loaded-up-delta").textContent = bloat.up_delta_ms !== null ? `+${bloat.up_delta_ms.toFixed(1)} ms vs unloaded` : "—";

  $("spd-bloat-grade").textContent = bloat.grade || "N/A";
  $("spd-bloat-grade").className = `stat-value hero-value ${gradeClass(bloat.grade)}`;
  $("spd-bloat-delta").textContent = bloat.max_delta_ms !== null
    ? `Worst increase: +${bloat.max_delta_ms.toFixed(1)} ms`
    : "No bufferbloat data";
}

/* ---------- Backend Events ---------- */

window.__uptEvent = (eventName, payload) => {
  switch (eventName) {
    case "ping:progress": {
      if (payload.result) {
        state.pingResultsById.set(payload.result.id, payload.result);
      }
      const pct = payload.total ? (payload.completed / payload.total) * 100 : 0;
      $("ping-progress-fill").style.width = `${pct.toFixed(1)}%`;
      $("ping-progress-text").textContent = `${payload.completed} / ${payload.total}`;
      renderPingTable();
      break;
    }
    case "ping:done": {
      (payload.results || []).forEach((r) => state.pingResultsById.set(r.id, r));
      renderPingTable();
      finishPingUi();
      showToast(
        payload.cancelled ? "Ping test stopped." : `Ping test complete (${(payload.results || []).length} servers).`,
        payload.cancelled ? "info" : "success"
      );
      break;
    }
    case "ping:single_done": {
      const r = payload.result;
      if (r && r.id) {
        state.pingingServerIds.delete(r.id);
        state.pingResultsById.set(r.id, r);
        renderPingTable();
        const label = r.avg_ms !== null && r.avg_ms !== undefined ? fmtMs(r.avg_ms) : "Unreachable";
        showToast(`${r.name}: ${label}`, r.avg_ms !== null ? "success" : "error");
      }
      break;
    }
    case "monitor:sample": {
      if (payload.type === "error") {
        $("mon-target-meta").textContent = payload.error || "Failed to resolve host";
        showToast(payload.error || "Monitor error", "error");
        break;
      }
      $("mon-target-meta").textContent = `${payload.host} → ${payload.resolved_ip} • ${payload.protocol} • Sample #${payload.seq}`;
      const cur = $("mon-current");
      if (payload.rtt_ms === null) {
        cur.textContent = "LOSS";
        cur.className = "stat-value text-bad";
      } else {
        cur.textContent = fmtMs(payload.rtt_ms);
        cur.className = `stat-value ${pingClass(payload.rtt_ms)}`;
      }
      const st = payload.stats || {};
      $("mon-min").textContent = fmtMs(st.min_ms);
      $("mon-avg").textContent = fmtMs(st.avg_ms);
      $("mon-median").textContent = fmtMs(st.median_ms);
      $("mon-jitter").textContent = fmtMs(st.jitter_ms);
      $("mon-loss").textContent = fmtLoss(st.loss_pct);
      $("mon-loss").className = `stat-value ${st.loss_pct > 0 ? "text-bad" : "text-good"}`;

      if (monitorChart) {
        monitorChart.push({
          seq: payload.seq,
          rtt_ms: payload.rtt_ms,
          timestamp: payload.timestamp,
        });
      }
      break;
    }
    case "monitor:stopped": {
      state.monitorRunning = false;
      $("btn-start-monitor").classList.remove("hidden");
      $("btn-stop-monitor").classList.add("hidden");
      break;
    }
    case "traceroute:start": {
      $("trace-meta").textContent = `${payload.host} → ${payload.resolved_ip}`;
      $("trace-status").textContent = "Tracing route (max 20 hops)…";
      break;
    }
    case "traceroute:hop": {
      state.traceHops.push(payload);
      appendTraceHop(payload);
      break;
    }
    case "traceroute:done": {
      state.traceRunning = false;
      $("btn-cancel-trace").classList.add("hidden");
      $("trace-status").textContent = payload.cancelled
        ? `Stopped after ${state.traceHops.length} hop(s).`
        : `Complete (${state.traceHops.length} hop(s)).`;
      break;
    }
    case "speedtest:progress": {
      const pct = Math.round((payload.progress || 0) * 100);
      $("speed-progress-fill").style.width = `${pct}%`;
      $("speed-percent-text").textContent = `${pct}%`;
      if (payload.message) $("speed-phase-text").textContent = payload.message;
      if (payload.pop) $("speed-pop-badge").textContent = `PoP: ${payload.pop}`;

      if (payload.phase === "download" && typeof payload.mbps === "number") {
        $("spd-down").textContent = payload.mbps.toFixed(1);
        if (speedChart) speedChart.pushDown(payload.mbps);
        if (payload.bytes_downloaded) {
          $("speed-data-badge").textContent = `Used: ${(payload.bytes_downloaded / 1_000_000).toFixed(1)} MB`;
        }
        if (payload.loaded_down_ms !== null && payload.loaded_down_ms !== undefined) {
          $("spd-loaded-down").textContent = fmtMs(payload.loaded_down_ms);
        }
      } else if (payload.phase === "upload" && typeof payload.mbps === "number") {
        $("spd-up").textContent = payload.mbps.toFixed(1);
        if (speedChart) speedChart.pushUp(payload.mbps);
        if (payload.loaded_up_ms !== null && payload.loaded_up_ms !== undefined) {
          $("spd-loaded-up").textContent = fmtMs(payload.loaded_up_ms);
        }
      }
      break;
    }
    case "speedtest:done": {
      finishSpeedUi();
      if (payload.cancelled) {
        $("speed-phase-text").textContent = "Speed test cancelled.";
        showToast("Speed test cancelled.");
      } else {
        $("speed-progress-fill").style.width = "100%";
        $("speed-percent-text").textContent = "100%";
        $("speed-phase-text").textContent = payload.mode === "low_data"
          ? "Quick / Low-Data test complete."
          : "Speed test complete.";
        renderSpeedResult(payload);
        showToast("Speed test complete!", "success");
      }
      break;
    }
    case "speedtest:error": {
      finishSpeedUi();
      $("speed-phase-text").textContent = `Error: ${payload.error}`;
      showToast(`Speed test failed: ${payload.error}`, "error");
      break;
    }
  }
};

/* ---------- Reports ---------- */

async function handleReportAction(action) {
  $("report-menu").classList.add("hidden");
  if (!api()) return;

  if (action === "copy-json" || action === "copy-csv") {
    const fmt = action.endsWith("csv") ? "csv" : "json";
    const res = await api().copy_report(fmt);
    if (res.ok) showToast(`Copied ${fmt.toUpperCase()} report to clipboard.`, "success");
    else showToast(res.error || "Copy failed.", "error");
  } else if (action === "export-json" || action === "export-csv") {
    const fmt = action.endsWith("csv") ? "csv" : "json";
    const res = await api().export_report(fmt);
    if (res.ok) showToast(`Saved ${fmt.toUpperCase()} report.`, "success");
    else if (!res.cancelled) showToast(res.error || "Export failed.", "error");
  }
}

/* ---------- Boot ---------- */

function wireDom() {
  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.addEventListener("click", () => switchView(btn.dataset.view));
  });

  $("btn-report-menu").addEventListener("click", (e) => {
    e.stopPropagation();
    $("report-menu").classList.toggle("hidden");
  });
  document.addEventListener("click", () => $("report-menu").classList.add("hidden"));
  document.querySelectorAll("#report-menu button[data-report-action]").forEach((btn) => {
    btn.addEventListener("click", () => handleReportAction(btn.dataset.reportAction));
  });

  $("btn-reload-servers").addEventListener("click", async () => {
    if (!api()) return;
    const res = await api().reload_servers();
    if (res.ok) {
      applyServersData(res.data);
      showToast("Reloaded servers.json", "success");
    } else {
      showToast(`Invalid servers.json: ${res.error}`, "error");
    }
  });

  $("btn-run-ping").addEventListener("click", runPingTest);
  $("btn-stop-ping").addEventListener("click", () => api() && api().stop_ping_test());

  $("btn-start-monitor").addEventListener("click", startMonitor);
  $("btn-stop-monitor").addEventListener("click", stopMonitor);
  $("btn-reset-monitor").addEventListener("click", resetMonitorStats);

  $("btn-run-speedtest").addEventListener("click", runSpeedTest);
  $("btn-stop-speedtest").addEventListener("click", () => api() && api().stop_speedtest());

  $("btn-close-trace").addEventListener("click", closeTraceroute);
  $("traceroute-backdrop").addEventListener("click", closeTraceroute);
  $("btn-cancel-trace").addEventListener("click", () => api() && api().stop_traceroute());

  monitorChart = new window.LatencyChart($("monitor-chart"), $("monitor-tooltip"));
  speedChart = new window.SpeedSparkline($("speed-chart"));
}

async function initBackend() {
  if (!api()) return;
  try {
    const data = await api().get_servers();
    applyServersData(data);
  } catch (err) {
    showToast(`Failed to load servers: ${err}`, "error");
  }
}

document.addEventListener("DOMContentLoaded", () => {
  loadSavedFilters();
  wireDom();
  if (api()) {
    initBackend();
  } else {
    window.addEventListener("pywebviewready", initBackend);
  }
});
