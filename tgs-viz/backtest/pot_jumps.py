"""Potential jumps: who had Pot or a potential rating move in the recent pulls.

User, 2026-10-28: "how crucial it is to find guys the second they increase like
that because you dont want to be late". The growth columns and the ML compare
the latest pull with one about a game-year back, so a player who is newer than
that (a new draft or international class) shows no growth at all. This file
shows every move inside the last WINDOW_DAYS game days, pull by pull, for
players aged 16-26.

Rules:
  - Pulls in game order, asof snapshots left out (live pulls only).
  - Each pair of neighbouring pulls is read on its own. When a potential
    rating's league-wide median moves in a pair (a re-scale: TGS 2045-10-02 to
    2045-11-05, PBABIP P median -5), that median is taken off every player's
    change for that rating. The pair itself is kept: it is OOTP's end-of-season
    development pass, where most potentials drop and the few that rise are the
    jumps this file is for (Yauris Sotomayor, Power +5 there).
  - A move = a core potential rating changed. Pot alone is not a move: in TGS
    it drifts by 1 for about 70% of players in a normal week (league
    re-scaling), so it shows only as the net change over the window. Pot counts
    only over pairs where the listed position did not change (OOTP grades Pot
    at the listed position).
  - A reused player ID (different name, or an impossible age step) is skipped
    for that pair (dev_signals.same_person).
  - Ratings are taken as they are: no smoothing.

Writes public/data/<LG>/pot_jumps.json:
  {generated, league, window: {...}, players: {pid: {pot, steps, last, new,
   moves: [[game date, "Pot +1, Power +5"], ...]}}}
  pot   = net Pot change over the window (same-position pairs only)
  up    = the rises only, in 5-point steps (Power +5 with Avoid K -5 = 1 up, 0 net)
  steps = net change of the core potential ratings, in 5-point steps
  last  = game date of the latest pull where something moved
  new   = True when that move is in the latest pull

Run by dev_signals.py --write (every pull and every bat that runs dev
signals), or alone: py -3.14 tgs-viz/backtest/pot_jumps.py --league TGS --write
"""
import argparse
import datetime
import json
import os
import sqlite3
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
VIZ = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import pull_order as PO                                      # noqa: E402

DB_PATH = PO.DB_PATH
DATA_DIR = os.path.join(VIZ, "public", "data")
WINDOW_DAYS = 183                  # half a game-year of pulls
AGE_MIN, AGE_MAX = 16, 26
PIT_POS = ("SP", "RP", "CL")

# Core potential ratings (ratings_db column names) and the words the app shows.
POT_COLS = {
    "H": [("HT P", "BABIP"), ("GAP P", "Gap"), ("POW P", "Power"), ("EYE P", "Eye"), ("K P", "Avoid K")],
    "P": [("STU P", "Stuff"), ("HRR P", "HR"), ("PBABIP P", "PBABIP"), ("CON P", "Control")],
}


def role_of(rec):
    return "P" if str(rec.get("pos") or "").strip().upper() in PIT_POS else "H"


MEDIAN_SHIFT = 2.5                 # a column whose league median moves this much is re-scaled


def column_shifts(old, new):
    """{column: league-wide median change} for the potential columns whose
    median moved at least MEDIAN_SHIFT points in this pair (every shared player)."""
    import statistics
    out = {}
    for cols in POT_COLS.values():
        for col, _label in cols:
            ds = [n[col] - old[p][col] for p, n in new.items()
                  if p in old and n.get(col) is not None and old[p].get(col) is not None]
            if len(ds) >= 200:
                m = statistics.median(ds)
                if abs(m) >= MEDIAN_SHIFT:
                    out[col] = m
    return out


def pair_moves(old, new, span_years, same_person, shifts=None):
    """{pid: (d_pot or None, [(label, delta)], steps)} for one pull pair.
    shifts = {column: league median change} taken off each player's change."""
    shifts = shifts or {}
    out = {}
    for pid, n in new.items():
        o = old.get(pid)
        if not o:
            continue
        try:
            age = int(float(n.get("age")))
        except (TypeError, ValueError):
            continue
        if not (AGE_MIN <= age <= AGE_MAX):
            continue
        if not same_person({"name": n.get("name"), "age": n.get("age")},
                           {"name": o.get("name"), "age": o.get("age")}, span_years):
            continue
        role = role_of(n)
        if role != role_of(o):
            continue
        d_pot = None
        if str(o.get("pos") or "").strip() == str(n.get("pos") or "").strip():
            a, b = o.get("Pot"), n.get("Pot")
            if a is not None and b is not None and a != b:
                d_pot = b - a
        moves = []
        for col, label in POT_COLS[role]:
            a, b = o.get(col), n.get(col)
            if a is not None and b is not None:
                d = (b - a) - shifts.get(col, 0.0)
                if d:
                    moves.append((label, d))
        if d_pot is None and not moves:
            continue
        out[pid] = (d_pot, moves, sum(d for _l, d in moves) / 5.0)
    return out


