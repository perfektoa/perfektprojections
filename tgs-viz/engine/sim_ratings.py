"""
sim_ratings.py - the regression league's ratings, read from its own OOTP dump.

The regressions match each sim player's stats to his ratings. The stats come
from the yearly dump of each clone. Until 2026-12-25 the ratings came from one
hand-made export (calib/<LG>/Hitters.csv and Pitchers.csv). The TGS regression
league moved to OOTP 27 on 2026-12-08 and that file kept its OOTP 26 numbers.
OOTP 27 shows the hitting and pitching ratings of the same players on a wider
scale (an old 60 reads about 63), so every fitted line came out too steep.

Now the ratings come from the same dump as the stats (user rule, 2026-12-25:
the regressions always use the ratings the game simmed with). calibrate.py
calls refresh() before it reads a ratings file. No prompt, no manual export.

Where the ratings are, inside <league>.lg/dump/dump_<year>_yearly/csv:
    players_scouted_ratings.csv    one row per player. OOTP writes it when the
                                   league's CSV export has "additional complete
                                   scouted ratings" on. A regression league has
                                   no scouting, so these are the real ratings.
 or players_batting.csv + players_pitching.csv + players_fielding.csv
    (+ players_value.csv for OVR and POT), the full-export layout.

Source order: the newest clone dump that holds ratings, then the master
league's own dump. Each league reads only its own folders.

The files keep their layout: the header of the file on disk is the template.
A rating column takes the dump's value. Every other column (name, age, height,
contract) is carried over by player ID, because the dump does not hold it and
a regression league never changes its players.

    python sim_ratings.py --league TGS                 # show what would change
    python sim_ratings.py --league TGS --write
    python sim_ratings.py --league TGS --from "<a .lg folder or a dump csv folder>" --write
"""
import os
import re
import csv
import sys
import glob
import json
import argparse
import datetime

HERE = os.path.dirname(os.path.abspath(__file__))           # tgs-viz/engine
VIZ = os.path.dirname(HERE)
REPO = os.path.dirname(VIZ)
PROFILES_PATH = os.path.join(REPO, "ootp", "leagues.json")
SCOUTED = "players_scouted_ratings.csv"
TABLES = ("players_batting.csv", "players_pitching.csv", "players_fielding.csv")
SOURCE_JSON = "ratings_source.json"
MIN_SHARE = 0.90          # a dump that holds fewer of the file's players than this is not used

POS = {"2": "C", "3": "1B", "4": "2B", "5": "3B", "6": "SS", "7": "LF", "8": "CF", "9": "RF", "10": "DH"}
ROLE = {"11": "SP", "12": "RP", "13": "CL"}
FLD_POS = ("P", "C", "1B", "2B", "3B", "SS", "LF", "CF", "RF")

# file column -> dump column
_BAT = {"BABIP": "babip", "GAP": "gap", "POW": "power", "EYE": "eye", "K's": "strikeouts"}
_BAT_SPLIT = {"BA": "babip", "GAP": "gap", "POW": "power", "EYE": "eye", "K": "strikeouts"}
_BAT_POT = {"HT P": "babip", "GAP P": "gap", "POW P": "power", "EYE P": "eye", "K P": "strikeouts"}
_PIT = {"STU": "stuff", "HRR": "hra", "PBABIP": "pbabip", "CON": "control"}
_PITCHES = {"FB": "fastball", "CH": "changeup", "CB": "curveball", "SL": "slider", "SI": "sinker",
            "SP": "splitter", "CT": "cutter", "FO": "forkball", "CC": "circlechange",
            "SC": "screwball", "KC": "knucklecurve", "KN": "knuckleball"}
_FLD = {"C ABI": "catcher_ability", "C FRM": "catcher_framing", "C ARM": "catcher_arm",
        "IF RNG": "infield_range", "IF ERR": "infield_error", "IF ARM": "infield_arm",
        "TDP": "turn_doubleplay", "OF RNG": "outfield_range", "OF ERR": "outfield_error",
        "OF ARM": "outfield_arm"}
_RUN = {"SPE": "speed", "SR": "stealing_rate", "STE": "stealing", "RUN": "baserunning"}

