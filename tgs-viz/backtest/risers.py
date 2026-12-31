"""Risers: the young players whose Pot is going up, with the dates of their jumps.

User, 2026-12-14: "catch the guys growing throughout the year or over the course
of their career ... with ideally date of big jumps. So i can estimate if it is
dev lab, or normal dev ... guys who look like they are coming up from out of
nowhere ... the point is finding guys who are gettable."

This file reads the WHOLE ratings archive of one league (past-date snapshots and
every pull), not the last few pulls.

Who is in the file:
  - In the latest pull, age 26 or younger, in an MLB-world org or a free agent
    (foreign-league rows and the draft pool are left out).
  - His Pot went up by MIN_GAIN or more over at least one window:
    last 60 days, this season (since the first April pull), last 12 months,
    or his whole career on file.

How the numbers are read:
  - Pot and Ovr are OOTP's own grades. They stay level across a league-wide
    re-scale of the single ratings (TGS 2045-11-05, the OOTP 27 move: every
    rating total dropped 5 to 10 points, Pot and Ovr moved 0.1 to 0.4). The
    career lines and the gains use them for that reason.
  - A gain is the sum of the pull-to-pull changes over pulls where his listed
    position did not change (OOTP grades Pot and Ovr at the listed position).
    A position change is listed on its own, with the Pot and Ovr change of
    that pull.
  - A pull whose Pot values the next pull takes back league-wide is a bad
    snapshot (TGS 2046-01-01). Its Pot is left out. Nothing else is smoothed.
  - A reused player ID (different name, or an impossible age step) starts a
    new career at that pull (dev_signals.same_person).
  - Jumps are dated only where two pulls of the player are JUMP_GAP_DAYS or
    less apart. A jump = a core rating or a core potential rating went up,
    or Pot / Ovr went up BIG_GRADE or more. "big" = the core rises of one
    pull add up to BIG_POINTS or more, or Pot / Ovr went up BIG_GRADE or more,
    or a pitcher shows a new pitch. A jump's words also name the other ratings
    that went up in that pull (single pitches, stamina, speed, defense).
    "one" = one core rating alone went up (with or without its own
    potential): what a lab result looks like. Normal development can also
    move one rating, so "one" means "could be the lab", not "is the lab".

Writes public/data/<LG>/risers.json:
  {generated, league, pulls: [game date, ...], windows: {key: {from, label}},
   skipped_pot: [game date, ...],
   players: {pid: {n, a, p, o, l, r, pot, ovr, f, P: [...], O: [...],
                   w: {key: [pot gain, ovr gain, pot at start, ovr at start, start index]},
                   ev: [[pull index, words, big, one]],
                   pc: [[pull index, from pos, to pos, pot change, ovr change]]}}}
  f = index (into pulls) of P[0] / O[0]; P and O run to the latest pull.

Run by dev_signals.py --write (every pull and every job that runs dev
signals), or alone: py -3.14 tgs-viz/backtest/risers.py --league TGS --write
"""
import argparse
import datetime
import json
import os
import sqlite3
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
VIZ = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import pull_order as PO                                      # noqa: E402

DB_PATH = PO.DB_PATH
DATA_DIR = os.path.join(VIZ, "public", "data")

AGE_MAX = 26
MIN_GAIN = 3.0            # Pot points over a window to be in the file
JUMP_GAP_DAYS = 45        # jumps are dated only across pulls this close
BIG_POINTS = 10.0         # rises of one pull that make a jump "big"
BIG_GRADE = 3.0           # Pot or Ovr rise of one pull that makes a jump "big"
PIT_POS = ("SP", "RP", "CL")
OUT_LEVS = ("-", "AMA")   # foreign-league rows, the draft pool

# Core ratings: (current columns, potential column, the word the app shows).
HIT = [(("BA vR", "BA vL"), "HT P", "BABIP"), (("GAP vR", "GAP vL"), "GAP P", "Gap"),
       (("POW vR", "POW vL"), "POW P", "Power"), (("EYE vR", "EYE vL"), "EYE P", "Eye"),
       (("K vR", "K vL"), "K P", "Avoid K")]
