# Richmond League Hub

Private league history site for our fantasy football league. Fantasy data provided by Yahoo Fantasy.

Live site: https://gen-gallon.github.io/richmond-league-hub/

## How it works

```
GitHub Actions (every 4h) ──> ingest/ (Python) ──> Yahoo Fantasy API (read-only, OAuth 2.0)
                                     │
                                     └──> site/data/*.json ──> GitHub Pages (static site in site/)
```

- **ingest/** pulls league metadata, settings, standings, weekly scoreboards, draft results and transactions.
  It walks back through past seasons using Yahoo's `renew` links, so all 20 seasons come from one league ID.
- Finished seasons are pulled once and cached in `site/data/seasons/`. Only the current season is refreshed.
- **site/** is plain HTML/CSS/JS with no build step: This Season, All-Time, Head-to-Head, Records, and Past Seasons.
- Privacy: only team names, manager nicknames and stats are stored. Manager emails and Yahoo GUIDs are never
  written. Yahoo hides GUIDs, so owners are matched across seasons by a keyed hash of their email (keyed with
  the `YAHOO_CLIENT_SECRET` secret, or `OWNER_ID_SALT` if set), falling back to their nickname; the email is
  dropped as soon as it is hashed. Who-was-who is tracked in `config/owner_map.csv`.
  The page has `noindex` so search engines skip it.

Until Yahoo credentials are added, the site shows clearly labelled **demo data** (`python -m ingest.demo`).

## Setup (one time, after Yahoo approves API access)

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
4. **Optional variable** (same page → *Variables*): `YAHOO_LEAGUE_ID` (defaults to `8049`).
5. **Run it:** Actions → *Refresh league data and deploy* → Run workflow. The first run backfills every season
   (a few hundred API calls, several minutes). Later runs take well under a minute.

## Fixing owner names (who was who)

`config/owner_map.csv` has one row per team per season. Each run rewrites it and keeps whatever is in the
**person** column. To fix a row, edit the file on GitHub (pencil icon) and type the person's name in its
**person** column, then commit. The next run applies it.

- **matched_by** says how the site decided: `you` (typed in the person column), `account` (same Yahoo
  account), `nickname` (same Yahoo nickname), or `unmatched` (a hidden profile with nothing to go on).
- A name typed in one row also applies to other seasons with the same Yahoo account or the same nickname.
- Rows nobody has confirmed are shown under that season's Yahoo nickname, and hidden profiles as
  "Hidden manager (year)".

## Local development

```bash
pip install -r requirements.txt pytest
python -m pytest -q                    # parser + aggregation tests against sample Yahoo XML
python -m ingest.demo                  # fake data
python -m http.server -d site 8000     # http://localhost:8000
```

With credentials in your environment, `python -m ingest.build` pulls real data (`--full` re-pulls everything).

## Known unknowns (verify on first real run)

- **Final rank = playoff finish.** Champions come from Yahoo's final standings rank once a season is finished.
- **How far back history goes.** If Yahoo stops returning a very old season, the walk stops there and the
  site shows what it has; the log says where it stopped.
- **Scheduled runs pause after 60 days without repo activity** (a GitHub rule for public repos). In the
  offseason, re-enable from the Actions tab or push any commit.
