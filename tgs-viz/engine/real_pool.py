"""real_pool.py - real seasons for the regression pools.

The regressions (calibrate.py, hitter_tails_fit.py, scurve_fit.py) were fitted
only on each league's regression league (the clone sims). User, 2026-12-08:
"we need the real data to also be in the regresions not just the test league
stuff", "both need to be there", "only seasons played on the current version
are used so OOTP 27 sims", "BLM will be used for BLM and TGS will be used for
TGS ... this is 2nd season on BLM ootp 27 and first for TGS so we have none
to add for it".

So each league's own finished real seasons join its own pool, from its first
season on OOTP 27:
  BLM  2058 on (the OOTP 26 save was last played at game date 2057-10-13)
  TGS  2046 on (the OOTP 26 save was last played in the 2045 offseason)
A league never gets another league's seasons.

Sources, one folder per season under calib/<LG>/real/<season>/ (saved once,
then kept):
  Batting.csv / Pitching.csv   the StatsPlus stat feeds the metadata step saved
                               in ingest/.cache/metadata_<slug>_<season>/
                               (bat1 + bat3, pit1; the same tables as the clone
                               dumps; foreign-league rows dropped)
  Hitters.csv / Pitchers.csv   the ratings of the last pull on or before in-game
                               <season>-10-01 (ratings archive), the same pull
                               rule the metadata uses
A season is taken only when it is finished: every club's pitchers have at
least FULL_SEASON_GS games started in the feed.

How a real season enters a fit (calibrate.py does it): one point per
player-season, weight = his PA / BF, the same as a sim player. The season is
level-matched to the sim pool first, so it shapes the lines (slopes, tails)
and does not move a league level. Fielding stays sim only for now (its fits
are unweighted per player, so one real season would count as much as the
whole sim pile).

  python tgs-viz/engine/real_pool.py --league BLM          # save any new season
  python tgs-viz/engine/real_pool.py --league BLM --rebuild
TGS_NO_REAL=1 makes load() return nothing (for a with / without comparison).
"""
import argparse
import csv
import glob
import json
import os
import sqlite3
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
VIZ = os.path.dirname(HERE)
REPO = os.path.dirname(VIZ)

# First real season played on the current OOTP version (27), per league.
FIRST_SEASON = {"BLM": 2058, "TGS": 2046}
SEASON_END = "10-01"        # the regular season is over by this in-game day
FULL_SEASON_GS = 150        # games started by a club's pitchers in a finished season
KEY = 1_000_000             # player-season key = season * KEY + player id

HIT_RATINGS = {"BA vR": "c_BA_vR", "GAP vR": "c_GAP_vR", "POW vR": "c_POW_vR", "EYE vR": "c_EYE_vR",
               "K vR": "c_K_vR", "SPE": "c_SPE", "STE": "c_STE", "RUN": "c_RUN"}
PIT_RATINGS = {"STU vR": "c_STU_vR", "HRR vR": "c_HRR_vR", "PBABIP vR": "c_PBABIP_vR",
               "CON vR": "c_CON_vR", "HLD": "c_HLD"}
PITCHER_POS = {"SP", "RP", "CL"}
FEEDS = ("bat1", "bat3", "pit1")


def real_dir(league):
    return os.path.join(HERE, "calib", league, "real")


def _slug(league):
    sys.path.insert(0, os.path.join(VIZ, "tools"))
    try:
        import settings as ST
        return ST.slug_map().get(league) or league.lower()
    except Exception:           # noqa: BLE001  no settings: the default slug
        return league.lower()


def _foreign(league):
    sys.path.insert(0, os.path.join(VIZ, "ingest"))
    import statsplus as S
    return {str(x) for x in S.foreign_ids(league)}


