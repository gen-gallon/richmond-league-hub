"""All-time aggregates computed from per-season files. Pure functions, no I/O."""
from __future__ import annotations

from collections import defaultdict
from itertools import combinations
from typing import Any

from .parse import HIDDEN_NAME, canonical_nickname, owner_id_for


def _finished_matchup(m: dict, season_finished: bool) -> bool:
    if len(m["teams"]) != 2 or any(t["points"] is None for t in m["teams"]):
        return False
    return season_finished or m.get("status") == "postevent"


MAP_COLUMNS = ["season", "team", "yahoo_nickname", "shown_as", "matched_by", "person", "team_id"]


def apply_owner_map(seasons: list[dict], person_for: dict[tuple[int, int], str]) -> list[dict]:
    """Decide who owned each team, set owner_id/owner_name in place, and return mapping-table rows.

    person_for maps (season, team_id) -> a person's name that someone confirmed by hand.
    Order of evidence for each team, strongest first:
      1. "you": a person typed into the mapping table for that season and team.
      2. "account": the same Yahoo account (private email hash) as a row with a person,
         or as other seasons (then shown under its most recent nickname).
      3. "nickname": the same Yahoo nickname as a row with a person; otherwise just
         the nickname, linked with other seasons that used exactly that nickname.
      4. "unmatched": a hidden profile with nothing else to go on; shown as
         "Hidden manager" for that season only.
    Idempotent: safe to run on season files that were already processed.
    """
    ordered = sorted(seasons, key=lambda s: s["season"])
    rows = [(s["season"], t) for s in ordered for t in s["standings"]]
    for _, t in rows:
        # Season files from before nicknames were stored separately: owner_name was raw.
        t["nickname"] = canonical_nickname(t.get("nickname") or t["owner_name"])

    # Evidence from rows someone named by hand (most recent season wins).
    account_person, nick_person, account_nick = {}, {}, {}
    for season, t in rows:
        person = (person_for.get((season, t.get("team_id"))) or "").strip()
        acct = t.get("account_id")
        if acct and t["nickname"] != HIDDEN_NAME:
            account_nick[acct] = t["nickname"]
        if person:
            if acct:
                account_person[acct] = person
            if t["nickname"] != HIDDEN_NAME:
                nick_person[t["nickname"]] = person

    out = []
    for season, t in rows:
        person = (person_for.get((season, t.get("team_id"))) or "").strip()
        acct, nick = t.get("account_id"), t["nickname"]
        if person:
            how, oid, shown = "you", owner_id_for(f"person:{person}"), person
        elif acct and acct in account_person:
            shown = account_person[acct]
            how, oid = "account", owner_id_for(f"person:{shown}")
        elif acct:
            how, oid, shown = "account", acct, account_nick.get(acct, nick)
        elif nick != HIDDEN_NAME and nick in nick_person:
            shown = nick_person[nick]
            how, oid = "nickname", owner_id_for(f"person:{shown}")
        elif nick != HIDDEN_NAME:
            how, oid, shown = "nickname", owner_id_for(nick), nick
        else:
            how, oid, shown = "unmatched", owner_id_for(f"{HIDDEN_NAME} {season}"), f"{HIDDEN_NAME} ({season})"
        t["owner_id"], t["owner_name"] = oid, shown
        out.append({"season": season, "team": t.get("name") or "", "yahoo_nickname": nick,
                    "shown_as": shown, "matched_by": how, "person": person, "team_id": t.get("team_id")})
    out.sort(key=lambda r: (-r["season"], r["team_id"] or 0))
    return out


def playoff_field_set(s: dict) -> bool:
    """True once a season's playoff teams are known, even if the playoffs aren't over."""
    if s.get("is_finished"):
        return True
    start = (s.get("settings") or {}).get("playoff_start_week")
    regular = [m for m in s.get("matchups", []) if not m["is_playoffs"]]
    return bool(start and regular and (s.get("current_week") or 0) >= start
                and all(m["status"] == "postevent" for m in regular))


