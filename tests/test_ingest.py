import json
from pathlib import Path

from ingest import build, parse
from ingest.client import parse_xml
from ingest.history import apply_owner_map, build_history, build_history_with_eras, playoff_field_set

FX = Path(__file__).parent / "fixtures"


def load(name):
    return parse_xml((FX / f"{name}.xml").read_bytes())


def test_league_meta_and_renew_key():
    lg = parse.parse_league(load("league"))
    assert lg["league_key"] == "461.l.8049"
    assert lg["season"] == 2026 and lg["current_week"] == 12 and lg["is_finished"] is False
    assert lg["renew"] == "449.l.31337"
    assert lg["renewed"] is None


def test_game_key():
    assert parse.parse_game_key(load("game")) == "461"


def test_settings():
    st = parse.parse_settings(load("settings"))
    assert st["num_playoff_teams"] == 6 and st["playoff_start_week"] == 15 and st["is_auction_draft"]


def test_standings_sorted_primary_manager_and_no_pii():
    rows = parse.parse_standings(load("standings"))
    assert [r["rank"] for r in rows] == [1, 2]
    alan, mike = rows
    assert alan["owner_name"] == "Alan" and alan["wins"] == 9 and alan["points_for"] == 1250.75
    assert alan["streak"] == "L1"
    assert mike["owner_name"] == "Mike"  # co-manager skipped
    assert mike["logo"] == "https://example.com/logo2.png"
    blob = json.dumps(rows)
    assert "@" not in blob and "GUID" not in blob


def test_scoreboard():
    (m,) = parse.parse_scoreboard(load("scoreboard"))
    assert m["week"] == 11 and m["status"] == "postevent" and not m["is_playoffs"]
    assert m["winner_team_key"] == "461.l.8049.t.1"
    assert m["teams"][0]["points"] == 132.4 and m["teams"][1]["projected"] == 110.0


def test_draft_and_players():
    d = parse.parse_draft(load("draftresults"))
    assert [x["pick"] for x in d] == [1, 2] and d[0]["cost"] == 61
    p = parse.parse_players(load("players"))
    assert p["461.p.11"] == {"name": "Josh Allen", "position": "QB", "nfl_team": "Buf"}


def test_transactions():
    tx = parse.parse_transactions(load("transactions"))
    assert tx[0]["type"] == "trade" and tx[0]["trader_team_key"] == "461.l.8049.t.1"
    add_drop = tx[1]
    assert [p["action"] for p in add_drop["players"]] == ["add", "drop"]
    assert add_drop["players"][0]["destination_team_key"] == "461.l.8049.t.1"


class FakeClient:
    """Serves fixture files by resource path, recording calls."""
    def __init__(self):
        self.paths = []
        self.calls = 0

    def get(self, path):
        self.paths.append(path)
        tail = path.split("/")[-1]
        if path.startswith("game/"):
            return load("game")
        if tail.startswith("scoreboard"):
            root = load("scoreboard")
            root.find(".//matchup/week").text = tail.split("=")[1]
            return root
        if tail.startswith("players"):
            return load("players")
        for name in ("settings", "standings", "draftresults", "transactions"):
            if tail == name:
                return load(name)
        return load("league")


def test_pull_season_end_to_end_and_incremental():
    c = FakeClient()
    s = build.pull_season(c, "461.l.8049", None)
    assert s["season"] == 2026 and len(s["standings"]) == 2
    assert sum(p.startswith("league/461.l.8049/scoreboard;week=") for p in c.paths) == 12
    assert s["draft"][0]["name"] == "Josh Allen"

    # Second run reuses final weeks older than current_week - 1 and skips the draft.
    c2 = FakeClient()
    build.pull_season(c2, "461.l.8049", s)
    weeks = [p for p in c2.paths if "scoreboard" in p]
    assert len(weeks) < 12
    assert not any("draftresults" in p for p in c2.paths)


def test_history_aggregates():
    c = FakeClient()
    s = build.pull_season(c, "461.l.8049", None)
    s["is_finished"] = True
    h = build_history([s])
    assert h["champions"][0]["team"] == "Alan's Team"
    alan = next(o for o in h["owners"] if o["name"] == "Alan")
    assert alan["titles"] == 1 and alan["playoffs"] == 1
    mike_id = next(o["owner_id"] for o in h["owners"] if o["name"] == "Mike")
    assert sum(g.get(alan["owner_id"], {}).get(mike_id, {}).get("w", 0) for g in h["h2h"].values()) == 12  # fixture week repeated 12 times
    assert h["records"]["high_scores"][0]["points"] == 132.4


def test_masked_guids_do_not_merge_owners():
    """Yahoo returns '--hidden--' as every manager's GUID; owners must still be told apart."""
    root = load("standings")
    for g in root.iter("guid"):
        g.text = "--hidden--"
    root.find(".//team/managers/manager[2]/nickname").text = "-- hidden --"
    rows = parse.parse_standings(root)
    assert len({r["owner_id"] for r in rows}) == 2
    assert rows[1]["owner_name"] == parse.HIDDEN_NAME
    assert "hidden" not in json.dumps(rows).replace(parse.HIDDEN_NAME, "").lower()


