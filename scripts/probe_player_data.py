"""One-off, read-only probe: roster positions and pass-TD scoring per season (no manager data)."""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ingest.client import YahooClient  # noqa: E402
c = YahooClient.from_env()
DATA = Path(__file__).resolve().parents[1] / "site" / "data" / "seasons"
for season in range(2006, 2027):
    lk = json.loads((DATA / f"{season}.json").read_text())["league_key"]
    s = c.get(f"league/{lk}/settings")
    rp = ",".join(f"{p.findtext('position')}x{p.findtext('count')}" for p in s.iter("roster_position"))
    sm = s.find(".//stat_modifiers")
    mods = {x.findtext("stat_id"): x.findtext("value") for x in sm.iter("stat")} if sm is not None else {}
    print(f"{season}: {rp} | passTD={mods.get('5')} rec={mods.get('11', '0')}")
print("calls", c.calls)