COMMON = {"OVR": "overall_rating", "POT": "talent_rating"}
HIT_MAP = dict(COMMON)
HIT_MAP.update({c: f"batting_ratings_overall_{s}" for c, s in _BAT.items()})
HIT_MAP.update({f"{c} vL": f"batting_ratings_vsl_{s}" for c, s in _BAT_SPLIT.items()})
HIT_MAP.update({f"{c} vR": f"batting_ratings_vsr_{s}" for c, s in _BAT_SPLIT.items()})
HIT_MAP.update({c: f"batting_ratings_talent_{s}" for c, s in _BAT_POT.items()})
HIT_MAP.update({"BUN": "batting_ratings_misc_bunt", "BFH": "batting_ratings_misc_bunt_for_hit"})
HIT_MAP.update({c: f"fielding_ratings_{s}" for c, s in _FLD.items()})
HIT_MAP.update({c: f"running_ratings_{s}" for c, s in _RUN.items()})
HIT_MAP.update({p: f"fielding_rating_pos{i}" for i, p in enumerate(FLD_POS, start=1)})
HIT_MAP.update({f"{p} Pot": f"fielding_rating_pos{i}_pot" for i, p in enumerate(FLD_POS, start=1)})

PIT_MAP = dict(COMMON)
PIT_MAP.update({c: f"pitching_ratings_overall_{s}" for c, s in _PIT.items()})
PIT_MAP.update({f"{c} vL": f"pitching_ratings_vsl_{s}" for c, s in _PIT.items()})
PIT_MAP.update({f"{c} vR": f"pitching_ratings_vsr_{s}" for c, s in _PIT.items()})
PIT_MAP.update({f"{c} P": f"pitching_ratings_talent_{s}" for c, s in _PIT.items()})
PIT_MAP.update({c: f"pitching_ratings_pitches_{s}" for c, s in _PITCHES.items()})
PIT_MAP.update({f"{c}P": f"pitching_ratings_pitches_talent_{s}" for c, s in _PITCHES.items()})
PIT_MAP.update({"STM": "pitching_ratings_misc_stamina", "HLD": "pitching_ratings_misc_hold",
                "P": "fielding_rating_pos1", "P Pot": "fielding_rating_pos1_pot"})

# columns where the game writes 0 for "none" and the ratings file shows "-"
DASH_ZERO = (set(_PITCHES) | {c + "P" for c in _PITCHES} | set(FLD_POS) | {p + " Pot" for p in FLD_POS})


# ---------------------------------------------------------------- dump side
def _read(path):
    with open(path, newline="", encoding="utf-8", errors="replace") as fh:
        return list(csv.DictReader(fh))


def ratings_kind(csv_dir):
    """"scouted", "tables" or None: which ratings layout one dump csv folder holds."""
    if os.path.isfile(os.path.join(csv_dir, SCOUTED)):
        return "scouted"
    if all(os.path.isfile(os.path.join(csv_dir, t)) for t in TABLES):
        return "tables"
    return None


def dump_with_ratings(path):
    """(year, csv_dir, kind) of the newest dump under a .lg folder that holds
    ratings, or of the dump csv folder itself. None when there is none."""
    path = os.path.normpath(path)
    if os.path.isfile(os.path.join(path, "players_career_batting_stats.csv")) or ratings_kind(path):
        kind = ratings_kind(path)
        m = re.search(r"dump_(\d{4})_yearly", path)
        return (int(m.group(1)) if m else 0, path, kind) if kind else None
    found = []
    for d in glob.glob(os.path.join(path, "dump", "dump_*_yearly")):
        m = re.search(r"dump_(\d{4})_yearly$", d)
        csv_dir = os.path.join(d, "csv")
        kind = ratings_kind(csv_dir) if m else None
        if kind:
            found.append((int(m.group(1)), csv_dir, kind))
    return max(found) if found else None