def _row(team_id, nick, acct=None):
    return {"team_id": team_id, "name": f"Team {team_id}", "owner_name": nick, "nickname": nick,
            "account_id": acct, "owner_id": "x"}


def test_owner_map_defaults_to_nickname_and_uses_confirmed_people():
    seasons = [
        {"season": 2012, "standings": [_row(1, "gtb"), _row(2, "-- hidden --"), _row(3, "Chris")]},
        {"season": 2013, "standings": [_row(1, "gtb"), _row(2, "-- hidden --"), _row(3, "you have changed")]},
        {"season": 2026, "standings": [_row(4, "gtb"), _row(5, "-- hidden --"), _row(6, "Michael")]},
    ]
    rows = apply_owner_map(seasons, {(2026, 4): "Grant", (2026, 5): "Mickey"})
    s12, s13, s26 = (s["standings"] for s in seasons)
    assert s12[0]["owner_name"] == "Grant" and s12[0]["owner_id"] == s26[0]["owner_id"]  # same nickname
    assert s12[1]["owner_name"] == "Hidden manager (2012)" and s12[1]["owner_id"] != s13[1]["owner_id"]  # unknown
    assert s26[1]["owner_name"] == "Mickey"
    assert s13[2]["owner_name"] == "you have changed" and s13[2]["owner_id"] != s26[2]["owner_id"]
    by = {(r["season"], r["team_id"]): r["matched_by"] for r in rows}
    assert by[(2026, 4)] == "you" and by[(2012, 1)] == "nickname" and by[(2012, 2)] == "unmatched"
    # Running again (on already-processed files) gives the same result.
    before = json.dumps(seasons)
    apply_owner_map(seasons, {(2026, 4): "Grant", (2026, 5): "Mickey"})
    assert json.dumps(seasons) == before


def test_owner_map_csv_round_trip(tmp_path):
    p = tmp_path / "map.csv"
    build.write_owner_map([{"season": 2012, "team": "T", "yahoo_nickname": "gtb", "shown_as": "gtb",
                            "matched_by": "nickname", "person": "", "team_id": 8},
                           {"season": 2013, "team": "T, Jr.", "yahoo_nickname": "x", "shown_as": "x",
                            "matched_by": "nickname", "person": " Grant ", "team_id": 1}], p)
    assert build.read_owner_map(p) == {(2013, 1): "Grant"}


def test_past_league_keys():
    class C:
        def __init__(self):
            self.paths = []

        def get(self, path):
            self.paths.append(path)
            return load("game")
    c = C()
    keys = build.past_league_keys(c, {"past_leagues": {"2011": "555", "2012": "1", "2010": "242.l.9", "_x": "y"}}, {2012})
    assert keys == ["242.l.9", "461.l.555"]
    assert c.paths == ["games;game_codes=nfl;seasons=2011"]


def test_email_becomes_private_account_id():
    rows = parse.parse_standings(load("standings"))
    alan, mike = rows[0], rows[1]
    assert alan["account_id"] and alan["account_id"] != mike["account_id"]
    assert alan["owner_id"] == alan["account_id"]
    assert "@" not in json.dumps(rows)


def test_account_ids_link_seasons_and_split_hidden_managers():
    seasons = [
        {"season": 2010, "standings": [_row(1, "Grant"), _row(2, "-- hidden --", "a1"), _row(3, "-- hidden --", "a2")]},
        {"season": 2012, "standings": [_row(1, "gtb", "a3"), _row(2, "x", "a1")]},
        {"season": 2026, "standings": [_row(5, "Hidden manager", "a2")]},
    ]
    apply_owner_map(seasons, {(2026, 5): "Mickey"})
    old, mid, new = (s["standings"] for s in seasons)
    assert old[1]["owner_id"] == mid[1]["owner_id"] and old[1]["owner_name"] == "x"  # same account
    assert old[2]["owner_name"] == "Mickey"  # account of a confirmed person
    assert old[0]["owner_name"] == "Grant" and old[0]["owner_id"] != mid[0]["owner_id"]  # no proof they match


def _season(year, auction, finished=True, week=16):
    teams = [{"team_key": f"{year}.{i}", "team_id": i, "name": f"T{i}", "owner_id": f"o{i}", "owner_name": f"O{i}",
              "rank": i, "playoff_seed": i, "wins": 3 - i, "losses": i - 1, "ties": 0, "points_for": 200.0 + i,
              "points_against": 200.0, "moves": year - 2000 + i, "trades": i - 1} for i in (1, 2)]
    return {"season": year, "is_finished": finished, "num_teams": 2, "current_week": week, "standings": teams,
            "settings": {"num_playoff_teams": 1, "playoff_start_week": 15, "is_auction_draft": auction},
            "matchups": [{"week": 1, "status": "postevent", "is_playoffs": False, "is_consolation": False,
                          "teams": [{"team_key": f"{year}.1", "points": 110.0}, {"team_key": f"{year}.2", "points": 90.0}]}]}


