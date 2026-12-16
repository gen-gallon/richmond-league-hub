"""One-off, read-only probe: what player-level data does Yahoo return for our league?

Prints only structure (tag names, counts, positions, NFL player names). Never prints
manager names, emails or account ids, because Actions logs on a public repo are public.
"""
import json
import logging
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ingest.client import YahooClient  # noqa: E402

logging.basicConfig(level=logging.WARNING)
c = YahooClient.from_env()
DATA = Path(__file__).resolve().parents[1] / "site" / "data" / "seasons"


def tags(root):
    return sorted({el.tag for el in root.iter()})


def try_get(label, path):
    try:
        r = c.get(path)
        print(f"  OK   {label}")
        return r
    except Exception as e:  # noqa: BLE001
        print(f"  FAIL {label}: {str(e)[:160]}")
        return None


for season in (2006, 2009, 2012, 2018, 2025, 2026):
    d = json.loads((DATA / f"{season}.json").read_text())
    lk = d["league_key"]
    week = 1
    tk = d["standings"][0]["team_key"]
    print(f"\n===== {season} ({lk}) =====")

    s = try_get("settings", f"league/{lk}/settings")
    if s is not None:
        rp = [(p.findtext("position"), p.findtext("count")) for p in s.iter("roster_position")]
        print("  roster positions:", rp)
        cats = [x.findtext("display_name") for x in s.iter("stat") if x.findtext("display_name")]
        sm = s.find(".//stat_modifiers")
        mods = [(x.findtext("stat_id"), x.findtext("value")) for x in sm.iter("stat")] if sm is not None else []
        print(f"  stat categories: {len(cats)}; scoring modifiers: {len(mods)}; sample: {mods[:6]}")

    r = try_get(f"team roster week {week}", f"team/{tk}/roster;week={week}")
    if r is not None:
        sel = Counter(p.findtext("selected_position/position") for p in r.iter("player"))
        print("  lineup slots used:", dict(sel))

    r = try_get(f"roster + player weekly stats week {week}",
                f"team/{tk}/roster;week={week}/players/stats;type=week;week={week}")
    if r is not None:
        pts = [(p.findtext("name/full"), p.findtext("selected_position/position"), p.findtext("player_points/total"))
               for p in r.iter("player")]
        print("  players w/ points:", sum(1 for x in pts if x[2] not in (None, "")), "of", len(pts))
        print("  sample:", pts[:4])
        starters = sum(float(x[2] or 0) for x in pts if x[1] not in ("BN", "IR"))
        m = [t for mm in d["matchups"] if mm["week"] == week for t in mm["teams"] if t["team_key"] == tk]
        print(f"  starters total {starters:.2f} vs team score {m[0]['points'] if m else '?'}")
        print("  any projection tags:", [t for t in tags(r) if "proj" in t.lower()])

    r = try_get("top 5 players by season points (league context)",
                f"league/{lk}/players;sort=PTS;sort_type=season;count=5/stats;type=season")
    if r is not None:
        print("  ", [(p.findtext("name/full"), p.findtext("display_position"), p.findtext("player_points/total"))
                     for p in r.iter("player")])

    if season >= 2025:
        cw = d["current_week"] if not d["is_finished"] else 17
        pk = None
        if r is not None:
            pk = next(iter(p.findtext("player_key") for p in r.iter("player")), None)
        for label, path in [
            ("matchup team projections (scoreboard)", f"league/{lk}/scoreboard;week={cw}"),
            ("player stats type=projected_week", f"league/{lk}/players;player_keys={pk}/stats;type=projected_week;week={cw}"),
            ("player stats type=projected_season", f"league/{lk}/players;player_keys={pk}/stats;type=projected_season"),
            ("roster projected stats", f"team/{tk}/roster;week={cw}/players/stats;type=projected_week;week={cw}"),
            ("player percent_owned", f"league/{lk}/players;player_keys={pk}/percent_owned"),
            ("player draft_analysis", f"league/{lk}/players;player_keys={pk}/draft_analysis"),
        ]:
            x = try_get(label, path)
            if x is not None:
                print("     tags:", [t for t in tags(x) if t != "fantasy_content"][:60])
                for tag in ("player_points", "player_projected_points"):
                    for p in x.iter(tag):
                        print(f"     {tag}:", [(e.tag, e.text) for e in p.iter()][:8])
                        break

print(f"\nTotal API calls: {c.calls}")
