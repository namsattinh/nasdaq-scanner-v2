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
  // Direction is never shown by colour alone.
  const arrowPct = (v) => v === null || v === undefined ? "—" : (v > 0 ? "▲ " : v < 0 ? "▼ " : "■ ") + fmtPct(v);
  const FLASH_KEY = "scanner.flash";
  const flashOn = () => { try { return localStorage.getItem(FLASH_KEY) !== "off"; } catch (e) { return true; } };

  async function api(path, opts = {}) {
    const r = await fetch(path, { ...opts, headers: { "Authorization": "Bearer " + token, "Content-Type": "application/json", ...(opts.headers || {}) } });
    if (r.status === 401) { logout(); throw new Error("unauthorized"); }
    if (!r.ok) {
      let d = ""; try { d = (await r.json()).detail; } catch (e) { /* not JSON */ }
      const err = new Error(typeof d === "string" && d ? d : "HTTP " + r.status); err.status = r.status; throw err;
    }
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
  // Smart Value Flash: remember the last value per table|symbol|metric; on a DATA refresh (not sort/filter)
  // a changed cell flashes blue (up) or red (down) for ~600 ms. First load and null<->value never flash.
  const prevVals = new Map();
  function flashClass(el, r, c, fresh) {
    if (!c.fk || !r || !r.symbol) return null;
    const raw = c.s ? c.s(r) : r[c.k];
    if (typeof raw !== "number" || !Number.isFinite(raw)) { return null; }
    const key = `${el.id}|${r.symbol}|${c.fk}`, old = prevVals.get(key);
    prevVals.set(key, raw);
    if (!fresh || old === undefined || old === raw || !flashOn()) return null;
    return raw > old ? "flash-up" : "flash-down";
  }
  function table(el, cols, rows, fresh = true) {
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
        const go = () => { st.desc = st.sortCol === i ? !st.desc : true; st.sortCol = i; table(el, st.cols, st.rows, false); };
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
        const fl = flashClass(el, r, c, fresh); if (fl) td.classList.add(fl);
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
      { h: "Price", f: r => fmtNum(r.price), s: r => r.price, fk: "price" }, { h: "Change", f: r => arrowPct(r.change_pct), c: r => cls(r.change_pct), s: r => r.change_pct, fk: "change" },
      { h: "Volume", f: r => fmtInt(r.volume), s: r => r.volume, fk: "volume" }, { h: "RVOL", f: r => fmtNum(r.rvol), s: r => r.rvol, fk: "rvol" }, { h: "Avg20 vol", f: r => r.avg20_volume == null ? "—" : fmtInt(Math.round(r.avg20_volume)), s: r => r.avg20_volume },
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
      { h: "Price", f: r => fmtNum(r.price), s: r => r.price, fk: "price" }, { h: "5m vol", f: r => fmtInt(r.volume), s: r => r.volume, fk: "volume" },
      { h: "Slot RVOL", f: r => fmtNum(r.metrics.rvol_slot), s: r => r.metrics.rvol_slot, fk: "rvol" }, { h: "Spike", f: r => fmtNum(r.metrics.spike), s: r => r.metrics.spike, fk: "spike" },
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

  // ---- Trade Ideas (0.13.0): exclusive BUY / SELL / HOLD / WATCH from the persisted backend states.
  const SYM = { BUY: "▲", SELL: "▼", HOLD: "●", WATCH: "◆", "BUY WATCH": "◆", "SELL WATCH": "◆" };
  const keyOf = (d) => d.toLowerCase().replace(" ", "_");
  let ideasDecision = "BUY", ideasVersion = -1;
  const dec = (d, a) => { const s = document.createElement("span"); s.className = "d-" + d; s.textContent = `${SYM[d] || ""} ${a || d}`; return s; };
  async function loadIdeas() {
    const mode = $("ideas-exp").checked ? "experimental" : "validated";
    const r = await api(`/api/ideas?horizon=${$("ideas-h").value}&mode=${mode}&limit=${$("ideas-n").value}`);
    ideasVersion = r.version;
    const chips = $("ideas-chips"); chips.textContent = "";
    ["BUY", "SELL", "HOLD", "BUY WATCH", "SELL WATCH"].forEach(d => {
      const b = btn(`${SYM[d]} ${d} ${r.counts[keyOf(d)] ?? 0}`, () => { ideasDecision = d; loadIdeas(); });
      b.className = "d-" + d.split(" ")[0] + (d === ideasDecision ? " active" : ""); chips.appendChild(b);
    });
    const v = r.validation.status[ideasDecision.split(" ").pop().toLowerCase()] || {};
    $("ideas-meta").textContent = `Mode ${r.mode} · validation (${r.horizon}): ${v.verdict || "—"} · last evaluation ${both(r.evaluated_at)} · ` +
      `session ${r.session_date || "—"} ET · est. round trip ${fmtPct(r.costs.round_trip_pct)} (assumed Sharesies fee + FX + slippage)` +
      (r.portfolio.warning ? " · " + r.portfolio.warning : "") + (r.empty_reason ? " · " + r.empty_reason : "");
    table($("ideas-table"), [
      { h: "#", k: "rank" }, { h: "Symbol", l: 1, f: x => symLink(x.symbol), s: x => x.symbol }, { h: "Name", l: 1, f: x => x.name || "" },
      { h: "State", l: 1, f: x => dec(x.decision, x.action), s: x => x.decision },
      { h: "Price", f: x => fmtNum(x.price), s: x => x.price, fk: "price" }, { h: "Change", f: x => arrowPct(x.change_pct), s: x => x.change_pct, fk: "chg" },
      { h: "Strength", f: x => fmtNum(x.decision === "SELL" ? x.bearish : x.bullish, 0), s: x => x.decision === "SELL" ? x.bearish : x.bullish },
      { h: "×N vs normal", f: x => x.ratio != null ? fmtNum(x.ratio, 1) + "× " + (x.ratio_kind || "") : "—", s: x => x.ratio, fk: "ratio" },
      { h: "Risk", f: x => x.risk_level || "—", s: x => x.risk },
      { h: "Exp. net", f: x => x.official && x.expected_net_return != null ? arrowPct(x.expected_net_return) : "—", s: x => x.expected_net_return },
      { h: "P/L", f: x => x.unrealised_pct != null ? arrowPct(x.unrealised_pct) : "—", s: x => x.unrealised_pct },
      { h: "Since", f: x => both(x.first_detected), s: x => x.first_detected }, { h: "Data", f: x => both(x.data_through), s: x => x.data_through },
      { h: "Status", l: 1, f: x => [x.official ? "VALIDATED" : "EXPERIMENTAL", x.manual_watch ? "manual" : "", x.data_stale ? "data stale" : "", x.pending_exit ? `weakening ${x.pending_exit}/2` : ""].filter(Boolean).join(" · ") },
      { h: "Reason", l: 1, f: x => x.one_line || "" },
    ], r[keyOf(ideasDecision)] || []);
  }
  // Lightweight polling: the lists reload only when the backend's version changes.
  setInterval(async () => {
    if (!token || active !== "ideas" || !$("auto").checked) return;
    try { const v = await api("/api/ideas/version"); if (v.version !== ideasVersion) loadIdeas(); } catch (e) { /* offline: keep last data */ }
  }, 30000);
  ["ideas-h", "ideas-exp", "ideas-n"].forEach(id => $(id).addEventListener("change", () => loadIdeas().catch(err => console.warn(err))));

  // ---- Portfolio: holdings + Sharesies CSV upload (dry run preview, then import) + import history / undo.
  let pfCsv = null;
  async function loadPortfolio() {
    const p = await api("/api/portfolio");
    const t = p.totals;
    $("pf-meta").textContent = `Market value US$${fmtNum(t.market_value)} · unrealised US$${fmtNum(t.unrealised)} · realised US$${fmtNum(t.realised)} · ` +
      `fees US$${fmtNum(t.fees)} · confirmed ${both(p.confirmed_at)}${p.stale ? " (not recent: SELL/HOLD paused)" : ""}` + (p.problems.length ? " · ⚠ " + p.problems.join("; ") : "");
    table($("pf-table"), [
      { h: "Symbol", l: 1, f: x => symLink(x.symbol), s: x => x.symbol }, { h: "Market", l: 1, f: x => (x.market || "—") + (x.scanner_coverage ? "" : " (not scanned)") },
      { h: "Shares", f: x => fmtNum(x.shares, 4), s: x => x.shares }, { h: "Avg cost", f: x => fmtNum(x.avg_cost), s: x => x.avg_cost },
      { h: "Last", f: x => fmtNum(x.last_price), s: x => x.last_price, fk: "px" }, { h: "Value", f: x => fmtNum(x.market_value), s: x => x.market_value },
      { h: "Unrealised", f: x => x.unrealised_pct != null ? arrowPct(x.unrealised_pct) : "—", s: x => x.unrealised_pct },
      { h: "Realised", f: x => fmtNum(x.realised), s: x => x.realised }, { h: "Fees", f: x => fmtNum(x.fees), s: x => x.fees },
    ], p.positions.filter(x => x.held));
    const im = await api("/api/portfolio/imports");
    table($("pf-imports"), [
      { h: "#", k: "id" }, { h: "When", f: x => both(x.created_at), s: x => x.created_at }, { h: "New", k: "rows_added" },
      { h: "Duplicates", k: "duplicates" }, { h: "Skipped", k: "skipped" }, { h: "Status", l: 1, f: x => x.rolled_back_at ? "rolled back" : "active" },
      { h: "", f: x => x.rolled_back_at || !x.rows_added ? "" : btn("undo", async () => {
          if (!window.confirm(`Undo import #${x.id}? Its transactions are removed and Trade Ideas re-evaluated.`)) return;
          await api(`/api/portfolio/imports/${x.id}/rollback`, { method: "POST" }); loadPortfolio(); }) },
    ], im.imports);
  }
  $("pf-file").addEventListener("change", async () => {
    const f = $("pf-file").files[0]; if (!f) return;
    if (f.size > 2000000) { $("pf-preview").textContent = "File too large (max 2 MB)"; return; }
    pfCsv = await f.text();
    const r = await api("/api/portfolio/import", { method: "POST", body: JSON.stringify({ csv: pfCsv, dry_run: true }) });
    $("pf-preview").textContent = r.hint ? r.hint : r.missing_required.length ? "Missing columns: " + r.missing_required.join(", ") :
      `Checked: ${r.parsed} rows (${r.new_in_file} new), ${r.errors.length} skipped. Nothing imported yet.`;
    $("pf-import").disabled = !!(r.hint || r.missing_required.length || !r.parsed);
  });
  $("pf-import").addEventListener("click", async () => {
    if (!pfCsv) return;
    const r = await api("/api/portfolio/import", { method: "POST", body: JSON.stringify({ csv: pfCsv, dry_run: false }) });
    $("pf-preview").textContent = `Imported ${r.added} new transaction(s); ${r.duplicates_skipped} duplicate(s) skipped. Trade Ideas re-evaluated.`;
    $("pf-import").disabled = true; pfCsv = null; loadPortfolio();
  });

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

  async function loadBacktest() {
    const data = await api("/api/backtest");
    const rep = data.report;
    if (!rep) { $("bt-meta").textContent = data.note || "No backtest yet."; return; }
    const h = $("bt-h").value, cov = rep.coverage, se = rep.signal_evaluation, all = se.all_eligible[h] || {};
    $("bt-meta").textContent = `Run #${data.run.id} · computed ${both(rep.generated_at)} · signals ${cov.first_signal_session} → ${cov.last_signal_session} ` +
      `(${cov.signal_sessions} sessions, ${cov.symbols} symbols, ${fmtInt(cov.events)} events; ${fmtInt(cov.excluded_corporate_action)} excluded as likely splits). ` +
      `Past results only, net of costs. NOT a guarantee.`;
    const cand = (se.by_signal.daily_candidate || {})[h] || {}, st = rep.strategy;
    const card = (k, v) => `<div class="card"><div class="v">${v}</div><div class="k">${k}</div></div>`;
    $("bt-cards").innerHTML = [
      card("Candidate signals (n)", fmtInt(cand.n)), card(`Win rate, ${h}d`, cand.win_rate != null ? fmtPct(cand.win_rate) : "—"),
      card(`Average net, ${h}d`, arrowPct(cand.mean_net)), card(`Median net, ${h}d`, arrowPct(cand.median_net)),
      card("Profit factor", cand.profit_factor ?? "—"), card(`All eligible, ${h}d`, arrowPct(all.mean_net)),
      card("Strategy total return", arrowPct(st.total_return)), card("Strategy max drawdown", arrowPct(st.max_drawdown)),
    ].join("");
    const dim = $("bt-dim").value;
    let rows = [];
    if (dim === "by_signal") rows = Object.entries(se.by_signal).map(([g, v]) => ({ group: g, ...(v[h] || {}) }));
    else if (dim === "by_regime") rows = Object.entries(se.by_regime).map(([g, v]) => ({ group: g, ...(v[h] || {}) }));
    else if (dim === "combos") rows = Object.entries(se.top_combinations_5d).map(([g, v]) => ({ group: g, ...(v[h] || {}) }));
    else rows = Object.entries(se.by_dimension[dim] || {}).map(([g, v]) => ({ group: g, ...(v[h] || {}) }));
    const ci = (r) => r.mean_ci95 ? `${fmtPct(r.mean_ci95[0])} … ${fmtPct(r.mean_ci95[1])}` : "—";
    table($("bt-table"), [
      { h: "Group", l: 1, k: "group" }, { h: "n", f: r => fmtInt(r.n), s: r => r.n },
      { h: "Win rate", f: r => r.win_rate != null ? fmtPct(r.win_rate) : "—", s: r => r.win_rate },
      { h: "Mean net", f: r => arrowPct(r.mean_net), c: r => cls(r.mean_net), s: r => r.mean_net },
      { h: "95% CI (mean)", f: ci }, { h: "Median", f: r => arrowPct(r.median_net), s: r => r.median_net },
      { h: "Profit factor", f: r => r.profit_factor ?? "—", s: r => r.profit_factor },
      { h: "MFE / MAE", f: r => r.mfe_mean != null ? `${fmtPct(r.mfe_mean)} / ${fmtPct(r.mae_mean)}` : "—" },
      { h: "vs all eligible", f: r => arrowPct(r.excess_vs_all_eligible), c: r => cls(r.excess_vs_all_eligible), s: r => r.excess_vs_all_eligible },
      { h: "Sample", l: 1, f: r => r.insufficient_sample ? "too small (n<30)" : "ok" },
    ], rows, false);
    $("bt-rules").textContent = `${st.rules} Periods: ${st.periods}. Sharpe ${st.sharpe_annualised ?? "—"}, Sortino ${st.sortino_annualised ?? "—"} (benchmark Sharpe ${st.benchmark_sharpe_annualised ?? "—"}). ${st.note}`;
    drawLines($("bt-equity"), st.equity_curve.map(p => p.equity), st.equity_curve.map(p => p.benchmark));
    drawHist($("bt-dist"), se.distribution_5d_all_eligible);
    const wf = rep.score_analysis.walk_forward;
    const wrow = (part) => ({ part, ic: wf[part]?.[h === "1" || h === "10" ? h : "5"]?.ic_score, bands: wf[part]?.[h === "1" || h === "10" ? h : "5"]?.bands || {} });
    table($("bt-wf"), [
      { h: "Period", l: 1, k: "part" }, { h: "Score IC", f: r => r.ic ?? "—" },
      ...["0-20", "20-40", "40-60", "60-80", "80-100"].map(b => ({ h: `Score ${b}`, f: r => r.bands[b] ? `${arrowPct(r.bands[b].mean_net)} (n=${r.bands[b].n})` : "—" })),
    ], [wrow("in_sample"), wrow("out_of_sample")], false);
    $("bt-config").textContent = JSON.stringify({ config: rep.config, coverage: cov, integrity: rep.integrity, split_session: rep.score_analysis.split_session }, null, 2);
    const ul = $("bt-limits"); ul.textContent = "";
    (rep.limitations || []).concat([rep.score_analysis.note]).forEach(t => { const li = document.createElement("li"); li.textContent = t; ul.appendChild(li); });
  }

  function drawLines(svg, a, b) {
    svg.textContent = ""; if (!a.length) return;
    const ns = "http://www.w3.org/2000/svg", W = 800, H = 220, all = a.concat(b), hi = Math.max(...all), lo = Math.min(...all);
    const x = i => a.length === 1 ? W / 2 : i * W / (a.length - 1), y = v => hi === lo ? H / 2 : 10 + (hi - v) / (hi - lo) * (H - 20);
    [[b, "bm"], [a, "eq"]].forEach(([s, c]) => { const p = document.createElementNS(ns, "path"); p.setAttribute("d", s.map((v, i) => (i ? "L" : "M") + x(i).toFixed(1) + "," + y(v).toFixed(1)).join(" ")); p.setAttribute("class", c); svg.appendChild(p); });
    [["Strategy", "eq", 14], ["Benchmark (all eligible)", "bm", 28]].forEach(([t, c, yy]) => { const e = document.createElementNS(ns, "text"); e.setAttribute("x", 6); e.setAttribute("y", yy); e.textContent = t + (c === "eq" ? " ━" : " ┅"); svg.appendChild(e); });
  }

  function drawHist(svg, d) {
    svg.textContent = ""; if (!d || !d.counts || !d.counts.length) return;
    const ns = "http://www.w3.org/2000/svg", W = 800, H = 160, m = Math.max(...d.counts) || 1, bw = W / d.counts.length;
    d.counts.forEach((c, i) => { const r = document.createElementNS(ns, "rect"); const h = c / m * (H - 20); r.setAttribute("x", i * bw + 1); r.setAttribute("y", H - h); r.setAttribute("width", Math.max(1, bw - 2)); r.setAttribute("height", h); r.setAttribute("class", d.edges[i] < 0 ? "neg" : "bar"); svg.appendChild(r); });
    const t = document.createElementNS(ns, "text"); t.setAttribute("x", 6); t.setAttribute("y", 14); t.textContent = `${(d.edges[0] * 100).toFixed(0)}% … ${((d.edges[d.edges.length - 1] + d.width) * 100).toFixed(0)}% (tails: ${d.below} below, ${d.above} above)`; svg.appendChild(t);
  }

  async function loadAbout() {
    const m = await api("/api/market");
    $("ab-year").textContent = Math.max(2026, new Date().getFullYear());
    $("ab-version").textContent = `Backend version ${m.version} · web dashboard served by the same backend`;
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
    ws.onmessage = (e) => {
      const m = JSON.parse(e.data);
      if (m.type === "snapshot") {
        renderStatus(m.status); setConn(true); nextAt = Date.now() + 30000;
        if ($("auto").checked && active !== "backtest" && active !== "about") refreshActive();
      }
    };
    ws.onclose = (e) => { setConn(false); if (token && e.code !== 4401) setTimeout(connectWs, 30000); };
  }

  // Connection badge + countdown to the next server snapshot (every 30 s). 30 s refresh != realtime data.
  let nextAt = null;
  function setConn(ok) { const c = $("conn"); c.textContent = ok ? "● connected" : "● reconnecting"; c.classList.toggle("stale", !ok); }
  setInterval(() => {
    const c = $("countdown");
    if (!$("auto").checked) { c.textContent = "auto refresh off"; return; }
    c.textContent = nextAt ? `next refresh ${Math.max(0, Math.round((nextAt - Date.now()) / 1000))}s` : "";
  }, 1000);
  $("auto").addEventListener("change", () => { try { localStorage.setItem("scanner.auto", $("auto").checked ? "on" : "off"); } catch (e) { /* ignore */ } });
  try { $("auto").checked = localStorage.getItem("scanner.auto") !== "off"; } catch (e) { /* ignore */ }
  ["bt-h", "bt-dim"].forEach(id => $(id).addEventListener("change", () => loadBacktest().catch(err => console.warn(err))));

  const loaders = { ideas: loadIdeas, portfolio: loadPortfolio, candidates: loadCandidates, intraday: loadIntraday, alerts: loadAlerts, watchlist: loadWatchlist, evaluation: loadEvaluation, backtest: loadBacktest, about: loadAbout, status: loadStatus, settings: loadSettings, symbol: () => {} };
  let active = "candidates";
  function switchTab(name) {
    active = name;
    document.querySelectorAll("nav button").forEach(b => b.classList.toggle("active", b.dataset.tab === name));
    document.querySelectorAll(".tab").forEach(s => s.classList.toggle("hidden", s.id !== "tab-" + name));
  }
  function refreshActive() { if (active !== "symbol") loaders[active]().catch(err => console.warn(err)); }

  function logout() {
    if (token) fetch("/api/auth/logout", { method: "POST", headers: { "Authorization": "Bearer " + token } }).catch(() => {});
    token = ""; me = null; sessionStorage.removeItem(TZ_KEY); if (ws) ws.close(); ["tabs", "main", "logout"].forEach(i => $(i).classList.add("hidden")); $("login").classList.remove("hidden"); }
  async function start() {
    try { await loadStatus(); me = await api("/api/auth/me"); } catch (e) { return; }
    $("login").classList.add("hidden"); ["tabs", "main", "logout"].forEach(i => $(i).classList.remove("hidden"));
    refreshActive(); connectWs();
  }

  // ---- Sign-in: named account (default) or the access token (first set-up / Android token).
  let me = null;
  $("loginform").addEventListener("submit", async (e) => {
    e.preventDefault(); $("lg-err").textContent = "";
    try {
      const r = await fetch("/api/auth/login", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username: $("lg-user").value.trim(), password: $("lg-pass").value }) });
      let j = {}; try { j = await r.json(); } catch (x) { /* empty */ }
      if (!r.ok) { $("lg-err").textContent = typeof j.detail === "string" ? j.detail : "Đăng nhập thất bại (HTTP " + r.status + ")"; return; }
      token = j.token; sessionStorage.setItem(TZ_KEY, token); $("lg-pass").value = ""; start();
    } catch (x) { $("lg-err").textContent = "Không kết nối được máy chủ."; }
  });
  $("tokenform").addEventListener("submit", (e) => { e.preventDefault(); token = $("token").value; sessionStorage.setItem(TZ_KEY, token); $("token").value = ""; start(); });
  $("lg-use-token").addEventListener("click", (e) => { e.preventDefault(); $("loginform").classList.add("hidden"); $("tokenform").classList.remove("hidden"); $("token").focus(); });
  $("lg-use-account").addEventListener("click", (e) => { e.preventDefault(); $("tokenform").classList.add("hidden"); $("loginform").classList.remove("hidden"); $("lg-user").focus(); });
  // Show / hide password buttons
  document.querySelectorAll(".pwtoggle").forEach(b => b.addEventListener("click", () => {
    const inp = $(b.dataset.for); const show = inp.type === "password";
    inp.type = show ? "text" : "password"; b.textContent = show ? "Ẩn" : "Hiện";
    b.setAttribute("aria-label", show ? "Ẩn mật khẩu" : "Hiện mật khẩu"); b.setAttribute("aria-pressed", String(show));
  }));
  // ---- Settings: current account, change password, accounts list + create (admins only)
  const roleVi = (r) => r === "admin" ? "Quản trị" : "Thành viên";
  async function loadSettings() {
    if (!me) me = await api("/api/auth/me");
    $("st-me").textContent = me.kind === "token" ? "Đang dùng mã truy cập (quyền quản trị). Hãy tạo tài khoản bên dưới rồi đăng nhập bằng tài khoản."
      : `${me.username} · ${roleVi(me.role)}`;
    $("pw-form").classList.toggle("hidden", me.kind !== "account");
    $("acct-admin").classList.toggle("hidden", me.role !== "admin");
    if (me.role === "admin") await loadAccounts();
  }
  async function loadAccounts() {
    const r = await api("/api/accounts");
    table($("acct-table"), [
      { h: "Tên đăng nhập", k: "username", l: true },
      { h: "Vai trò", f: a => roleVi(a.role) },
      { h: "Tạo lúc", f: a => both(a.created_at), s: a => a.created_at },
      { h: "Tạo bởi", k: "created_by" },
      { h: "Đăng nhập gần nhất", f: a => a.last_login_at ? both(a.last_login_at) : "chưa", s: a => a.last_login_at },
      { h: "", f: a => btn("Đổi mật khẩu", () => { $("rp-user").value = String(a.id); $("rp-pass").focus(); }) },
      { h: "", f: a => (me && me.kind === "account" && me.username.toLowerCase() === a.username.toLowerCase()) ? "(bạn)" : btn("Xoá", async () => {
          if (!confirm(`Xoá tài khoản "${a.username}"? Người này sẽ bị đăng xuất ngay.`)) return;
          try { await api("/api/accounts/" + a.id, { method: "DELETE" }); } catch (x) { alert(x.message); }
          loadAccounts();
        }) },
    ], r.accounts);
    const sel = $("rp-user"), prev = sel.value; sel.textContent = "";
    r.accounts.forEach(a => { const o = document.createElement("option"); o.value = String(a.id); o.textContent = a.username; sel.appendChild(o); });
    if (prev && r.accounts.some(a => String(a.id) === prev)) sel.value = prev;
  }
  $("rp-form").addEventListener("submit", async (e) => {
    e.preventDefault(); $("rp-msg").textContent = "";
    const name = $("rp-user").selectedOptions[0] ? $("rp-user").selectedOptions[0].textContent : "";
    try {
      await api("/api/accounts/" + $("rp-user").value + "/password", { method: "POST", body: JSON.stringify({ password: $("rp-pass").value }) });
      $("rp-msg").textContent = `Đã đổi mật khẩu cho "${name}". Tài khoản này đã bị đăng xuất ở các thiết bị khác.`; $("rp-pass").value = "";
    } catch (x) { $("rp-msg").textContent = "Lỗi: " + x.message; }
  });
  $("acct-form").addEventListener("submit", async (e) => {
    e.preventDefault(); $("ac-msg").textContent = "";
    try {
      const a = await api("/api/accounts", { method: "POST", body: JSON.stringify({ username: $("ac-user").value.trim(), password: $("ac-pass").value, role: $("ac-role").value }) });
      $("ac-msg").textContent = `Đã tạo tài khoản "${a.username}".`; $("ac-user").value = ""; $("ac-pass").value = ""; loadAccounts();
    } catch (x) { $("ac-msg").textContent = "Lỗi: " + x.message; }
  });
  $("pw-form").addEventListener("submit", async (e) => {
    e.preventDefault(); $("pw-msg").textContent = "";
    try {
      await api("/api/auth/password", { method: "POST", body: JSON.stringify({ current: $("pw-cur").value, new: $("pw-new").value }) });
      $("pw-msg").textContent = "Đã đổi mật khẩu. Các thiết bị khác đã bị đăng xuất."; $("pw-cur").value = ""; $("pw-new").value = "";
    } catch (x) { $("pw-msg").textContent = "Lỗi: " + x.message; }
  });
  $("logout").addEventListener("click", logout);
  document.querySelectorAll("nav button").forEach(b => b.addEventListener("click", () => { switchTab(b.dataset.tab); refreshActive(); }));
  $("cand-load").addEventListener("click", loadCandidates);
  $("al-load").addEventListener("click", loadAlerts);
  $("wl-form").addEventListener("submit", (e) => { e.preventDefault(); addWatch($("wl-sym").value.toUpperCase(), $("wl-note").value); $("wl-sym").value = ""; $("wl-note").value = ""; });
  $("sym-form").addEventListener("submit", (e) => { e.preventDefault(); showSymbol($("sym-in").value.toUpperCase()); });
  document.querySelectorAll("button[data-csv]").forEach(b => b.addEventListener("click", () => exportCsv($(b.dataset.csv), b.dataset.name)));
  // Theme: auto (follows the device) -> light -> dark. Remembered per browser when storage is available.
  const THEME_KEY = "scanner.theme";
  const applyTheme = (t) => { document.documentElement.dataset.theme = t; $("theme").textContent = "Theme: " + t; };
  let theme = "dark"; try { theme = localStorage.getItem(THEME_KEY) || "dark"; } catch (e) { /* storage blocked */ }
  applyTheme(theme);
  $("theme").addEventListener("click", () => { theme = { dark: "light", light: "auto", auto: "dark" }[theme] || "dark"; applyTheme(theme); try { localStorage.setItem(THEME_KEY, theme); } catch (e) { /* ignore */ } });
  $("tzname").textContent = displayTz;
  if (token) start();
})();