def read_dump(csv_dir, kind=None):
    """{player_id: dump row} of one dump csv folder, in the scouted-file column names."""
    kind = kind or ratings_kind(csv_dir)
    out = {}
    if kind == "scouted":
        for r in _read(os.path.join(csv_dir, SCOUTED)):
            pid = (r.get("player_id") or "").strip()
            if not pid:
                continue
            own = (r.get("scouting_team_id") or "").strip() in ("", "0")
            # one row per player in a league with no scouting. With several rows, the
            # row that carries no scouting team is the game's own view.
            if pid not in out or own:
                out[pid] = r
        return out
    if kind == "tables":
        for name in TABLES:
            for r in _read(os.path.join(csv_dir, name)):
                pid = (r.get("player_id") or "").strip()
                if pid:
                    out.setdefault(pid, {}).update(r)
        val = os.path.join(csv_dir, "players_value.csv")
        if os.path.isfile(val):
            for r in _read(val):
                pid = (r.get("player_id") or "").strip()
                if pid in out:
                    out[pid]["overall_rating"] = r.get("oa_rating", "")
                    out[pid]["talent_rating"] = r.get("pot_rating", "")
        return out
    return out


def player_names(csv_dir):
    """{player_id: (name, age)} from players.csv when the dump has it, else {}."""
    p = os.path.join(csv_dir, "players.csv")
    if not os.path.isfile(p):
        return {}
    return {r["player_id"]: ((r.get("first_name", "").strip() + " " + r.get("last_name", "").strip()).strip(),
                             r.get("age", ""))
            for r in _read(p) if r.get("player_id")}


# ---------------------------------------------------------------- file side
def read_file(path):
    """(header, {ID: row dict}, order) of a ratings file. Rows with no ID are dropped."""
    if not os.path.isfile(path):
        return None, {}, []
    with open(path, newline="", encoding="utf-8", errors="replace") as fh:
        rd = csv.reader(fh)
        hdr = next(rd, None)
        rows, order = {}, []
        for row in rd:
            if not row or not row[0].strip():
                continue
            rows[row[0].strip()] = dict(zip(hdr, row))
            order.append(row[0].strip())
    return hdr, rows, order


def _cell(col, v):
    v = "" if v is None else str(v).strip()
    if col in DASH_ZERO and v in ("", "0"):
        return "-"
    return v


def build(dump, old_hdr, old_rows, old_order, colmap, pitchers, names=None):
    """(rows, stats) of one ratings file from the dump rows.
    rows = list of dicts in file order; stats = what changed against the old file."""
    names = names or {}
    mine = {pid: r for pid, r in dump.items() if ((r.get("position") or "").strip() == "1") == pitchers}
    ids = [i for i in old_order if i in mine]
    ids += sorted((i for i in mine if i not in old_rows), key=lambda x: int(x) if x.isdigit() else 0)
    rows, changed, cells = [], {}, 0
    for pid in ids:
        d, old = mine[pid], old_rows.get(pid)
        row = dict(old) if old else {c: "" for c in old_hdr}
        row[old_hdr[0]] = pid
        if not old:
            row["POS"] = (ROLE.get((d.get("role") or "").strip(), "SP") if pitchers
                          else POS.get((d.get("position") or "").strip(), ""))
            nm = names.get(pid)
            row["Name"] = nm[0] if nm else f"Player {pid}"
            if nm and "Age" in row:
                row["Age"] = nm[1]
        for col, dcol in colmap.items():
            if col not in row or dcol not in d:
                continue
            new = _cell(col, d[dcol])
            if old is not None and _cell(col, old.get(col)) != new:
                changed[col] = changed.get(col, 0) + 1
                cells += 1
            row[col] = new
        rows.append(row)
    stats = {"players": len(rows), "new_players": sum(1 for i in ids if i not in old_rows),
             "dropped_players": sum(1 for i in old_order if i not in mine),
             "changed_cells": cells, "changed_by_column": dict(sorted(changed.items(), key=lambda kv: -kv[1])),
             "share_of_old": (sum(1 for i in old_order if i in mine) / len(old_order)) if old_order else 1.0}
    return rows, stats


