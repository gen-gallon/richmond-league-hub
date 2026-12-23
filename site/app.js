"use strict";

const $ = (sel) => document.querySelector(sel);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmt = (n, d = 2) => (n == null ? "–" : Number(n).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d }));
const rec = (w, l, t) => `${w}-${l}${t ? "-" + t : ""}`;
const cache = {};

async function getJSON(path) {
  if (!cache[path]) {
    cache[path] = fetch(path, { cache: "no-cache" }).then((r) => {
      if (!r.ok) throw new Error(`${path}: ${r.status}`);
      return r.json();
    });
  }
  return cache[path];
}

const state = { index: null, history: null, owners: {}, eras: new Set(), sort: {}, draftPos: "", draftOwner: "" };
const ownerName = (id) => state.owners[id]?.name ?? "Unknown";

// A cell is HTML, or [HTML, sort value] when the text itself doesn't sort properly.
const tables = {};
const cellHTML = (c) => (Array.isArray(c) ? c[0] : c);
const cellValue = (c) => (Array.isArray(c) ? c[1] : c);
const winPct = (w, l, t) => (w + l + t ? (w + t / 2) / (w + l + t) : null);

function sortedRows({ headers, rows }, sort) {
  if (!sort) return rows;
  const dir = sort.dir === "desc" ? -1 : 1;
  const blank = (v) => v == null || v === "";
  return [...rows].sort((x, y) => {
    const a = cellValue(x[sort.col]), b = cellValue(y[sort.col]);
    if (blank(a) || blank(b)) return blank(a) - blank(b);           // blanks always last
    if (headers[sort.col].num || typeof a === "number") return (a - b) * dir;
    return String(a).localeCompare(String(b), undefined, { sensitivity: "base" }) * dir;
  });
}

function tableInner(id) {
  const t = tables[id], { headers } = t;
  const sort = state.sort[id];
  const initial = headers.findIndex((h) => h.initial);
  const shown = sort ?? (initial >= 0 ? { col: initial, dir: headers[initial].initial } : null);
  const th = headers.map((h, i) => {
    const on = shown?.col === i;
    return `<th class="${h.num ? "num" : ""}"${on ? ` aria-sort="${shown.dir}ending"` : ""}>` +
      `<button class="sort" data-table="${id}" data-col="${i}">${esc(h.label)}${on ? (shown.dir === "desc" ? " ▼" : " ▲") : ""}</button></th>`;
  }).join("");
  const body = sortedRows(t, sort).map((r) => `<tr>${r.map((c, i) => `<td class="${headers[i].num ? "num" : ""} ${headers[i].cls ?? ""}">${cellHTML(c)}</td>`).join("")}</tr>`).join("");
  return `<thead><tr>${th}</tr></thead><tbody>${body}</tbody>`;
}

/* Sortable table. The chosen sort is remembered by id, so it survives changing era or season.
   Header options: num (right-aligned number), asc (first click sorts low to high),
   initial ("asc"/"desc": the order the rows already arrive in), cls (class for the cells). */
function table(id, headers, rows, cls = "") {
  tables[id] = { headers, rows };
  return `<div class="card scroll"><table id="t-${id}" class="${cls}">${tableInner(id)}</table></div>`;
}