PIT = [(("STU",), "STU P", "Stuff"), (("HRR",), "HRR P", "HRR"),
       (("PBABIP",), "PBABIP P", "PBABIP"), (("CON",), "CON P", "Control")]
# Other ratings named in a jump's words when they go up (they move Pot and Ovr
# too). They do not count toward "big", except a new pitch.
PITCHES = ["FB", "CH", "CB", "SL", "SI", "SP", "CT", "FO", "CC", "SC", "KC", "KN"]
OTHER = {
    "P": [(c, c) for c in PITCHES] + [(c + "P", c + " pot") for c in PITCHES] + [("STM", "Stamina")],
    "H": [(c, c) for c in ("SPE", "SR", "STE", "RUN", "IF RNG", "IF ERR", "IF ARM", "TDP",
                           "OF RNG", "OF ERR", "OF ARM", "C ABI", "C FRM", "C ARM")],
}
PITCH_COLS = set(PITCHES) | {c + "P" for c in PITCHES}
OTHER_SHOWN = 4           # other ratings named per jump; the rest are counted
RATED_FLOOR = 20          # OOTP fills an absent skill (a pitch he does not throw) with 0
RATING_COLS = sorted({c for grp in (HIT, PIT) for cur, pot, _w in grp for c in cur + (pot,)}
                     | {c for grp in OTHER.values() for c, _w in grp})

# Bad-snapshot test (Pot): the next pull takes the changes back league-wide.
GLITCH_SD = 2.0
GLITCH_CORR = -0.6
GLITCH_MIN_N = 500


def role_of(pos):
    return "P" if str(pos or "").strip().upper() in PIT_POS else "H"


def pos_key(pos):
    """Listed position for the "did his position change" test. A closer and a
    reliever are one position: OOTP grades both as a reliever."""
    p = str(pos or "").strip().upper()
    return "RP" if p == "CL" else p


def parse_date(s):
    return datetime.date.fromisoformat(str(s)[:10])


def dated_pulls(conn, league):
    """[(pull_id, game date, source)] oldest first, one pull per game date.
    When two pulls share a date the later one in the order wins, and a pull
    of the app wins over a past-date snapshot."""
    rows, game = PO.ordered(conn, league, log=lambda *_a, **_k: None)
    out = []
    for r in rows:
        d = game.get(r[0])
        if not d:
            continue
        item = (int(r[0]), parse_date(d), r[3])
        if out and out[-1][1] == item[1]:
            if item[2] == PO.ASOF and out[-1][2] != PO.ASOF:
                continue
            out[-1] = item
        else:
            out.append(item)
    return out


def load_rows(conn, pull_id):
    """{pid: (name, age, pos, org, lev, Pot, Ovr, {rating column: value})} of one pull."""
    import ratings_db as RDB
    cols = ["Pot", "Ovr"] + RATING_COLS
    q = "SELECT player_id, name, age, pos, org, lev, {} FROM ratings WHERE pull_id=?".format(
        ", ".join(f'"{RDB.COL2SQL[c]}"' for c in cols))
    out = {}
    for row in conn.execute(q, (pull_id,)):
        vals = {c: float(v) for c, v in zip(RATING_COLS, row[8:]) if v is not None}
        out[str(row[0])] = (row[1], row[2], (str(row[3]).strip() if row[3] else None), row[4], row[5],
                            None if row[6] is None else float(row[6]),
                            None if row[7] is None else float(row[7]), vals)
    return out


def is_glitch(prev, mid, nxt):
    """True when `mid` is a bad Pot snapshot: the Pot changes into it are wide
    and the next pull takes them back (same listed position in all three)."""
    d1, d2 = [], []
    for pid, m in mid.items():
        a, c = prev.get(pid), nxt.get(pid)
        if not a or not c or a[5] is None or m[5] is None or c[5] is None:
            continue
        if not (pos_key(a[2]) == pos_key(m[2]) == pos_key(c[2])):
            continue
        d1.append(m[5] - a[5])
        d2.append(c[5] - m[5])
    if len(d1) < GLITCH_MIN_N or statistics.pstdev(d1) < GLITCH_SD or statistics.pstdev(d2) == 0:
        return False
    return statistics.correlation(d1, d2) <= GLITCH_CORR