def write_file(path, hdr, rows, stamp):
    """Write a ratings file. The file it replaces is kept as <name>.bak-<stamp>."""
    if os.path.isfile(path):
        bak = f"{path}.bak-{stamp}"
        if not os.path.exists(bak):
            os.replace(path, bak)
    tmp = path + ".tmp"
    with open(tmp, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(hdr)
        for r in rows:
            w.writerow([r.get(c, "") for c in hdr])
    os.replace(tmp, path)


# ---------------------------------------------------------------- sources
def _sim_version(lg_dir):
    try:
        import calibrate
        return calibrate.sim_version(lg_dir)
    except Exception:                                  # noqa: BLE001  the version is a label only
        return None


def master_dir(league):
    """The league's master regression save (ootp/leagues.json "master"), or None."""
    try:
        with open(PROFILES_PATH, encoding="utf-8") as fh:
            prof = json.load(fh).get(league) or {}
    except (OSError, ValueError):
        return None
    name = prof.get("master")
    if not name:
        return None
    tools = os.path.join(VIZ, "tools")
    if tools not in sys.path:
        sys.path.insert(0, tools)
    try:
        import settings
        sg = settings.saved_games(str(prof.get("game") or "27"))
    except Exception:                                  # noqa: BLE001  no settings: no master fallback
        return None
    p = os.path.join(sg, f"{name}.lg") if sg else None
    return p if p and os.path.isdir(p) else None


def _lg_root(path):
    """The .lg folder a path sits in, else the path."""
    p = os.path.normpath(path)
    while p and not p.lower().endswith(".lg"):
        nxt = os.path.dirname(p)
        if nxt == p:
            return os.path.normpath(path)
        p = nxt
    return p


def find_source(league, clone_dirs):
    """(lg_dir, year, csv_dir, kind) of the ratings to use, or None.
    The newest clone dump with ratings, then the master league's own dump."""
    best = None
    for d in clone_dirs or []:
        hit = dump_with_ratings(d)
        if not hit:
            continue
        key = os.path.getmtime(os.path.join(hit[1], SCOUTED if hit[2] == "scouted" else TABLES[0]))
        if best is None or key > best[0]:
            best = (key, d, hit)
    if best:
        return (best[1],) + best[2]
    m = master_dir(league)
    hit = dump_with_ratings(m) if m else None
    return ((m,) + hit) if hit else None


def _digest(dump):
    """A stable fingerprint of the rating values of one dump."""
    cols = sorted(set(HIT_MAP.values()) | set(PIT_MAP.values()))
    return hash(tuple((pid, tuple(r.get(c, "") for c in cols)) for pid, r in sorted(dump.items())))


# ---------------------------------------------------------------- the step
def refresh(league, ratings_dir, clone_dirs=None, source=None, write=True, log=print):
    """Save the ratings of the league's own sims into ratings_dir/Hitters.csv and
    Pitchers.csv. Returns the source record, or None when no dump holds ratings
    (the files on disk then stay in use, and the log says so)."""
    hpath, ppath = os.path.join(ratings_dir, "Hitters.csv"), os.path.join(ratings_dir, "Pitchers.csv")
    if source:
        hit = dump_with_ratings(source)
        src = ((_lg_root(source),) + hit) if hit else None
    else:
        src = find_source(league, clone_dirs)
    if not src:
        age = ""
        if os.path.isfile(ppath):
            age = " (written " + datetime.date.fromtimestamp(os.path.getmtime(ppath)).isoformat() + ")"
        rec_p = os.path.join(ratings_dir, "ratings_source.json")
        if not clone_dirs and not source and os.path.isfile(rec_p):
            # No sim on disk to read (a recalibrate from the pile). The files on disk
            # came from a sim dump already: that is the normal state, not a fault.
            try:
                rec = json.load(open(rec_p, encoding="utf-8"))
                log(f"  sim ratings: no new sim on disk. The ratings files{age} came from "
                    f"{rec.get('source')} dump {rec.get('dump_year')} (OOTP {rec.get('ootp_version'):g}) "
                    f"and stay in use.")
                return None
            except Exception:       # noqa: BLE001  an unreadable record -> the warning below
                pass
        log(f"  !! SIM RATINGS: no dump of the {league} regression league holds ratings. "
            f"The ratings files on disk{age} stay in use.")
        log('     In the regression league, the CSV export options "show real player ratings" and '
            '"additional complete scouted ratings" must be on.')
        return None
    lg_dir, year, csv_dir, kind = src
    dump = read_dump(csv_dir, kind)
    names = player_names(csv_dir)
    hh, hrows, horder = read_file(hpath)
    ph, prows, porder = read_file(ppath)
    if not hh or not ph:
        log(f"  !! SIM RATINGS: {ratings_dir} has no Hitters.csv / Pitchers.csv to take the layout from.")
        return None
    new_h, sh = build(dump, hh, hrows, horder, HIT_MAP, False, names)
    new_p, sp = build(dump, ph, prows, porder, PIT_MAP, True, names)
    name = os.path.basename(lg_dir)
    if min(sh["share_of_old"], sp["share_of_old"]) < MIN_SHARE:
        log(f"  !! SIM RATINGS: the dump of {name} holds only {sh['share_of_old']:.0%} of the hitters and "
            f"{sp['share_of_old']:.0%} of the pitchers in the ratings files. Not used; the files on disk stay.")
        return None
    # every clone of one master has the same players: a clone that disagrees is a warning
    odd = []
    for d in clone_dirs or []:
        if os.path.normcase(os.path.normpath(d)) == os.path.normcase(os.path.normpath(lg_dir)):
            continue
        other = dump_with_ratings(d)
        if other and _digest(read_dump(other[1], other[2])) != _digest(dump):
            odd.append(os.path.basename(d))
    if odd:
        log(f"  !! SIM RATINGS: the ratings in {', '.join(odd)} differ from {name}. "
            f"A regression league must have development and aging off.")
    changed = sh["changed_cells"] + sp["changed_cells"] + sh["new_players"] + sp["new_players"] \
        + sh["dropped_players"] + sp["dropped_players"]
    ver = _sim_version(lg_dir)
    rec = {"league": league, "source": name, "dump_year": year, "layout": kind,
           "ootp_version": ver, "hitters": sh, "pitchers": sp,
           "saved": datetime.datetime.now().isoformat(timespec="seconds")}
    vtxt = f"OOTP {ver:.0f}" if isinstance(ver, float) else "OOTP version not read"
    if not changed:
        log(f"  sim ratings: {name} dump {year} ({vtxt}) matches the ratings files "
            f"({sh['players']} hitters, {sp['players']} pitchers). No change.")
    else:
        top = ", ".join(f"{c} {n}" for c, n in list({**sp["changed_by_column"], **sh["changed_by_column"]}.items())[:6])
        log(f"  sim ratings: {'saved' if write else 'WOULD save'} from {name} dump {year} ({vtxt}): "
            f"{sh['players']} hitters, {sp['players']} pitchers, {sh['changed_cells'] + sp['changed_cells']:,} "
            f"rating values changed" + (f" ({top})" if top else ""))
        if write:
            stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
            write_file(hpath, hh, new_h, stamp)
            write_file(ppath, ph, new_p, stamp)
            rec["replaced_files_kept_as"] = f"*.bak-{stamp}"
    if write:
        tmp = os.path.join(ratings_dir, SOURCE_JSON + ".tmp")
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(rec, fh, indent=1)
        os.replace(tmp, os.path.join(ratings_dir, SOURCE_JSON))
    rec["rows"] = {"hitters": new_h, "pitchers": new_p}
    return rec


def main():
    ap = argparse.ArgumentParser(description="Save the regression league's ratings from its own OOTP dump.")
    ap.add_argument("--league", required=True, choices=["TGS", "BLM"])
    ap.add_argument("--from", dest="source", help="a .lg folder or a dump csv folder (default: the league's "
                    "newest clone dump with ratings, then its master league)")
    ap.add_argument("--dumps", help="glob of the clone .lg folders")
    ap.add_argument("--dir", help="folder of Hitters.csv / Pitchers.csv (default calib/<LG>)")
    ap.add_argument("--write", action="store_true", help="write the files (default: show what would change)")
    a = ap.parse_args()
    d = a.dir or os.path.join(HERE, "calib", a.league)
    clones = sorted(glob.glob(a.dumps)) if a.dumps else []
    rec = refresh(a.league, d, clones, source=a.source, write=a.write)
    if rec:
        for side in ("hitters", "pitchers"):
            s = rec[side]
            print(f"  {side}: {s['players']} players, {s['new_players']} new, {s['dropped_players']} dropped, "
                  f"{s['changed_cells']:,} values changed")
            for c, n in list(s["changed_by_column"].items())[:40]:
                print(f"      {c:10s} {n}")
    sys.exit(0 if rec else 1)


if __name__ == "__main__":
    main()
