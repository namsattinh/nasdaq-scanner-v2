"use strict";
(() => {
  const $ = (id) => document.getElementById(id);
  const TZ_KEY = "scanner.token";
  let token = sessionStorage.getItem(TZ_KEY) || "";
  let displayTz = "Pacific/Auckland";
  let ws = null;

  const fmtNum = (v, d = 2) => (v === null || v === undefined) ? "—" : Number(v).toLocaleString(undefined, { maximumFractionDigits: d, minimumFractionDigits: d });
  const fmtInt = (v) => (v === null || v === undefined) ? "—" : Number(v).toLocaleString();
  const fmtPct = (v) => (v === null || v === undefined) ? "—" : (v * 100).toFixed(2) + "%";
  const fmtTs = (iso, tz) => iso ? new Date(iso).toLocaleString("en-NZ", { timeZone: tz, hour12: false, year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" }) : "—";
  const both = (iso) => iso ? `${fmtTs(iso, "America/New_York")} ET / ${fmtTs(iso, displayTz)} NZ` : "—";
  const cls = (v) => v > 0 ? "up" : v < 0 ? "down" : "";

  async function api(path, opts = {}) {
    const r = await fetch(path, { ...opts, headers: { "Authorization": "Bearer " + token, "Content-Type": "application/json", ...(opts.headers || {}) } });
    if (r.status === 401) { logout(); throw new Error("unauthorized"); }
    if (!r.ok) throw new Error("HTTP " + r.status);
    return r.json();
  }

  // Sortable tables (click a header) + CSV export of what is shown. Sort/CSV use raw values (c.s / c.k),
  // falling back to the displayed text; columns with an empty header (buttons) are excluded.
  const state = new WeakMap();
  const rawVal = (c, r) => { if (c.s) return c.s(r); if (c.k) return r[c.k]; const v = c.f ? c.f(r) : ""; return v instanceof Node ? v.textContent : v; };
  function cmp(a, b) {
    const na = a === null || a === undefined || a === "", nb = b === null || b === undefined || b === "";
    if (na || nb) return na && nb ? 0 : na ? 1 : -1;          // missing values (None) always last
    if (typeof a === "number" && typeof b === "number") return a - b;
    return String(a).localeCompare(String(b), undefined, { numeric: true });
  }
  function table(el, cols, rows) {
    const st = state.get(el) || {}; st.cols = cols; st.rows = rows; state.set(el, st);
    if (st.sortCol !== undefined && cols[st.sortCol] && cols[st.sortCol].h) {
      const c = cols[st.sortCol];
      rows = rows.map((r, i) => [r, i]).sort((x, y) => { const d = cmp(rawVal(c, x[0]), rawVal(c, y[0])); return (d === 0 ? x[1] - y[1] : (st.desc && !isMissing(rawVal(c, x[0])) && !isMissing(rawVal(c, y[0])) ? -d : d)); }).map(x => x[0]);
    }
    el.textContent = "";
    const thead = el.createTHead().insertRow();
    cols.forEach((c, i) => {
      const th = document.createElement("th"); th.textContent = c.h; if (c.l) th.className = "l";
      if (c.h) {
        th.classList.add("sortable"); th.tabIndex = 0; th.title = "Sort";
        if (st.sortCol === i) { th.textContent += st.desc ? " ▼" : " ▲"; th.setAttribute("aria-sort", st.desc ? "descending" : "ascending"); }
        const go = () => { st.desc = st.sortCol === i ? !st.desc : true; st.sortCol = i; table(el, st.cols, st.rows); };
        th.addEventListener("click", go); th.addEventListener("keydown", e => { if (e.key === "Enter") go(); });
      }
      thead.appendChild(th);
    });
    const tb = el.createTBody();
    if (!rows.length) { const td = tb.insertRow().insertCell(); td.colSpan = cols.length; td.className = "l muted"; td.textContent = "No data."; return; }
    rows.forEach(r => {
      const tr = tb.insertRow();
      cols.forEach(c => {
        const td = tr.insertCell();
        const v = c.f ? c.f(r) : r[c.k];
        if (v instanceof Node) td.appendChild(v); else td.textContent = v ?? "—";
        if (c.l) td.className = "l";
        if (c.c) td.classList.add(c.c(r) || "x");
      });
    });
  }
  const isMissing = (v) => v === null || v === undefined || v === "";
  function exportCsv(el, name) {
    const st = state.get(el); if (!st) return;
    const cols = st.cols.filter(c => c.h);
    const q = (v) => {
      v = isMissing(v) ? "" : String(v);
      if (typeof v === "string" && /^[=+@\t\r]/.test(v)) v = "'" + v;   // spreadsheet formula injection guard
      return /[",\n]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v; };
    const lines = [cols.map(c => q(c.h)).join(",")].concat(st.rows.map(r => cols.map(c => q(rawVal(c, r))).join(",")));
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([lines.join("\r\n") + "\r\n"], { type: "text/csv" }));
    a.download = `${name}-${new Date().toISOString().slice(0, 10)}.csv`;
    document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }

  const symLink = (s) => { const a = document.createElement("a"); a.textContent = s; a.addEventListener("click", () => showSymbol(s)); return a; };
  const btn = (label, fn) => { const b = document.createElement("button"); b.textContent = label; b.addEventListener("click", fn); return b; };

  async function loadCandidates() {
    const d = $("cand-date").value; const q = new URLSearchParams();
    if (d) q.set("date", d); if ($("cand-elig").checked) q.set("include_eligible", "true");
    const data = await api("/api/candidates?" + q);
    $("cand-meta").textContent = data.run ? `Session ${data.run.session_date} (ET) · feed ${data.run.feed} · realtime=${data.run.realtime} · data through ${both(data.run.data_through)} · ${data.run.stats.candidates} candidates / ${data.run.stats.eligible} eligible` : "No scan yet.";
    table($("cand-table"), [
      { h: "#", f: r => r.rank ?? "", s: r => r.rank }, { h: "Symbol", l: 1, f: r => symLink(r.symbol), s: r => r.symbol },
      { h: "Price", f: r => fmtNum(r.price), s: r => r.price }, { h: "Change", f: r => fmtPct(r.change_pct), c: r => cls(r.change_pct), s: r => r.change_pct },
      { h: "Volume", f: r => fmtInt(r.volume), s: r => r.volume }, { h: "RVOL", f: r => fmtNum(r.rvol), s: r => r.rvol }, { h: "Avg20 vol", f: r => r.avg20_volume == null ? "—" : fmtInt(Math.round(r.avg20_volume)), s: r => r.avg20_volume },
      { h: "Buy/sell pressure (est.)", f: r => fmtNum(r.metrics.close_location), s: r => r.metrics.close_location }, { h: "CMF20", f: r => fmtNum(r.metrics.cmf20), s: r => r.metrics.cmf20 }, { h: "MFI14", f: r => fmtNum(r.metrics.mfi14, 1), s: r => r.metrics.mfi14 },
      { h: "Candidate", f: r => r.is_candidate ? "yes" : "eligible" },
      { h: "", f: r => btn("+watch", () => addWatch(r.symbol, "")) },
    ], data.rows);
  }

  async function loadIntraday() {
    const data = await api("/api/intraday");
    $("intra-meta").textContent = data.run ? `Data through ${both(data.run.data_through)} · feed ${data.run.feed} · realtime=false · tracking ${data.tracked.length}` : `Tracking ${data.tracked.length} symbols; no intraday scan yet.`;
    table($("intra-table"), [
      { h: "#", k: "rank" }, { h: "Symbol", l: 1, f: r => symLink(r.symbol), s: r => r.symbol }, { h: "Bar (ET/NZ)", l: 1, f: r => both(r.metrics.bar_ts), s: r => r.metrics.bar_ts },
      { h: "Price", f: r => fmtNum(r.price), s: r => r.price }, { h: "5m vol", f: r => fmtInt(r.volume), s: r => r.volume },
      { h: "Slot RVOL", f: r => fmtNum(r.metrics.rvol_slot), s: r => r.metrics.rvol_slot }, { h: "Spike", f: r => fmtNum(r.metrics.spike), s: r => r.metrics.spike },
      { h: "Mom 15m", f: r => fmtPct(r.metrics.momentum_15m), c: r => cls(r.metrics.momentum_15m), s: r => r.metrics.momentum_15m },
      { h: "Buy/sell pressure (est.)", f: r => fmtNum(r.metrics.close_location), s: r => r.metrics.close_location }, { h: "CMF20", f: r => fmtNum(r.metrics.cmf20), s: r => r.metrics.cmf20 }, { h: "MFI14", f: r => fmtNum(r.metrics.mfi14, 1), s: r => r.metrics.mfi14 },
      { h: "Eligible", f: r => r.eligible ? "yes" : "no" },
    ], data.rows);
  }

  async function loadAlerts() {
    const q = new URLSearchParams();
    if ($("al-sym").value) q.set("symbol", $("al-sym").value.toUpperCase());
    if ($("al-kind").value) q.set("kind", $("al-kind").value);
    if ($("al-q").value) q.set("quality", $("al-q").value);
    if ($("al-sup").checked) q.set("include_suppressed", "true");
    const data = await api("/api/alerts?" + q);
    table($("al-table"), [
      { h: "Created", l: 1, f: r => both(r.created_at), s: r => r.created_at }, { h: "Symbol", l: 1, f: r => symLink(r.symbol), s: r => r.symbol }, { h: "Kind", l: 1, k: "kind" },
      { h: "Session", k: "session_date" }, { h: "Score", f: r => fmtNum(r.score), s: r => r.score }, { h: "Quality", k: "quality" }, { h: "Feed", f: r => r.feed + (r.realtime ? "" : " (delayed)") },
      { h: "", f: r => btn(r.suppressed ? "unsuppress" : "suppress", async () => { await api(`/api/alerts/${r.id}/suppress`, { method: "POST", body: JSON.stringify({ suppressed: !r.suppressed }) }); loadAlerts(); }) },
    ], data.alerts);
  }

  async function addWatch(sym, note) { await api("/api/watchlist", { method: "POST", body: JSON.stringify({ symbol: sym, note }) }); loadWatchlist(); }
  async function loadWatchlist() {
    const data = await api("/api/watchlist");
    table($("wl-table"), [
      { h: "Symbol", l: 1, f: r => symLink(r.symbol), s: r => r.symbol }, { h: "Name", l: 1, f: r => r.name || "" }, { h: "Last close", f: r => fmtNum(r.last_close), s: r => r.last_close },
      { h: "Session", f: r => r.last_session || "—" }, { h: "Note", l: 1, k: "note" }, { h: "Added", f: r => both(r.added_at), s: r => r.added_at },
      { h: "", f: r => btn("remove", async () => { await api("/api/watchlist/" + r.symbol, { method: "DELETE" }); loadWatchlist(); }) },
    ], data.watchlist);
  }

  async function loadEvaluation() {
    const data = await api("/api/evaluation");
    const rep = data.report;
    if (!rep || rep.error) { $("ev-meta").textContent = rep ? rep.error : data.note; table($("ev-table"), [], []); return; }
    const r = rep.signal_range;
    $("ev-meta").textContent = `Signals ${r.start} → ${r.end} (${r.sessions} sessions, ET) · ${rep.symbols_scanned} symbols · entry next open, exit close after h sessions · updated ${both(rep.generated_at)}`;
    const rows = [];
    const groups = [["Candidates (all)", rep.candidates.all], ["Candidates up-move", rep.candidates.up], ["Candidates down-move", rep.candidates.down], ["Baseline: all eligible", rep.baseline_eligible]];
    groups.forEach(([g, byH]) => rep.horizons_sessions.forEach(h => rows.push({ group: g, h, ...byH[String(h)] })));
    table($("ev-table"), [
      { h: "Group", l: 1, k: "group" }, { h: "Horizon (sessions)", k: "h" }, { h: "Signals", f: r => fmtInt(r.n), s: r => r.n },
      { h: "Mean return", f: r => fmtPct(r.mean), c: r => cls(r.mean), s: r => r.mean },
      { h: "Median", f: r => fmtPct(r.median), c: r => cls(r.median), s: r => r.median },
      { h: "Hit rate (>0)", f: r => fmtPct(r.hit_rate), s: r => r.hit_rate }, { h: "Stdev", f: r => fmtPct(r.stdev), s: r => r.stdev },
    ], rows);
    const ul = $("ev-limits"); ul.textContent = "";
    (rep.limitations || []).forEach(t => { const li = document.createElement("li"); li.textContent = t; ul.appendChild(li); });
  }

  function drawChart(bars) {
    const svg = $("chart"); svg.textContent = "";
    if (!bars.length) return;
    const W = 800, H = 300, ph = 200, ns = "http://www.w3.org/2000/svg";
    const hi = Math.max(...bars.map(b => b.high)), lo = Math.min(...bars.map(b => b.low)), vmax = Math.max(...bars.map(b => b.volume)) || 1;
    const x = i => (i + 0.5) * W / bars.length, y = p => hi === lo ? ph / 2 : 10 + (hi - p) / (hi - lo) * (ph - 20);
    const bw = Math.max(1, W / bars.length - 1);
    bars.forEach((b, i) => { const r = document.createElementNS(ns, "rect"); const h = b.volume / vmax * 80; r.setAttribute("x", x(i) - bw / 2); r.setAttribute("y", H - h); r.setAttribute("width", bw); r.setAttribute("height", h); r.setAttribute("class", "vol"); svg.appendChild(r); });
    const path = document.createElementNS(ns, "path"); path.setAttribute("d", bars.map((b, i) => (i ? "L" : "M") + x(i).toFixed(1) + "," + y(b.close).toFixed(1)).join(" ")); path.setAttribute("class", "price"); svg.appendChild(path);
    [[hi, 14], [lo, ph - 4]].forEach(([v, yy]) => { const t = document.createElementNS(ns, "text"); t.setAttribute("x", 4); t.setAttribute("y", yy); t.textContent = fmtNum(v); svg.appendChild(t); });
  }

  async function showSymbol(sym) {
    switchTab("symbol"); $("sym-in").value = sym;
    const data = await api(`/api/symbols/${encodeURIComponent(sym)}/bars?timeframe=${$("sym-tf").value}&limit=${$("sym-tf").value === "1Day" ? 250 : 400}`);
    $("sym-meta").textContent = data.meta ? `${data.meta.symbol} — ${data.meta.name} · ${data.meta.classification} · ${data.meta.active ? "active" : "archived/delisted"}` : "Unknown symbol.";
    drawChart(data.bars);
    table($("sym-table"), [
      { h: data.timeframe === "1Day" ? "Session (ET)" : "Bar start (ET/NZ)", l: 1, f: r => data.timeframe === "1Day" ? r.session_date : both(r.ts) }, { h: "Open", f: r => fmtNum(r.open) }, { h: "High", f: r => fmtNum(r.high) },
      { h: "Low", f: r => fmtNum(r.low) }, { h: "Close", f: r => fmtNum(r.close) }, { h: "Volume", f: r => fmtInt(r.volume) }, { h: "Feed", k: "feed" },
    ], data.bars.slice().reverse().slice(0, 100));
  }

  function renderStatus(st) {
    displayTz = st.display_tz || displayTz; $("tzname").textContent = displayTz;
    const lag = st.intraday_data_lag_minutes;
    const b = $("feedbadge");
    b.textContent = `${st.feed.toUpperCase()} delayed ≥${st.feed_delay_minutes}m · realtime=false` + (lag !== null ? ` · intraday lag ${lag}m` : "");
    b.classList.toggle("stale", lag !== null && lag > st.feed_delay_minutes + 60);
    $("status-pre").textContent = JSON.stringify(st, null, 2);
  }
  async function loadStatus() { renderStatus(await api("/api/status")); }

  function connectWs() {
    if (ws) ws.close();
    ws = new WebSocket((location.protocol === "https:" ? "wss://" : "ws://") + location.host + "/ws");
    ws.onopen = () => ws.send(JSON.stringify({ token }));
    ws.onmessage = (e) => { const m = JSON.parse(e.data); if (m.type === "snapshot") { renderStatus(m.status); refreshActive(); } };
    ws.onclose = (e) => { if (token && e.code !== 4401) setTimeout(connectWs, 30000); };
  }

  const loaders = { candidates: loadCandidates, intraday: loadIntraday, alerts: loadAlerts, watchlist: loadWatchlist, evaluation: loadEvaluation, status: loadStatus, symbol: () => {} };
  let active = "candidates";
  function switchTab(name) {
    active = name;
    document.querySelectorAll("nav button").forEach(b => b.classList.toggle("active", b.dataset.tab === name));
    document.querySelectorAll(".tab").forEach(s => s.classList.toggle("hidden", s.id !== "tab-" + name));
  }
  function refreshActive() { if (active !== "symbol") loaders[active]().catch(err => console.warn(err)); }

  function logout() { token = ""; sessionStorage.removeItem(TZ_KEY); if (ws) ws.close(); ["tabs", "main", "logout"].forEach(i => $(i).classList.add("hidden")); $("login").classList.remove("hidden"); }
  async function start() {
    try { await loadStatus(); } catch (e) { return; }
    $("login").classList.add("hidden"); ["tabs", "main", "logout"].forEach(i => $(i).classList.remove("hidden"));
    refreshActive(); connectWs();
  }

  $("loginform").addEventListener("submit", (e) => { e.preventDefault(); token = $("token").value; sessionStorage.setItem(TZ_KEY, token); $("token").value = ""; start(); });
  $("logout").addEventListener("click", logout);
  document.querySelectorAll("nav button").forEach(b => b.addEventListener("click", () => { switchTab(b.dataset.tab); refreshActive(); }));
  $("cand-load").addEventListener("click", loadCandidates);
  $("al-load").addEventListener("click", loadAlerts);
  $("wl-form").addEventListener("submit", (e) => { e.preventDefault(); addWatch($("wl-sym").value.toUpperCase(), $("wl-note").value); $("wl-sym").value = ""; $("wl-note").value = ""; });
  $("sym-form").addEventListener("submit", (e) => { e.preventDefault(); showSymbol($("sym-in").value.toUpperCase()); });
  document.querySelectorAll("button[data-csv]").forEach(b => b.addEventListener("click", () => exportCsv($(b.dataset.csv), b.dataset.name)));
  // Theme: auto (follows the device) -> light -> dark. Remembered per browser when storage is available.
  const THEME_KEY = "scanner.theme";
  const applyTheme = (t) => { if (t === "auto") delete document.documentElement.dataset.theme; else document.documentElement.dataset.theme = t; $("theme").textContent = "Theme: " + t; };
  let theme = "auto"; try { theme = localStorage.getItem(THEME_KEY) || "auto"; } catch (e) { /* storage blocked */ }
  applyTheme(theme);
  $("theme").addEventListener("click", () => { theme = { auto: "light", light: "dark", dark: "auto" }[theme] || "auto"; applyTheme(theme); try { localStorage.setItem(THEME_KEY, theme); } catch (e) { /* ignore */ } });
  $("tzname").textContent = displayTz;
  if (token) start();
})();