def cur_value(vals, cols):
    """Mean of the current columns of one core rating (vR / vL for a hitter), or None."""
    got = [vals.get(c) for c in cols]
    return None if any(v is None for v in got) else sum(got) / len(got)


def fmt(d):
    return f"{d:+.0f}" if float(d).is_integer() else f"{d:+.1f}"


def step_event(a, b, same_pos, pot_ok):
    """One pull pair of one player -> (words, big, one) or None when nothing went up.
    a, b = rows of load_rows; pot_ok = both Pot values can be read."""
    role = role_of(b[2])
    if role != role_of(a[2]):
        return None
    parts, up, moved = [], 0.0, set()
    for cols, pcol, word in (PIT if role == "P" else HIT):
        ds = [(c, b[7].get(c), a[7].get(c)) for c in cols]
        ds = [(c, n - o) for c, n, o in ds if n is not None and o is not None]
        rises = [(c, d) for c, d in ds if d > 0]
        if rises:
            moved.add(word)
            up += sum(d for _c, d in ds if d > 0) / len(cols)
            if len(rises) == len(cols) and len({d for _c, d in rises}) == 1:
                parts.append(f"{word} {fmt(rises[0][1])}")
            else:
                parts += [f"{word} {c.split()[-1]} {fmt(d)}" for c, d in rises]
        n, o = b[7].get(pcol), a[7].get(pcol)
        if n is not None and o is not None and n - o > 0:
            moved.add(word)
            up += n - o
            parts.append(f"{word} pot {fmt(n - o)}")
    other, new_pitch = [], False
    for col, word in OTHER[role]:
        n, o = b[7].get(col), a[7].get(col)
        if n is None or n < RATED_FLOOR:
            continue
        if col in PITCH_COLS and (o is None or o < RATED_FLOOR):
            if o is not None:             # o None = the older pull does not carry the column
                other.append(f"new {word} {n:.0f}")
                new_pitch = True
        elif o is not None and o >= RATED_FLOOR and n - o > 0:
            other.append(f"{word} {fmt(n - o)}")
    d_pot = (b[5] - a[5]) if (same_pos and pot_ok and a[5] is not None and b[5] is not None) else None
    d_ovr = (b[6] - a[6]) if (same_pos and a[6] is not None and b[6] is not None) else None
    grade_up = (d_pot is not None and d_pot >= BIG_GRADE) or (d_ovr is not None and d_ovr >= BIG_GRADE)
    if not parts and not grade_up and not new_pitch:
        return None
    parts += other[:OTHER_SHOWN]
    if len(other) > OTHER_SHOWN:
        parts.append(f"{len(other) - OTHER_SHOWN} more")
    if d_pot:
        parts.append(f"Pot {fmt(d_pot)}")
    if d_ovr:
        parts.append(f"Ovr {fmt(d_ovr)}")
    big = up >= BIG_POINTS or grade_up or new_pitch
    return ", ".join(parts), big, len(moved) == 1 and not other


def window_starts(pulls, latest):
    """{key: (index of the first pull of the window, label)}; pulls up to `latest`."""
    dates = [p[1] for p in pulls[:latest + 1]]
    end = dates[-1]

    def at_or_before(d):
        idx = [i for i, x in enumerate(dates) if x <= d]
        return idx[-1] if idx else 0

    year = end.year if end >= datetime.date(end.year, 4, 1) else end.year - 1
    opening = [i for i, x in enumerate(dates) if x >= datetime.date(year, 4, 1)]
    return {
        "d60": (at_or_before(end - datetime.timedelta(days=60)), "Last 60 days"),
        "season": (opening[0] if opening else 0, "This season"),
        "y1": (at_or_before(end - datetime.timedelta(days=365)), "Last 12 months"),
        "career": (0, "Whole career"),
    }


