"""Pull league data from Yahoo and write the JSON the static site reads.

Usage:
    python -m ingest.build            # refresh current season; backfill any missing past seasons
    python -m ingest.build --full     # re-pull every season, including cached finished ones

Environment:
    YAHOO_CLIENT_ID, YAHOO_CLIENT_SECRET, YAHOO_REFRESH_TOKEN   (required)
    YAHOO_LEAGUE_ID      league id in the current season (e.g. 8049)
    YAHOO_LEAGUE_KEY     optional full key (e.g. 461.l.8049); overrides YAHOO_LEAGUE_ID
"""
from __future__ import annotations

import argparse
import csv
import json
import logging
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import parse
from .client import YahooClient
from .history import MAP_COLUMNS, apply_owner_map, build_history_with_eras

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "site" / "data"
SEASONS = DATA / "seasons"
CONFIG = ROOT / "config"
log = logging.getLogger("ingest")
# Bump when season files need re-pulling for a new field (2: owner account ids from email).
DATA_VERSION = 2


def load_json(path: Path, default=None):
    return json.loads(path.read_text()) if path.exists() else default


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=1, sort_keys=False) + "\n")


def current_league_key(client: YahooClient) -> str:
    if os.environ.get("YAHOO_LEAGUE_KEY"):
        return os.environ["YAHOO_LEAGUE_KEY"]
    league_id = os.environ.get("YAHOO_LEAGUE_ID")
    if not league_id:
        sys.exit("Set YAHOO_LEAGUE_ID (or YAHOO_LEAGUE_KEY).")
    game_key = parse.parse_game_key(client.get("game/nfl"))
    return f"{game_key}.l.{league_id}"


def past_league_keys(client: YahooClient, config: dict, have_seasons: set[int]) -> list[str]:
    """League keys for old seasons Yahoo never linked with 'renew' (config/leagues.json).

    Config maps season -> league id (e.g. {"2011": "123456"}) or a full key ("257.l.123456").
    Seasons already in the history walk are skipped, so this costs nothing once pulled.
    """
    keys = []
    for season, league in sorted((config.get("past_leagues") or {}).items()):
        if not str(season).isdigit() or int(season) in have_seasons or not league:
            continue
        league = str(league).strip()
        if ".l." in league:
            keys.append(league)
            continue
        try:
            game_key = parse.parse_game_key(client.get(f"games;game_codes=nfl;seasons={int(season)}"))
        except (RuntimeError, ValueError) as e:
            log.warning("Could not find Yahoo's NFL game for %s: %s", season, e)
            continue
        keys.append(f"{game_key}.l.{league}")
    return keys