// Table with a fixed order, for top-10 lists.
function plainTable(headers, rows) {
  const cls = (i) => (headers[i].num ? "num" : "");
  return `<div class="card scroll"><table><thead><tr>${headers.map((h, i) => `<th class="${cls(i)}">${esc(h.label)}</th>`).join("")}</tr></thead>` +
    `<tbody>${rows.map((r) => `<tr>${r.map((c, i) => `<td class="${cls(i)}">${c}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
}

document.addEventListener("click", (e) => {
  const btn = e.target.closest("button.sort");
  if (!btn) return;
  const { table: id, col: c } = btn.dataset, col = Number(c);
  const { headers } = tables[id], h = headers[col];
  const now = state.sort[id] ?? { col: headers.findIndex((x) => x.initial), dir: headers.find((x) => x.initial)?.initial };
  const first = h.num && !h.asc ? "desc" : "asc";
  state.sort[id] = { col, dir: now.col === col ? (now.dir === "desc" ? "asc" : "desc") : first };
  const el = $(`#t-${id}`);
  el.innerHTML = tableInner(id);
  el.querySelector(`button[data-col="${col}"]`).focus({ preventScroll: true });
});

// ---------------------------------------------------------------- Era filter
// state.eras holds the chosen era ids; empty means all years.
function yearSpans(years) {
  const spans = [];
  for (const y of [...years].sort((a, b) => a - b)) {
    if (spans.length && spans.at(-1)[1] === y - 1) spans.at(-1)[1] = y;
    else spans.push([y, y]);
  }
  return spans.map(([a, b]) => (a === b ? `${a}` : `${a}–${b}`)).join(", ");
}

function eraView() {
  const h = state.history;
  return state.eras.size ? h.views[h.eras.filter((e) => state.eras.has(e.id)).map((e) => e.id).join("+")] : h;
}

function eraBar() {
  const eras = state.history.eras;
  if (eras.length < 2) return "";
  const chosen = state.eras.size ? eras.filter((e) => state.eras.has(e.id)) : eras;
  const years = chosen.flatMap((e) => e.seasons);
  const btn = (id, label, on, small = "") => `<button data-era="${id}" aria-pressed="${on}">${esc(label)}${small ? ` <small>${small}</small>` : ""}</button>`;
  return `<div class="eras" role="group" aria-label="League era">${btn("", "All years", !state.eras.size)}` +
    eras.map((e) => btn(e.id, e.label, state.eras.has(e.id), yearSpans(e.seasons))).join("") +
    `</div><p class="muted era-note">Showing ${yearSpans(years)} (${years.length} season${years.length === 1 ? "" : "s"}). Pick one era or combine them.</p>`;
}

document.addEventListener("click", (e) => {
  const btn = e.target.closest(".eras button");
  if (!btn) return;
  const id = btn.dataset.era;
  if (!id) state.eras.clear();
  else if (!state.eras.delete(id)) state.eras.add(id);
  if (state.eras.size === state.history.eras.length) state.eras.clear();
  for (const tab of ["history", "h2h", "records"]) if (rendered.has(tab)) renderers[tab]();
  document.querySelector(`.tab:not([hidden]) .eras button[data-era="${id}"]`)?.focus({ preventScroll: true });
});

function teamCell(t) {
  return `<div class="team">${esc(t.name)}</div><div class="owner">${esc(t.owner_name)}</div>`;
}

const teamLine = (t) => [`<div title="${esc(`${t.name} · ${t.owner_name}`)}"><span class="team">${esc(t.name)}</span><span class="owner">${esc(t.owner_name)}</span></div>`, t.name];
const pts = (n) => [`<span class="full">${fmt(n)}</span><span class="short">${fmt(n, 0)}</span>`, n];
const streakValue = (s) => (s ? (s[0] === "W" ? 1 : s[0] === "L" ? -1 : 0) * Number(s.slice(1)) : null);
const recCell = (w, l, t) => [rec(w, l, t), winPct(w, l, t ?? 0)];
const textCell = (v) => [esc(v), v];

// ---------------------------------------------------------------- This season
function standingsTable(id, season, { final = false } = {}) {
  return table(id,
    [{ label: final ? "Finish" : "#", asc: true, initial: "asc" }, { label: "Team", cls: "teamline" }, { label: "W-L", num: true }, { label: "PF", num: true }, { label: "PA", num: true }, { label: final ? "Seed" : "Strk", num: true, asc: final }],
    season.standings.map((t) => [
      [final && t.rank === 1 ? `<span class="pill gold">Champ</span>` : esc(t.rank ?? ""), t.rank],
      teamLine(t),
      recCell(t.wins, t.losses, t.ties),
      pts(t.points_for),
      pts(t.points_against),
      final ? [esc(t.playoff_seed || ""), t.playoff_seed || null]
        : [t.streak ? `<span class="${t.streak[0]}">${esc(t.streak)}</span>` : "", streakValue(t.streak)],
    ]), "standings");
}

function matchupCards(season, week) {
  const byKey = Object.fromEntries(season.standings.map((t) => [t.team_key, t]));
  const ms = season.matchups.filter((m) => m.week === week);
  if (!ms.length) return `<p class="muted">No matchups for week ${week}.</p>`;
  return `<div class="grid">${ms.map((m) => {
    const rows = m.teams.map((s) => {
      const t = byKey[s.team_key] || { name: s.team_key, owner_name: "" };
      const win = m.winner_team_key === s.team_key;
      return `<div class="row ${win ? "win" : ""}"><div>${teamCell(t)}</div><div class="pts">${fmt(s.points)}</div></div>`;
    }).join("");
    const tag = m.is_playoffs ? (m.is_consolation ? "Consolation" : "Playoffs") : "";
    const live = m.status === "midevent" ? "Live" : m.status === "preevent" ? "Upcoming" : "Final";
    const proj = m.status !== "postevent" && m.teams.every((s) => s.projected != null)
      ? ` · Proj ${fmt(m.teams[0].projected, 1)}–${fmt(m.teams[1].projected, 1)}` : "";
    return `<div class="card matchup">${rows}<div class="meta">${live}${tag ? " · " + tag : ""}${proj}</div></div>`;
  }).join("")}</div>`;
}

function transactionsList(season, limit = 15) {
  const byKey = Object.fromEntries(season.standings.map((t) => [t.team_key, t]));
  const name = (k) => esc(byKey[k]?.name ?? "");
  const items = season.transactions.filter((t) => t.status === "successful").slice(0, limit).map((tx) => {
    const when = tx.timestamp ? new Date(tx.timestamp * 1000).toLocaleDateString(undefined, { month: "short", day: "numeric" }) : "";
    let desc;
    if (tx.type === "trade") {
      desc = `<b>Trade</b> ${name(tx.trader_team_key)} ⇄ ${name(tx.tradee_team_key)}: ` +
        tx.players.map((p) => `${esc(p.name)} → ${name(p.destination_team_key)}`).join(", ");
    } else {
      desc = tx.players.map((p) => p.action === "add"
        ? `<span class="W">+</span> ${esc(p.name)} <span class="muted">${esc(p.position ?? "")}</span> to ${name(p.destination_team_key)}${tx.faab_bid ? ` ($${tx.faab_bid})` : ""}`
        : `<span class="L">−</span> ${esc(p.name)} <span class="muted">${esc(p.position ?? "")}</span> from ${name(p.source_team_key)}`
      ).join("<br>");
    }
    return `<div class="tx"><div class="when">${when}</div>${desc}</div>`;
  });
  return items.length ? `<div class="card">${items.join("")}</div>` : `<p class="muted">No transactions yet.</p>`;
}

async function renderSeason() {
  const s = await getJSON(`data/seasons/${state.index.current_season}.json`);
  const weeks = [...new Set(s.matchups.map((m) => m.week))].sort((a, b) => a - b);
  const latest = weeks.at(-1);
  const el = $("#tab-season");
  el.innerHTML = `
    <h2>${s.season} Standings</h2>${standingsTable("current", s, { final: s.is_finished })}
    <h2>Matchups</h2>
    <div class="controls"><label for="week">Week</label>
      <select id="week">${weeks.map((w) => `<option ${w === latest ? "selected" : ""}>${w}</option>`).join("")}</select></div>
    <div id="matchups">${latest ? matchupCards(s, latest) : "<p class='muted'>No games yet.</p>"}</div>
    <h2>Recent Transactions</h2>${transactionsList(s)}`;
  $("#week")?.addEventListener("change", (e) => { $("#matchups").innerHTML = matchupCards(s, Number(e.target.value)); });
}

// ---------------------------------------------------------------- All-time
function renderHistory() {
  const h = eraView();
  const champs = h.champions.map((c) => `
    <div class="card champ" title="${esc(`${c.season}: ${ownerName(c.owner_id)}, ${c.team} (${c.record})${c.runner_up_team ? `, def. ${c.runner_up_team}` : ""}`)}">
      <div class="yr">${c.season} <span>${esc(ownerName(c.owner_id))}</span></div>
      <div class="won"><div>${esc(c.team)}</div><span class="muted">${esc(c.record)}</span></div>
      ${c.runner_up_team ? `<div class="owner">def. ${esc(c.runner_up_team)}</div>` : ""}</div>`).join("");
  const owners = table("owners",
    [{ label: "Owner" }, { label: "Yrs", num: true }, { label: "Titles", num: true, initial: "desc" }, { label: "Record", num: true },
     { label: "Win %", num: true }, { label: "Playoffs", num: true }, { label: "Playoff %", num: true }, { label: "Playoff W-L", num: true },
     { label: "Avg Finish", num: true, asc: true }, { label: "Pts/Game", num: true }],
    h.owners.map((o) => [
      [`<span class="team">${esc(o.name)}</span>`, o.name], o.seasons,
      [o.titles ? `<span class="pill gold">${o.titles}</span>` : "0", o.titles],
      recCell(o.wins, o.losses, o.ties), [fmt(o.win_pct, 3).replace(/^0/, ""), o.win_pct], o.playoffs,
      [o.playoff_pct == null ? "–" : `${fmt(o.playoff_pct * 100, 0)}%`, o.playoff_pct],
      recCell(o.playoff_wins, o.playoff_losses, 0), [fmt(o.avg_finish, 1), o.avg_finish], [fmt(o.ppg, 1), o.ppg],
    ])
  );
  $("#tab-history").innerHTML = `${eraBar()}<h2>Champions</h2><div class="champs">${champs || "<p class='muted'>No completed seasons yet.</p>"}</div>
    <h2>Owner Leaderboard</h2>${owners}
    <p class="muted">Record and points per game are regular season. Playoff % is playoff appearances divided by seasons played; the current season counts once its playoff teams are set. Playoff W-L excludes consolation games.</p>`;
}

// ---------------------------------------------------------------- Head-to-head
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : word === "loss" ? "es" : "s"}`;
const h2hSentence = (a, b, r) =>
  `${ownerName(a)} against ${ownerName(b)}: ${plural(r.w, "win")}, ${plural(r.l, "loss")}${r.t ? `, ${plural(r.t, "tie")}` : ""}`;

function h2hGrid(ids, h2h) {
  // Shade each cell by net wins (W − L): white = even, greener = better record, redder = worse.
  let maxNet = 1;
  for (const a of ids) for (const b of ids) {
    const r = a !== b && h2h[a]?.[b];
    if (r) maxNet = Math.max(maxNet, Math.abs(r.w - r.l));
  }
  const GREEN = [76, 160, 96], RED = [205, 82, 72];
  const shade = (t) => {                                    // t from -1 (red) to 1 (green)
    const c = t >= 0 ? GREEN : RED, k = Math.abs(t);
    return `rgb(${c.map((v) => Math.round(255 + (v - 255) * k)).join(",")})`;
  };
  const head = `<th class="rowh">Record of ↓ vs. →</th>` + ids.map((id) => `<th>${esc(ownerName(id))}</th>`).join("");
  const rows = ids.map((a) => `<tr><th class="rowh">${esc(ownerName(a))}<span class="full">’s record</span></th>` + ids.map((b) => {
    if (a === b) return `<td class="self"></td>`;
    const r = h2h[a]?.[b];
    if (!r) return `<td class="muted">–</td>`;
    const say = esc(h2hSentence(a, b, r));
    return `<td class="heat" tabindex="0" style="background:${shade((r.w - r.l) / maxNet)}" title="${say}" data-say="${say}">${rec(r.w, r.l, r.t)}</td>`;
  }).join("") + "</tr>").join("");
  return `<div class="h2h-block"><p class="h2h-say" aria-live="polite">Tap any box to see it spelled out here.</p>
    <div class="card scroll"><table class="h2h"><thead><tr>${head}</tr></thead><tbody>${rows}</tbody></table></div></div>`;
}

function renderH2H() {
  const h = eraView();
  const ids = h.owners.map((o) => o.owner_id).sort((a, b) => ownerName(a).localeCompare(ownerName(b)));
  $("#tab-h2h").innerHTML = `${eraBar()}
    <p class="muted">Each row is the record of the person on the left: their wins first, then their losses.<br>
      <span class="heat-key"><i style="background:rgb(76,160,96)"></i>person on the left is ahead <i style="background:#fff"></i>even <i style="background:rgb(205,82,72)"></i>person on the left is behind</span></p>
    <h2>Regular Season</h2>${h2hGrid(ids, h.h2h.regular)}
    <h2>Playoffs</h2>${h2hGrid(ids, h.h2h.playoffs)}
    <p class="muted">Consolation games are excluded. A dash means no games in the selected years.</p>`;
  const say = (e) => {
    const c = e.target.closest("td.heat");
    if (c) c.closest(".h2h-block").querySelector(".h2h-say").textContent = c.dataset.say;
  };
  document.querySelectorAll("#tab-h2h .h2h-block").forEach((g) => { g.addEventListener("click", say); g.addEventListener("focusin", say); });
}

// ---------------------------------------------------------------- Records
function renderRecords() {
  const r = eraView().records;
  const when = (w) => `${w.season} Wk ${w.week}${w.playoffs ? ` <span class="pill">Playoff</span>` : ""}`;
  const owner = (id) => esc(ownerName(id));
  const scoreTable = (rows) => plainTable([{ label: "Owner" }, { label: "Team" }, { label: "When" }, { label: "Pts", num: true }],
    rows.map((x) => [owner(x.owner_id), esc(x.team), when(x), `<b>${fmt(x.points)}</b>`]));
  const gameTable = (rows) => plainTable([{ label: "Winner" }, { label: "Loser" }, { label: "When" }, { label: "Score", num: true }, { label: "Margin", num: true }],
    rows.map((g) => [owner(g.winner_owner_id), owner(g.loser_owner_id), when(g), `${fmt(g.winner_points)}–${fmt(g.loser_points)}`, `<b>${fmt(g.margin)}</b>`]));
  const seasonHead = [{ label: "Owner" }, { label: "Team" }, { label: "Season" }];
  const seasonCells = (x) => [owner(x.owner_id), esc(x.team), x.season];
  const seasonTable = (rows) => plainTable([...seasonHead, { label: "W-L", num: true }, { label: "PF", num: true }, { label: "PPG", num: true }],
    rows.map((x) => [...seasonCells(x), rec(x.wins, x.losses, x.ties), fmt(x.points_for), fmt(x.ppg)]));
  const countTable = (label, key, rows) => rows.length ? plainTable([...seasonHead, { label, num: true }],
    rows.map((x) => [...seasonCells(x), `<b>${x[key]}</b>`])) : `<p class="muted">None in these seasons.</p>`;
  $("#tab-records").innerHTML = `${eraBar()}
    <h2 class="section">Season Records</h2>
    <h3>Best Regular Seasons</h3>${seasonTable(r.best_seasons)}
    <h3>Most Points in a Season</h3>${seasonTable(r.most_points_season)}
    <h3>Most Moves in a Season</h3>${countTable("Moves", "moves", r.most_moves_season)}
    <p class="muted">As counted by Yahoo: each player pickup, with or without a drop. Trades are separate.</p>
    <h3>Most Trades in a Season</h3>${countTable("Trades", "trades", r.most_trades_season)}
    <p class="muted">Top 10 shown. Ties go to the most recent season.</p>
    <h2 class="section">Single-Game Records</h2>
    <h3>Highest Single-Week Scores</h3>${scoreTable(r.high_scores)}
    <h3>Lowest Single-Week Scores</h3>${scoreTable(r.low_scores)}
    <h3>Biggest Blowouts</h3>${gameTable(r.blowouts)}
    <h3>Closest Games</h3>${gameTable(r.closest)}`;
}

// ---------------------------------------------------------------- Past seasons
const POSITIONS = { QB: "Quarterbacks", RB: "Running backs", WR: "Wide receivers", TE: "Tight ends", K: "Kickers", DEF: "Defenses" };
const DRAFT_TOP = 30;

// Yahoo's draft_type: "live" is Yahoo's own draft room; "self" was held offline and typed into Yahoo afterward.
const heldOffline = (season) => season.settings?.draft_type === "self";
// Yahoo's costs for offline auctions aren't the real bids, so show prices only when we have them from a draft sheet.
const pricesMissing = (season) => season.settings?.is_auction_draft && heldOffline(season) && !season.draft_price_source;

function draftNote(season) {
  if (!season.settings?.draft_type) return "";
  const detail = !heldOffline(season) ? "Held in Yahoo's draft room."
    : !season.settings.is_auction_draft ? "Picks were entered into Yahoo afterward."
    : season.draft_price_source ? `Prices from ${esc(season.draft_price_source)}.`
    : "Yahoo does not have the real prices.";
  return `<p class="muted"><span class="pill">${heldOffline(season) ? "Offline draft" : "Online draft"}</span> ${detail}</p>`;
}

// Auction years rank by price; snake years by pick order. Players listed at two positions count for both.
function draftTable(season, pos, ownerId) {
  const byKey = Object.fromEntries(season.standings.map((t) => [t.team_key, t]));
  const auction = season.settings?.is_auction_draft;
  const draft = season.draft.filter((d) => (!pos || (d.position ?? "").split(",").includes(pos))
      && (!ownerId || byKey[d.team_key]?.owner_id === ownerId))
    .sort((a, b) => (auction && (b.cost ?? 0) - (a.cost ?? 0)) || a.pick - b.pick).slice(0, DRAFT_TOP);
  if (!draft.length) return `<p class="muted">${season.draft.length ? "No players drafted at this position." : "No draft data."}</p>`;
  return table(auction ? "auction" : "snake",
    [{ label: auction ? "#" : "Pick", initial: "asc" }, { label: "Player" }, { label: "Pos" }, { label: "Team" }, { label: auction ? "Cost" : "Rd", num: true, asc: !auction }],
    draft.map((d, i) => [auction ? i + 1 : d.pick, textCell(d.name ?? d.player_key), textCell(d.position ?? ""), textCell(byKey[d.team_key]?.name ?? ""),
      auction ? [`$${d.cost ?? "?"}`, d.cost] : d.round]));
}

async function renderPastSeason(year) {
  const s = await getJSON(`data/seasons/${year}.json`);
  const options = Object.entries(POSITIONS).map(([k, label]) => `<option value="${k}" ${k === state.draftPos ? "selected" : ""}>${label}</option>`).join("");
  // The team filter follows the person from year to year, since team names change.
  const owner = s.standings.some((t) => t.owner_id === state.draftOwner) ? state.draftOwner : "";
  const teams = [...s.standings].sort((a, b) => a.owner_name.localeCompare(b.owner_name))
    .map((t) => `<option value="${esc(t.owner_id)}" ${t.owner_id === owner ? "selected" : ""}>${esc(`${t.owner_name} · ${t.name}`)}</option>`).join("");
  $("#past").innerHTML = `<h2>${s.season}: ${esc(s.name)}</h2>${standingsTable("past", s, { final: s.is_finished })}
    <h2>${s.settings?.is_auction_draft ? "Top Auction Prices" : "Top Draft Picks"}</h2>
    ${draftNote(s)}
    ${pricesMissing(s) ? "" : `<div class="controls"><label for="draft-pos">Show top ${DRAFT_TOP}</label>
      <select id="draft-pos"><option value="">All positions</option>${options}</select>
      <select id="draft-team" aria-label="Team"><option value="">All teams</option>${teams}</select></div>
    <div id="draft">${draftTable(s, state.draftPos, owner)}</div>`}`;
  const redraw = () => { $("#draft").innerHTML = draftTable(s, $("#draft-pos").value, $("#draft-team").value); };
  $("#draft-pos")?.addEventListener("change", (e) => { state.draftPos = e.target.value; redraw(); });
  $("#draft-team")?.addEventListener("change", (e) => { state.draftOwner = e.target.value; redraw(); });
}

function renderSeasons() {
  const years = [...state.index.seasons].reverse();
  $("#tab-seasons").innerHTML = `<div class="controls"><label for="season-pick">Season</label>
    <select id="season-pick">${years.map((y) => `<option>${y}</option>`).join("")}</select></div><div id="past"></div>`;
  $("#season-pick").addEventListener("change", (e) => renderPastSeason(e.target.value));
  renderPastSeason(years[0]);
}

// ---------------------------------------------------------------- Under construction
const underConstruction = (tab, title) => () => {
  $(`#tab-${tab}`).innerHTML = `<h2>${esc(title)}</h2><div class="card construction">🚧 Under construction</div>`;
};