def measure(conn, league, log=print):
    import ratings_db as RDB
    import dev_signals as DS
    pulls = dated_pulls(conn, league)
    live = [i for i, p in enumerate(pulls) if p[2] != PO.ASOF]
    if len(pulls) < 2 or not live:
        return {"pulls": [], "windows": {}, "skipped_pot": [], "note": "fewer than two dated pulls"}, {}
    latest = live[-1]
    pulls = pulls[:latest + 1]
    wins = window_starts(pulls, latest)
    names = RDB._org_name_map(league)

    last_rows = load_rows(conn, pulls[latest][0])
    keep = set()
    for pid, r in last_rows.items():
        try:
            age = float(r[1])
        except (TypeError, ValueError):
            continue
        if age <= AGE_MAX and str(r[4] or "") not in OUT_LEVS and r[5] is not None:
            keep.add(pid)

    series = {pid: [] for pid in keep}       # pid -> [(pull index, row)]
    skipped = set()
    window3 = []
    for i, (pull_id, _d, _src) in enumerate(pulls):
        rows = last_rows if i == latest else load_rows(conn, pull_id)
        for pid in keep:
            r = rows.get(pid)
            if r is not None:
                series[pid].append((i, r))
        window3.append((i, rows))
        if len(window3) == 3:
            (ia, ra), (ib, rb), (ic, rc) = window3
            close = ((pulls[ib][1] - pulls[ia][1]).days <= JUMP_GAP_DAYS
                     and (pulls[ic][1] - pulls[ib][1]).days <= JUMP_GAP_DAYS)
            if close and is_glitch(ra, rb, rc):
                skipped.add(ib)
            window3.pop(0)

    players = {}
    for pid in keep:
        s = series[pid]
        # A reused ID: keep only the newest run of the same person.
        cut = 0
        for k in range(len(s) - 1, 0, -1):
            span = (pulls[s[k][0]][1] - pulls[s[k - 1][0]][1]).days / 365.25
            if not DS.same_person({"name": s[k][1][0], "age": s[k][1][1]},
                                  {"name": s[k - 1][1][0], "age": s[k - 1][1][1]}, span):
                cut = k
                break
        s = s[cut:]
        if len(s) < 2:
            continue
        pot_of = lambda i, r: None if i in skipped else r[5]      # noqa: E731
        # Pull-to-pull steps over the pulls where the grade can be read.
        steps = {"pot": [], "ovr": []}      # (index, change, same position, index of the pull before)
        for key, get in (("pot", pot_of), ("ovr", lambda i, r: r[6])):
            prev = None
            for i, r in s:
                v = get(i, r)
                if v is None:
                    continue
                if prev is not None:
                    steps[key].append((i, v - prev[1], pos_key(prev[2]) == pos_key(r[2]), prev[0]))
                prev = (i, v, r[2])
        w = {}
        best = None
        for key, (start, _label) in wins.items():
            first = next((i for i, _r in s if i >= start), None)
            if first is None or first >= s[-1][0]:
                continue
            row0 = next(r for i, r in s if i == first)
            gain = {k: sum(d for _i, d, same, before in steps[k] if before >= first and same) for k in steps}
            pot0 = next((pot_of(i, r) for i, r in s if i >= first and pot_of(i, r) is not None), None)
            w[key] = [RDB._jsnum(gain["pot"]), RDB._jsnum(gain["ovr"]), RDB._jsnum(pot0), RDB._jsnum(row0[6]), first]
            best = gain["pot"] if best is None else max(best, gain["pot"])
        if best is None or best < MIN_GAIN:
            continue
        events, moves = [], []
        for (ia, a), (ib, b) in zip(s, s[1:]):
            same_pos = pos_key(a[2]) == pos_key(b[2])
            if not same_pos:
                d_pot = (b[5] - a[5]) if (ia not in skipped and ib not in skipped
                                          and a[5] is not None and b[5] is not None) else None
                d_ovr = (b[6] - a[6]) if (a[6] is not None and b[6] is not None) else None
                moves.append([ib, a[2], b[2], RDB._jsnum(d_pot), RDB._jsnum(d_ovr)])
            if (pulls[ib][1] - pulls[ia][1]).days > JUMP_GAP_DAYS:
                continue
            ev = step_event(a, b, same_pos, ia not in skipped and ib not in skipped)
            if ev:
                events.append([ib, ev[0], 1 if ev[1] else 0, 1 if ev[2] else 0])
        now = s[-1][1]
        first = s[0][0]
        by_i = dict(s)
        org = str(now[3] or "").strip()
        is_fa = str(now[4] or "") == "FA" or org in ("", "0", "None")
        players[pid] = {
            "n": now[0], "a": RDB._jsnum(now[1]), "p": now[2],
            "o": "FA" if is_fa else names.get(org, org), "l": now[4], "r": role_of(now[2]),
            "pot": RDB._jsnum(now[5]), "ovr": RDB._jsnum(now[6]), "f": first,
            "P": [RDB._jsnum(pot_of(i, by_i[i])) if i in by_i else None for i in range(first, latest + 1)],
            "O": [RDB._jsnum(by_i[i][6]) if i in by_i else None for i in range(first, latest + 1)],
            "w": w, "ev": events, "pc": moves,
        }
    meta = {
        "pulls": [str(p[1]) for p in pulls],
        "windows": {k: {"from": str(pulls[i][1]), "label": label} for k, (i, label) in wins.items()},
        "skipped_pot": [str(pulls[i][1]) for i in sorted(skipped)],
    }
    counts = {k: sum(1 for e in players.values() if k in e["w"] and e["w"][k][0] >= 5) for k in wins}
    log(f"{league}: {len(players)} risers aged {AGE_MAX} or younger (Pot up {MIN_GAIN:.0f}+ over a window) "
        f"out of {len(keep)} read, {len(pulls)} pulls {meta['pulls'][0]} to {meta['pulls'][-1]}; "
        f"Pot up 5+: " + ", ".join(f"{wins[k][1].lower()} {n}" for k, n in counts.items())
        + (f"; Pot left out for {', '.join(meta['skipped_pot'])} (the next pull took it back)" if skipped else ""))
    return meta, players