def _season_pull(conn, league, season):
    """(pull_id, game_date, source) of the last pull on or before the season's end."""
    return conn.execute(
        "SELECT pull_id, game_date, source FROM pulls WHERE league=? AND game_date BETWEEN ? AND ? "
        "ORDER BY game_date DESC, (source='live') DESC, pull_id DESC LIMIT 1",
        (league, f"{season}-01-01", f"{season}-{SEASON_END}")).fetchone()


def _write(path, header, rows):
    tmp = path + ".tmp"
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    os.replace(tmp, path)


def build(league, rebuild=False):
    """Save every finished OOTP 27 season that has its stat feeds and a ratings
    pull. Returns the list of seasons in the pool afterwards."""
    first = FIRST_SEASON.get(league)
    if first is None:
        print(f"  {league}: no first OOTP 27 season is set (real_pool.FIRST_SEASON); no real seasons")
        return []
    slug = _slug(league)
    out_root = real_dir(league)
    db = os.path.join(VIZ, "backtest", "ratings_history.db")
    found = sorted(glob.glob(os.path.join(VIZ, "ingest", ".cache", f"metadata_{slug}_*")))
    for d in found:
        try:
            season = int(os.path.basename(d).rsplit("_", 1)[1])
        except ValueError:
            continue
        if season < first:
            continue
        out = os.path.join(out_root, str(season))
        if os.path.exists(os.path.join(out, "manifest.json")) and not rebuild:
            continue
        if not all(os.path.exists(os.path.join(d, f"{n}.json")) for n in FEEDS):
            print(f"  {league} {season}: the saved stat feeds are not complete; skipped")
            continue
        foreign = _foreign(league)
        feeds = {}
        for n in FEEDS:
            rows = json.load(open(os.path.join(d, f"{n}.json"), encoding="utf-8"))
            feeds[n] = [r for r in rows if str(r.get("league_id")) not in foreign
                        and str(r.get("year")) == str(season)]
        gs = {}
        for r in feeds["pit1"]:
            gs[r.get("team_id")] = gs.get(r.get("team_id"), 0) + int(float(r.get("gs") or 0))
        full = [t for t, n in gs.items() if n >= FULL_SEASON_GS]
        if not gs or len(full) < 0.8 * len(gs):
            print(f"  {league} {season}: the season is not finished in the saved feeds "
                  f"({len(full)} of {len(gs)} clubs at {FULL_SEASON_GS}+ games started); skipped")
            continue
        if not os.path.exists(db):
            print(f"  {league} {season}: no ratings archive ({db}); skipped")
            continue
        conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            pull = _season_pull(conn, league, season)
            if not pull:
                print(f"  {league} {season}: no ratings pull on or before {season}-{SEASON_END}; skipped")
                continue
            cols = list(HIT_RATINGS.values()) + list(PIT_RATINGS.values())
            rat = conn.execute(f"SELECT player_id, pos, name, {', '.join(cols)} FROM ratings WHERE pull_id=?",
                               (pull[0],)).fetchall()
        finally:
            conn.close()
        bat_ids = {str(r["player_id"]) for r in feeds["bat1"]}
        pit_ids = {str(r["player_id"]) for r in feeds["pit1"]}
        nh = len(HIT_RATINGS)
        hit_rows = [[r[0], r[1], r[2]] + list(r[3:3 + nh]) for r in rat
                    if str(r[0]) in bat_ids and r[1] not in PITCHER_POS]
        pit_rows = [[r[0], r[1], r[2]] + list(r[3 + nh:]) for r in rat if str(r[0]) in pit_ids]
        if max(int(float(i)) for i in bat_ids | pit_ids) >= KEY:
            sys.exit(f"{league} {season}: a player id is {KEY} or more; the player-season key would collide")
        os.makedirs(out, exist_ok=True)
        bat_hdr = [k for k in feeds["bat1"][0] if k != "id"]
        pit_hdr = [k for k in feeds["pit1"][0] if k != "id"]
        _write(os.path.join(out, "Batting.csv"), bat_hdr,
               [[r.get(k, "") for k in bat_hdr] for r in feeds["bat1"] + feeds["bat3"]])
        _write(os.path.join(out, "Pitching.csv"), pit_hdr, [[r.get(k, "") for k in pit_hdr] for r in feeds["pit1"]])
        _write(os.path.join(out, "Hitters.csv"), ["ID", "POS", "Name"] + list(HIT_RATINGS), hit_rows)
        _write(os.path.join(out, "Pitchers.csv"), ["ID", "POS", "Name"] + list(PIT_RATINGS), pit_rows)
        manifest = {"league": league, "season": season, "ootp_version": "27",
                    "ratings_pull": {"pull_id": pull[0], "game_date": pull[1], "source": pull[2]},
                    "stat_feeds": os.path.relpath(d, REPO).replace("\\", "/"),
                    "pa": sum(float(r.get("pa") or 0) for r in feeds["bat1"]),
                    "bf": sum(float(r.get("bf") or 0) for r in feeds["pit1"]),
                    "hitters_with_ratings": len(hit_rows), "pitchers_with_ratings": len(pit_rows),
                    "hitters_without_ratings": len(bat_ids) - len({str(r[0]) for r in rat if str(r[0]) in bat_ids}),
                    "clubs": len(gs)}
        json.dump(manifest, open(os.path.join(out, "manifest.json"), "w", encoding="utf-8"), indent=1)
        print(f"  {league} {season}: saved ({manifest['pa']:,.0f} PA, {manifest['bf']:,.0f} BF; "
              f"ratings from game date {pull[1]}, {pull[2]} pull)")
    have = seasons(league)
    if have:
        print(f"  {league}: real seasons in the regression pool: {', '.join(str(s) for s in have)}")
    else:
        print(f"  {league}: no finished OOTP 27 season yet (first one: {first}); the pool is sims only")
    return have