def test_playoff_pct_counts_current_season_once_field_is_set():
    past, now = _season(2025, True), _season(2026, True, finished=False)
    owners = {o["owner_id"]: o for o in build_history([past, now])["owners"]}
    assert (owners["o1"]["playoffs"], owners["o1"]["playoff_seasons"], owners["o1"]["playoff_pct"]) == (2, 2, 1.0)
    assert owners["o2"]["playoff_pct"] == 0
    assert owners["o1"]["titles"] == 1                       # an unfinished season has no champion
    assert owners["o1"]["ppg"] == 100.5                      # (201 + 201) points / 4 games
    early = _season(2026, True, finished=False, week=10)
    assert not playoff_field_set(early)
    assert {o["playoff_seasons"] for o in build_history([past, early])["owners"]} == {1}
    now["matchups"][0]["status"] = "midevent"
    assert not playoff_field_set(now)


def test_eras_and_views():
    h = build_history_with_eras([_season(2011, False), _season(2012, True), _season(2019, True), _season(2020, True)])
    assert [(e["id"], e["seasons"]) for e in h["eras"]] == [("snake", [2011]), ("auction", [2012, 2019]), ("superflex", [2020])]
    assert set(h["views"]) == {"snake", "auction", "superflex", "snake+auction", "snake+superflex", "auction+superflex"}
    assert [c["season"] for c in h["views"]["auction+superflex"]["champions"]] == [2020, 2019, 2012]
    assert h["views"]["snake"]["h2h"]["regular"]["o1"]["o2"] == {"w": 1, "l": 0, "t": 0}
    assert len(h["champions"]) == 4


def test_most_moves_and_trades():
    r = build_history([_season(2019, True), _season(2020, True)])["records"]
    assert [(x["season"], x["moves"]) for x in r["most_moves_season"]] == [(2020, 22), (2020, 21), (2019, 21), (2019, 20)]
    assert [(x["season"], x["trades"]) for x in r["most_trades_season"]] == [(2020, 1), (2019, 1)]   # zero-trade teams left out


def test_h2h_splits_regular_season_and_playoffs():
    s = _season(2020, True)
    s["matchups"].append({**s["matchups"][0], "week": 16, "is_playoffs": True, "teams": [
        {"team_key": "2020.1", "points": 80.0}, {"team_key": "2020.2", "points": 95.0}]})
    h2h = build_history([s])["h2h"]
    assert h2h["regular"]["o1"]["o2"] == {"w": 1, "l": 0, "t": 0}
    assert h2h["playoffs"]["o1"]["o2"] == {"w": 0, "l": 1, "t": 0}


def test_draft_prices_override_and_undo():
    s = {"season": 2014, "draft": [{"player_key": "a", "cost": 5}, {"player_key": "b", "cost": 9}]}
    prices = {2014: {"source": "Sheet", "prices": {"a": 63}}}
    for _ in range(2):                                       # re-running must not lose Yahoo's number
        build.apply_draft_prices([s], prices)
        assert s["draft"] == [{"player_key": "a", "cost": 63, "yahoo_cost": 5}, {"player_key": "b", "cost": 9}]
        assert s["draft_price_source"] == "Sheet"
    build.apply_draft_prices([s], {})
    assert s["draft"][0] == {"player_key": "a", "cost": 5} and "draft_price_source" not in s


def test_draft_fix_swaps_a_mistyped_player_and_undoes():
    wrong = {"player_key": "g", "name": "George Bryan", "position": "TE", "nfl_team": "Cle", "cost": 0}
    right = {"player_key": "m", "name": "Matt Bryant", "position": "K", "nfl_team": None}
    s = {"season": 2012, "draft": [dict(wrong)]}
    for _ in range(2):
        build.apply_draft_prices([s], {2012: {"source": "Sheet", "prices": {"g": 1}, "fixes": {"g": right}}})
        assert {k: s["draft"][0][k] for k in right} == right and s["draft"][0]["cost"] == 1
    build.apply_draft_prices([s], {})
    assert s["draft"][0] == wrong


def test_draft_price_file_fits_real_rosters():
    """Every price belongs to a real pick, covers the whole draft, and keeps each team within $200."""
    overrides = build.read_draft_prices()
    assert set(overrides) == {2012, 2014, 2015, 2018, 2019}
    for season, entry in overrides.items():
        saved = build.load_json(build.SEASONS / f"{season}.json")
        if not saved or saved.get("demo"):
            continue
        build.apply_draft_prices([saved], {})                # back to Yahoo's own picks
        spent = {}
        for d in saved["draft"]:
            spent[d["team_key"]] = spent.get(d["team_key"], 0) + entry["prices"][d["player_key"]]
        assert len(entry["prices"]) == len(saved["draft"]) == 150
        assert max(spent.values()) <= 200