def words(d_pot, moves):
    parts = []
    if d_pot:
        parts.append(f"Pot {d_pot:+.0f}")
    parts += [f"{label} {d:+.0f}" for label, d in moves]
    return ", ".join(parts)


def measure(conn, league, log=print):
    import ratings_db as RDB
    import dev_signals as DS
    pulls = DS.league_pulls(conn, league)
    gdates = DS.game_dates(league, pulls)
    live = [pid for pid, _rd, _ts in pulls if not DS.is_asof(pulls, pid) and pid in gdates]
    window = {"days": WINDOW_DAYS, "pulls": [], "shifts": []}
    if len(live) < 2:
        window["note"] = "fewer than two dated pulls: nothing to compare"
        return window, {}
    to_id = live[-1]
    to_date = gdates[to_id]
    start = to_date - datetime.timedelta(days=WINDOW_DAYS)
    ids = [p for p in live if gdates[p] >= start]
    before = [p for p in live if gdates[p] < start]
    if before:
        ids = [before[-1]] + ids          # the pull just before the window starts the first pair
    window.update(from_date=str(gdates[ids[0]]), to_date=str(to_date), latest_pull=to_id)
    players = {}
    prev_map = RDB.load_pull_map(conn, ids[0])
    for a, b in zip(ids, ids[1:]):
        new_map = RDB.load_pull_map(conn, b)
        span = (gdates[b] - gdates[a]).days / 365.25
        shifts = column_shifts(prev_map, new_map)
        if shifts:
            window["shifts"].append(f"{gdates[a]} to {gdates[b]}: league median taken off "
                                    + ", ".join(f"{c} {m:+.0f}" for c, m in shifts.items()))
        window["pulls"].append(str(gdates[b]))
        for pid, (d_pot, moves, steps) in pair_moves(prev_map, new_map, span, DS.same_person, shifts).items():
            e = players.setdefault(pid, {"pot": 0.0, "up": 0.0, "steps": 0.0, "moves": []})
            e["pot"] += d_pot or 0.0
            if not moves:
                continue                  # Pot drift alone is not a move
            e["steps"] += steps
            e["up"] += sum(d for _l, d in moves if d > 0) / 5.0
            e["moves"].append([str(gdates[b]), words(d_pot, moves)])
            e["last"] = str(gdates[b])
            e["new"] = b == to_id
        prev_map = new_map
    players = {pid: e for pid, e in players.items() if e["moves"]}
    for e in players.values():
        e["pot"] = round(e["pot"], 1)
        e["steps"] = round(e["steps"], 1)
        e["up"] = round(e["up"], 1)
    log(f"{league}: {len(players)} players aged {AGE_MIN}-{AGE_MAX} moved in the last {WINDOW_DAYS} game days "
        f"({len(window['pulls'])} pull pairs read, {len(window['shifts'])} with a league median taken off); "
        f"{sum(1 for e in players.values() if e['new'])} in the latest pull, "
        f"{sum(1 for e in players.values() if e['pot'] > 0 or e['steps'] > 0)} net up")
    return window, players


def write(league, window, players):
    payload = {
        "generated": datetime.datetime.now().isoformat(timespec="seconds"),
        "league": league,
        "definition": {
            "pot": "net Pot change over the window (only pulls where his listed position did not change)",
            "up": "rises of the core potential ratings over the window, in 5-point steps (drops not netted)",
            "steps": "net change of the core potential ratings, in 5-point steps",
            "last": "game date of the latest pull where something moved",
            "new": "true when that move is in the latest pull",
            "moves": "each pull where something moved: game date and what moved",
        },
        "window": window,
        "players": players,
    }
    out = os.path.join(DATA_DIR, league, "pot_jumps.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, separators=(",", ":"))
    return out


def run(conn, league, do_write, log=print):
    window, players = measure(conn, league, log=log)
    if do_write:
        log(f"  wrote {write(league, window, players)}")
    return window, players


def main(argv=None):
    ap = argparse.ArgumentParser(description="Pot and potential-rating moves in the recent pulls (ages 16-26)")
    ap.add_argument("--league", required=True)
    ap.add_argument("--write", action="store_true", help="write public/data/<LG>/pot_jumps.json")
    ap.add_argument("--db", default=DB_PATH)
    args = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(errors="replace")
    except (AttributeError, ValueError):
        pass
    conn = sqlite3.connect(args.db)
    try:
        run(conn, args.league.upper(), args.write)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