def seasons(league):
    """The saved real seasons, oldest first."""
    out = []
    for m in glob.glob(os.path.join(real_dir(league), "*", "manifest.json")):
        try:
            y = int(os.path.basename(os.path.dirname(m)))
        except ValueError:
            continue
        if y >= FIRST_SEASON.get(league, 10 ** 9):
            out.append(y)
    return sorted(out)


def _rows(path):
    """CSV -> dict rows with numbers as floats (calibrate.load_rows, same rule)."""
    out = []
    with open(path, newline="", encoding="utf-8") as f:
        rd = csv.reader(f)
        hdr = next(rd)
        for row in rd:
            if not row or row[0] in ("", None):
                continue
            d = {}
            for h, v in zip(hdr, row):
                if v == "":
                    d[h] = None
                    continue
                try:
                    d[h] = float(v)
                except ValueError:
                    d[h] = v
            out.append(d)
    return out


def load(league):
    """[{season, bat, pit, hitters, pitchers}] of the league's saved real
    seasons. Every player id is the player-SEASON key season * KEY + id, so a
    player's seasons are separate points, each with that season's ratings."""
    if os.environ.get("TGS_NO_REAL") == "1":
        return []
    out = []
    for y in seasons(league):
        d = os.path.join(real_dir(league), str(y))
        key = lambda pid: float(y * KEY + int(pid))
        bat, pit = _rows(os.path.join(d, "Batting.csv")), _rows(os.path.join(d, "Pitching.csv"))
        for r in bat + pit:
            r["player_id"] = key(r["player_id"])
        hitters = {key(r["ID"]): r for r in _rows(os.path.join(d, "Hitters.csv"))}
        pitchers = {key(r["ID"]): r for r in _rows(os.path.join(d, "Pitchers.csv"))}
        out.append({"season": y, "bat": bat, "pit": pit, "hitters": hitters, "pitchers": pitchers})
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--league", required=True)
    ap.add_argument("--rebuild", action="store_true", help="save every season again")
    a = ap.parse_args()
    build(a.league, a.rebuild)


if __name__ == "__main__":
    main()