SUPERFLEX_SINCE = 2020
ERAS = [("snake", "Snake draft"), ("auction", "Auction, pre-superflex"), ("superflex", "Superflex")]


def era_for(s: dict) -> str:
    if not (s.get("settings") or {}).get("is_auction_draft"):
        return "snake"
    return "superflex" if s["season"] >= SUPERFLEX_SINCE else "auction"


def build_history_with_eras(seasons: list[dict]) -> dict[str, Any]:
    """All-time history, plus "eras" and the same history for each partial mix of eras.

    "views" is keyed by era ids joined with "+", in ERAS order (e.g. "auction+superflex").
    """
    by_era: dict[str, list[dict]] = defaultdict(list)
    for s in sorted(seasons, key=lambda s: s["season"]):
        by_era[era_for(s)].append(s)
    present = [(i, label) for i, label in ERAS if by_era[i]]
    ids = [i for i, _ in present]
    views = {"+".join(mix): build_history([s for i in mix for s in by_era[i]])
             for n in range(1, len(ids)) for mix in combinations(ids, n)}
    return {**build_history(seasons),
            "eras": [{"id": i, "label": label, "seasons": [s["season"] for s in by_era[i]]} for i, label in present],
            "views": views}


def build_history(seasons: list[dict], top_n: int = 10) -> dict[str, Any]:
    seasons = sorted(seasons, key=lambda s: s["season"])
    owners: dict[str, dict] = {}
    h2h = {k: defaultdict(lambda: defaultdict(lambda: {"w": 0, "l": 0, "t": 0})) for k in ("regular", "playoffs")}
    champions, weekly_scores, games, season_rows = [], [], [], []

    for s in seasons:
        finished = s.get("is_finished", False)
        n_playoff = (s.get("settings") or {}).get("num_playoff_teams")
        field_set = playoff_field_set(s)
        team_owner = {t["team_key"]: t for t in s["standings"]}

        for t in s["standings"]:
            o = owners.setdefault(t["owner_id"], {
                "owner_id": t["owner_id"], "name": t["owner_name"], "seasons": 0,
                "wins": 0, "losses": 0, "ties": 0, "points_for": 0.0, "points_against": 0.0,
                "titles": 0, "runner_ups": 0, "playoffs": 0, "playoff_seasons": 0,
                "playoff_wins": 0, "playoff_losses": 0, "finishes": [], "title_years": [],
            })
            o["name"] = t["owner_name"]  # most recent name wins
            o["seasons"] += 1
            o["wins"] += t["wins"]
            o["losses"] += t["losses"]
            o["ties"] += t["ties"]
            o["points_for"] += t["points_for"]
            o["points_against"] += t["points_against"]
            if finished and t["rank"]:
                o["finishes"].append(t["rank"])
                if t["rank"] == 1:
                    o["titles"] += 1
                    o["title_years"].append(s["season"])
                elif t["rank"] == 2:
                    o["runner_ups"] += 1
            if field_set and n_playoff:
                o["playoff_seasons"] += 1
                if t.get("playoff_seed") and t["playoff_seed"] <= n_playoff:
                    o["playoffs"] += 1
            games_played = t["wins"] + t["losses"] + t["ties"]
            season_rows.append({
                "season": s["season"], "owner_id": t["owner_id"], "team": t["name"],
                "wins": t["wins"], "losses": t["losses"], "ties": t["ties"],
                "points_for": t["points_for"], "rank": t["rank"] if finished else None,
                "ppg": round(t["points_for"] / games_played, 2) if games_played else 0,
                "moves": t.get("moves") or 0, "trades": t.get("trades") or 0,
            })

        if finished:
            by_rank = {t["rank"]: t for t in s["standings"]}
            champ, runner = by_rank.get(1), by_rank.get(2)
            if champ:
                champions.append({
                    "season": s["season"], "owner_id": champ["owner_id"], "team": champ["name"],
                    "record": f'{champ["wins"]}-{champ["losses"]}' + (f'-{champ["ties"]}' if champ["ties"] else ""),
                    "runner_up_owner_id": runner["owner_id"] if runner else None,
                    "runner_up_team": runner["name"] if runner else None,
                })

        for m in s.get("matchups", []):
            if m.get("is_consolation") or not _finished_matchup(m, finished):
                continue
            a, b = m["teams"]
            ta, tb = team_owner.get(a["team_key"]), team_owner.get(b["team_key"])
            if not ta or not tb:
                continue
            oa, ob = ta["owner_id"], tb["owner_id"]
            pa, pb = a["points"], b["points"]
            for t, pts in ((ta, pa), (tb, pb)):
                weekly_scores.append({"season": s["season"], "week": m["week"], "owner_id": t["owner_id"],
                                      "team": t["name"], "points": pts, "playoffs": m["is_playoffs"]})
            if pa > pb:
                res_a = "w"
            elif pb > pa:
                res_a = "l"
            else:
                res_a = "t"
            res_b = {"w": "l", "l": "w", "t": "t"}[res_a]
            grid = h2h["playoffs" if m["is_playoffs"] else "regular"]
            grid[oa][ob][res_a] += 1
            grid[ob][oa][res_b] += 1
            if m["is_playoffs"] and res_a != "t":
                winner, loser = (oa, ob) if res_a == "w" else (ob, oa)
                owners[winner]["playoff_wins"] += 1
                owners[loser]["playoff_losses"] += 1
            hi, lo = (a, b) if pa >= pb else (b, a)
            games.append({
                "season": s["season"], "week": m["week"], "playoffs": m["is_playoffs"],
                "winner_owner_id": team_owner[hi["team_key"]]["owner_id"], "winner_team": team_owner[hi["team_key"]]["name"],
                "loser_owner_id": team_owner[lo["team_key"]]["owner_id"], "loser_team": team_owner[lo["team_key"]]["name"],
                "winner_points": hi["points"], "loser_points": lo["points"],
                "margin": round(hi["points"] - lo["points"], 2),
            })

    for o in owners.values():
        gp = o["wins"] + o["losses"] + o["ties"]
        o["win_pct"] = round((o["wins"] + 0.5 * o["ties"]) / gp, 3) if gp else 0
        o["ppg"] = round(o["points_for"] / gp, 2) if gp else None
        o["playoff_pct"] = round(o["playoffs"] / o["playoff_seasons"], 3) if o["playoff_seasons"] else None
        o["points_for"] = round(o["points_for"], 2)
        o["points_against"] = round(o["points_against"], 2)
        o["avg_finish"] = round(sum(o["finishes"]) / len(o["finishes"]), 2) if o["finishes"] else None
        o["best_finish"] = min(o["finishes"]) if o["finishes"] else None
        del o["finishes"]

    scored = [w for w in weekly_scores if w["points"] > 0]
    decided = [g for g in games if g["margin"] > 0]
    return {
        "owners": sorted(owners.values(), key=lambda o: (-o["titles"], -o["win_pct"])),
        "champions": sorted(champions, key=lambda c: -c["season"]),
        "h2h": {k: {a: dict(v) for a, v in grid.items()} for k, grid in h2h.items()},
        "records": {
            "high_scores": sorted(scored, key=lambda w: -w["points"])[:top_n],
            "low_scores": sorted(scored, key=lambda w: w["points"])[:top_n],
            "blowouts": sorted(decided, key=lambda g: -g["margin"])[:top_n],
            "closest": sorted(decided, key=lambda g: g["margin"])[:top_n],
            "best_seasons": sorted(season_rows, key=lambda r: (-r["wins"], -r["points_for"]))[:top_n],
            "most_points_season": sorted(season_rows, key=lambda r: -r["points_for"])[:top_n],
            # Ties go to the most recent season.
            "most_moves_season": sorted((r for r in season_rows if r["moves"]), key=lambda r: (-r["moves"], -r["season"]))[:top_n],
            "most_trades_season": sorted((r for r in season_rows if r["trades"]), key=lambda r: (-r["trades"], -r["season"]))[:top_n],
        },
    }