def fetch_player_names(client: YahooClient, league_key: str, player_keys: list[str]) -> dict:
    names = {}
    for i in range(0, len(player_keys), 25):
        batch = ",".join(player_keys[i:i + 25])
        try:
            names.update(parse.parse_players(client.get(f"league/{league_key}/players;player_keys={batch}")))
        except RuntimeError as e:
            log.warning("Player lookup failed for %s batch %s: %s", league_key, i // 25, e)
    return names


def pull_season(client: YahooClient, league_key: str, existing: dict | None) -> dict:
    meta = parse.parse_league(client.get(f"league/{league_key}"))
    log.info("Pulling %s season %s (%s)", meta["name"], meta["season"], league_key)
    settings = parse.parse_settings(client.get(f"league/{league_key}/settings"))
    standings = parse.parse_standings(client.get(f"league/{league_key}/standings"))

    # Matchups: one call per week. For an in-progress season, keep weeks that were
    # already final in the previous pull and only re-fetch recent ones.
    last_week = meta["end_week"] if meta["is_finished"] else min(meta["current_week"] or 0, meta["end_week"] or 0)
    old_by_week: dict[int, list] = {}
    if existing and not meta["is_finished"]:
        for m in existing.get("matchups", []):
            old_by_week.setdefault(m["week"], []).append(m)
    matchups = []
    for week in range(meta["start_week"] or 1, (last_week or 0) + 1):
        cached = old_by_week.get(week)
        if cached and week < (meta["current_week"] or 0) - 1 and all(m["status"] == "postevent" for m in cached):
            matchups.extend(cached)
            continue
        try:
            matchups.extend(parse.parse_scoreboard(client.get(f"league/{league_key}/scoreboard;week={week}")))
        except RuntimeError as e:
            log.warning("Scoreboard week %s failed for %s: %s", week, league_key, e)

    # Draft: only changes once per season.
    draft = (existing or {}).get("draft") or []
    if not draft and meta["draft_status"] == "postdraft":
        draft = parse.parse_draft(client.get(f"league/{league_key}/draftresults"))
        names = fetch_player_names(client, league_key, [d["player_key"] for d in draft if d["player_key"]])
        for d in draft:
            d.update(names.get(d["player_key"], {}))

    try:
        transactions = parse.parse_transactions(client.get(f"league/{league_key}/transactions"))
    except RuntimeError as e:
        log.warning("Transactions failed for %s: %s", league_key, e)
        transactions = (existing or {}).get("transactions", [])

    with_account = sum(1 for t in standings if t.get("account_id"))
    log.info("Season %s: %d of %d managers matched by account", meta["season"], with_account, len(standings))
    return {**meta, "data_version": DATA_VERSION, "settings": settings, "standings": standings, "matchups": matchups,
            "draft": draft, "transactions": transactions}


OWNER_MAP = CONFIG / "owner_map.csv"


def read_owner_map(path: Path = OWNER_MAP) -> dict[tuple[int, int], str]:
    """(season, team_id) -> person, from the 'person' column people fill in by hand."""
    if not path.exists():
        return {}
    out = {}
    with path.open(newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            try:
                key = (int(r["season"]), int(r["team_id"]))
            except (KeyError, TypeError, ValueError):
                continue
            if (r.get("person") or "").strip():
                out[key] = r["person"].strip()
    return out


def write_owner_map(rows: list[dict], path: Path = OWNER_MAP) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=MAP_COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


DRAFT_PRICES = CONFIG / "draft_prices.csv"


def read_draft_prices(path: Path = DRAFT_PRICES) -> dict[int, dict]:
    """season -> {"source": sheet name, "prices": {player_key: price}, "fixes": {player_key: right player}}.

    Covers auctions held outside Yahoo. A fix is for a player typed into Yahoo wrong (fix_player_key is filled in).
    """
    if not path.exists():
        return {}
    out: dict[int, dict] = {}
    with path.open(newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            try:
                season, price = int(r["season"]), int(r["price"])
            except (KeyError, TypeError, ValueError):
                continue
            entry = out.setdefault(season, {"source": (r.get("source") or "").strip(), "prices": {}, "fixes": {}})
            key = (r.get("player_key") or "").strip()
            entry["prices"][key] = price
            if (r.get("fix_player_key") or "").strip():
                entry["fixes"][key] = {"player_key": r["fix_player_key"].strip(), "name": r["player"].strip(),
                                       "position": (r.get("fix_position") or "").strip(), "nfl_team": None}
    return out


def apply_draft_prices(seasons: list[dict], overrides: dict[int, dict]) -> None:
    """Replace Yahoo's costs (and mistyped players) with what the draft sheets say.

    Yahoo's own values are kept as yahoo_cost and yahoo_player, so this can re-run or be undone safely.
    """
    for s in seasons:
        entry = overrides.get(s["season"], {})
        left = dict(entry.get("prices", {}))
        for d in s.get("draft") or []:
            d.update(d.pop("yahoo_player", {}))
            d["cost"] = d.pop("yahoo_cost", d.get("cost"))
            key = d.get("player_key")
            if key in left:
                d["yahoo_cost"], d["cost"] = d["cost"], left.pop(key)
            if key in entry.get("fixes", {}):
                fix = entry["fixes"][key]
                d["yahoo_player"] = {k: d.get(k) for k in fix}
                d.update(fix)
        s.pop("draft_price_source", None)
        if entry:
            s["draft_price_source"] = entry["source"]
        if left:
            log.warning("Season %s: %d prices in draft_prices.csv match no Yahoo pick: %s", s["season"], len(left), sorted(left))


def write_outputs(seasons: list[dict], demo: bool = False) -> None:
    """Write index.json and history.json from season dicts (already saved individually)."""
    map_rows = apply_owner_map(seasons, {} if demo else read_owner_map())
    apply_draft_prices(seasons, {} if demo else read_draft_prices())
    for s in seasons:
        write_json(SEASONS / f"{s['season']}.json", s)
    seasons = sorted(seasons, key=lambda s: s["season"])
    current = seasons[-1]
    write_json(DATA / "history.json", build_history_with_eras(seasons))
    write_json(DATA / "index.json", {
        "league_name": current["name"],
        "current_season": current["season"],
        "seasons": [s["season"] for s in seasons],
        "updated_at": datetime.now(timezone.utc).isoformat(timespec="minutes"),
        "demo": demo,
    })
    if not demo:
        write_owner_map(map_rows)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--full", action="store_true", help="re-pull finished seasons too")
    ap.add_argument("--max-seasons", type=int, default=40)
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    client = YahooClient.from_env()
    key = current_league_key(client)
    cached = {p.stem: load_json(p) for p in SEASONS.glob("*.json")}
    cached_by_key = {s["league_key"]: s for s in cached.values() if s and not s.get("demo")}

    seasons, seen_keys = [], set()

    def walk(key: str | None) -> None:
        while key and key not in seen_keys and len(seasons) < args.max_seasons:
            seen_keys.add(key)
            existing = cached_by_key.get(key)
            if (existing and existing.get("is_finished") and not args.full
                    and existing.get("data_version", 1) >= DATA_VERSION):
                log.info("Using cached season %s", existing["season"])
                season = existing
            else:
                try:
                    season = pull_season(client, key, existing)
                except RuntimeError as e:
                    # Very old seasons can be unavailable; stop walking back rather than fail the run.
                    log.warning("Stopping history walk at %s: %s", key, e)
                    return
            seasons.append(season)
            key = season.get("renew")

    walk(key)
    # Older seasons that Yahoo didn't link to the next year's league.
    leagues_config = load_json(CONFIG / "leagues.json", {}) or {}
    for past_key in past_league_keys(client, leagues_config, {s["season"] for s in seasons}):
        walk(past_key)

    if not seasons:
        sys.exit("No seasons pulled.")
    # Remove demo files once real data exists.
    for p in SEASONS.glob("*.json"):
        if (load_json(p) or {}).get("demo"):
            p.unlink()
    write_outputs(seasons)
    log.info("Done: %d seasons, %d API calls", len(seasons), client.calls)


if __name__ == "__main__":
    main()
