# Richmond League Hub

Private league history site for our fantasy football league, shown on the site as **Bro Lovers Hub**. Fantasy data provided by Yahoo Fantasy.

Live site: https://gen-gallon.github.io/richmond-league-hub/

## How it works

```
GitHub Actions (every 4h) ──> ingest/ (Python) ──> Yahoo Fantasy API (read-only, OAuth 2.0)
                                     │
                                     └──> site/data/*.json ──> GitHub Pages (static site in site/)
```

- **ingest/** pulls league metadata, settings, standings, weekly scoreboards, draft results and transactions.
  It walks back through past seasons using Yahoo's `renew` links. Yahoo's links stop at 2012, so the older
  leagues (2006-2011) are listed by ID in `config/leagues.json` and pulled too. All 21 seasons, 2006-2026, are live.
- Finished seasons are pulled once and cached in `site/data/seasons/`. Only the current season is refreshed.
- **site/** is plain HTML/CSS/JS with no build step. See [Site tabs](#site-tabs).
  Numbers use thousands separators. Colors are muted navy and burnt orange.
- Privacy: only team names, manager nicknames and stats are stored. Manager emails and Yahoo GUIDs are never
  written or shown. Who-was-who is tracked in `config/owner_map.csv` (see below).
  The page has `noindex` so search engines skip it.
- Attribution: the footer has "Fantasy data provided by Yahoo Fantasy" and Yahoo's official Yahoo Fantasy logo
  (`site/img/yahoo-fantasy.svg`, unmodified), as Yahoo's developer terms require. Keep both, and don't recolor,
  stretch or add effects to the logo. The site says it is unofficial and not affiliated with Yahoo.

## Site tabs

- **This Season:** standings, matchups by week, recent transactions.
- **All-Time:** champions and the owner leaderboard (titles, record, playoff %, points per game, average finish).
- **Head-to-Head:** a regular season grid and a playoff grid. Each row is the record of the person on the left,
  shaded by net wins (green = ahead, white = even, red = behind). Consolation games are excluded.
- **Records:** season records (including most moves and most trades) and single-game records.
- **Past Seasons:** final standings, plus the top 30 auction prices (or draft picks in snake years), filtered by position, team or both.
  Each year is labeled **Online draft** (Yahoo's draft room, `draft_type` is `live`) or **Offline draft** (`self`).
  Offline auctions (2012, 2014, 2015, 2018, 2019) use the real bids from the league's draft-day Google Sheets,
  because the costs Yahoo returns for them are wrong. See [Offline auction prices](#offline-auction-prices).
- **Playoff Odds & Simulator** and **Auction Value Return:** under construction.

Things to know when changing them:

- **Era filter** (All-Time, Head-to-Head, Records): snake 2006-11, auction before superflex 2012-19, superflex 2020 on.
  Snake or auction comes from Yahoo's settings; the superflex year is `SUPERFLEX_SINCE` in `ingest/history.py`.
  `history.json` holds all years at the top level, and every other mix of eras under `views`.
- **Playoff %** counts the current season once the regular season is over and its playoff teams are set.
- **Moves** are Yahoo's own count: player pickups, with or without a drop. Trades are counted separately.
- Standings, leaderboard and draft tables sort by clicking a heading. Records tables have a fixed order.

## What Yahoo's API does and doesn't give us

- **No way to identify people across seasons.** Yahoo masks every manager's GUID as `--hidden--` and returns no
  emails, and private profiles show the nickname `-- hidden --`. So owners are matched by nickname plus the
  hand-filled `config/owner_map.csv`. (The code would use a keyed hash of an email if Yahoo ever sent one; the
  email itself is never stored.)
- **Team ids aren't stable** across seasons, so they can't stand in for a person.
- **No player projections.** Team projections, weekly lineups, player points and roster positions are available
  back to 2006. Of these, only team projections are pulled today.
- **League format changes:** snake draft 2006-11, auction 2012+, flex added 2018, superflex 2020,
  half PPR 2024. The 2006 league was named "Da Ruff Ridas".

## Setup (done Dec 15, 2026; kept for reference)

1. **Turn on Pages:** repo Settings → Pages → Source: **GitHub Actions**.
2. **Get a refresh token** on your own computer:
   ```bash
   git clone https://github.com/gen-gallon/richmond-league-hub && cd richmond-league-hub
   pip install requests
   python scripts/get_token.py
   ```
   Enter the Client ID and Secret Yahoo gave you, approve access in the browser, and paste the code back.
   If Yahoo's app settings require a real redirect URI instead of `oob`, enter that same URI when the script asks.
3. **Add repo secrets** (Settings → Secrets and variables → Actions → *Secrets*):
   `YAHOO_CLIENT_ID`, `YAHOO_CLIENT_SECRET`, `YAHOO_REFRESH_TOKEN` (and `YAHOO_REDIRECT_URI` if not `oob`).
   This league uses `YAHOO_REDIRECT_URI=https://localhost:8080`.
4. **Optional variable** (same page → *Variables*): `YAHOO_LEAGUE_ID` (defaults to `8049`).
5. **Run it:** Actions → *Refresh league data and deploy* → Run workflow. The first run backfills every season
   (a few hundred API calls, several minutes). Later runs take well under a minute.

## Fixing owner names (who was who)

`config/owner_map.csv` has one row per team per season. Each run rewrites it and keeps whatever is in the
**person** column. To fix a row, edit the file on GitHub (pencil icon) and type the person's name in its
**person** column, then commit. The next run applies it.

All 210 team-seasons (2006-2026) have been confirmed by hand as of Dec 15, 2026. A new season's rows start
unconfirmed; if a nickname is unchanged it carries over automatically, otherwise fill in **person**.

- **matched_by** says how the site decided: `you` (typed in the person column), `account` (same Yahoo
  account), `nickname` (same Yahoo nickname), or `unmatched` (a hidden profile with nothing to go on).
- Adding an older season: put its league ID in `config/leagues.json` under `past_leagues`.
- A name typed in one row also applies to other seasons with the same Yahoo account or the same nickname.
- Rows nobody has confirmed are shown under that season's Yahoo nickname, and hidden profiles as
  "Hidden manager (year)".

## Offline auction prices

`config/draft_prices.csv` has one row per player for each offline auction. On every run the **price** column replaces
Yahoo's cost for that player, matched by `player_key`. Yahoo's number is kept in the season file as `yahoo_cost`.

- To fix a price, edit the CSV on GitHub and commit. The next run applies it.
- **source** is what the site shows as the origin of the prices. **source_url** links to the Google Sheet each
  price came from (most are only open to league members). 2015 is an older version of the 2018 sheet: see **note**.
- **fix_player_key** and **fix_position** are for a player typed into Yahoo wrong. Yahoo's 2012 draft has George Bryan
  where the sheet has Matt Bryant. Yahoo's original pick is kept in the season file as `yahoo_player`.
- An offline auction with no rows here shows no prices.

## Local development

```bash
pip install -r requirements.txt pytest
python -m pytest -q                    # parser + aggregation tests against sample Yahoo XML
python -m ingest.demo                  # fake data
python -m http.server -d site 8000     # http://localhost:8000
```

With credentials in your environment, `python -m ingest.build` pulls real data (`--full` re-pulls everything).

## Things to keep an eye on

- **Final rank = playoff finish.** Champions come from Yahoo's final standings rank once a season is finished.
- **Refresh token rotation.** Yahoo has kept the same refresh token so far. If it issues a new one, the job logs
  a warning and the `YAHOO_REFRESH_TOKEN` secret needs updating.
- **Scheduled runs pause after 60 days without repo activity** (a GitHub rule for public repos). In the
  offseason, re-enable from the Actions tab or push any commit.