// ---------------------------------------------------------------- Boot
const renderers = { season: renderSeason, history: renderHistory, h2h: renderH2H, records: renderRecords, seasons: renderSeasons,
  odds: underConstruction("odds", "Playoff Odds & Simulator"), auction: underConstruction("auction", "Auction Value Return") };
const rendered = new Set();

function show(tab) {
  document.querySelectorAll(".tabs button").forEach((b) => b.setAttribute("aria-selected", b.dataset.tab === tab));
  document.querySelectorAll(".tab").forEach((s) => (s.hidden = s.id !== `tab-${tab}`));
  if (!rendered.has(tab)) {
    rendered.add(tab);
    Promise.resolve(renderers[tab]()).catch(fail);
  }
  history.replaceState(null, "", `#${tab}`);
}

function fail(err) {
  const el = $("#error");
  el.hidden = false;
  el.textContent = `Couldn't load league data (${err.message}).`;
}

(async function init() {
  try {
    [state.index, state.history] = await Promise.all([getJSON("data/index.json"), getJSON("data/history.json")]);
  } catch (e) { return fail(e); }
  state.owners = Object.fromEntries(state.history.owners.map((o) => [o.owner_id, o]));
  $("#since").textContent = `Est. ${state.index.seasons[0]} · ${state.index.seasons.length} seasons`;
  $("#demo-banner").hidden = !state.index.demo;
  $("#updated").textContent = `Updated ${new Date(state.index.updated_at).toLocaleString()}.`;
  document.querySelectorAll(".tabs button").forEach((b) => b.addEventListener("click", () => show(b.dataset.tab)));
  const initial = location.hash.slice(1);
  show(renderers[initial] ? initial : "season");
})();