def write(league, meta, players):
    payload = {
        "generated": datetime.datetime.now().isoformat(timespec="seconds"),
        "league": league,
        "definition": {
            "who": f"age {AGE_MAX} or younger in the latest pull, in an MLB-world org or a free agent, "
                   f"Pot up {MIN_GAIN:.0f} or more over at least one window",
            "w": "per window: [Pot gain, Ovr gain, Pot at the start, Ovr at the start, index of the start pull]; "
                 "gains leave out pulls where his listed position changed",
            "P": "Pot at each pull from index f to the latest pull (null = not in that pull, or a bad snapshot)",
            "O": "Ovr at each pull from index f to the latest pull",
            "ev": f"[pull index, what went up, big, one]: pulls {JUMP_GAP_DAYS} days or less apart only; "
                  f"big = core rises add up to {BIG_POINTS:.0f}+ points, or Pot / Ovr up {BIG_GRADE:.0f}+, "
                  "or a new pitch; one = one core rating alone went up",
            "pc": "[pull index, position before, position after, Pot change, Ovr change] of each position change",
        },
        **meta,
        "players": players,
    }
    out = os.path.join(DATA_DIR, league, "risers.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    tmp = out + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, out)
    return out


def run(conn, league, do_write, log=print):
    meta, players = measure(conn, league, log=log)
    if do_write:
        log(f"  wrote {write(league, meta, players)}")
    return meta, players


def main(argv=None):
    ap = argparse.ArgumentParser(description="Young players whose Pot is going up, with the dates of their jumps")
    ap.add_argument("--league", required=True)
    ap.add_argument("--write", action="store_true", help="write public/data/<LG>/risers.json")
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
