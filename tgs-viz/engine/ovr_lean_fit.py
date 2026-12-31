"""OVR lean: what a player's OVR says beyond his shown ratings (TGS).

The 20-80 ratings are shown in 5-point steps. OVR is shown in 1-point steps and
OOTP builds it from the exact ratings, so OVR carries part of what the steps
hide. This script measures how much.

  lab    the sim archive (calib/TGS Batting/Pitching/Fielding.csv, every clone
         season pooled per player) against the lab ratings (Hitters.csv,
         Pitchers.csv). Outcome = real results over a very large sample.
  live   full real seasons (2044, 2045) against the mid-season ratings pull of
         that season (backtest/vintages/TGS). Completed seasons only.

The lab is a standardized league (every player 27, no vR/vL splits, one
velocity and ground-ball type) and its OVR runs on a tighter scale than the
live league's: +10 on every batting rating buys fewer OVR points there. So a
lab slope is restated per LIVE OVR point (ovr_scale) before the two are
compared. The live slope is the one that speaks for the real league.

Method: weighted least squares of the outcome on the shown ratings AND OVR.
The OVR coefficient is then the value of one OVR point at EQUAL shown ratings
(same number as residualizing both sides on the ratings first). Controls:
every batting / pitching rating vs R and vs L, their squares and a bend at 50,
running, the listed position, and the defensive tools of that position.

Output: calib/TGS/ovr_lean.json, stamped wired = false. Nothing in the engine
or the app reads it. Run:  python engine/ovr_lean_fit.py
Light job: one core, about a minute.
"""
import csv
import gzip
import json
import math
import os
import sys
import time
from collections import Counter, defaultdict

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
LEAGUE = "TGS"
CAL = os.path.join(HERE, "calib", LEAGUE)
VINT = os.path.join(ROOT, "backtest", "vintages", LEAGUE)
ACTUALS = os.path.join(ROOT, "backtest", "actuals", LEAGUE)
CACHE = os.path.join(ROOT, "ingest", ".cache")
LIVE_YEARS = (2044, 2045)
MLB_LEAGUE_ID = 100          # TGS MLB in the StatsPlus feed (Japan has its own id)

SK_H = ["BA", "GAP", "POW", "EYE", "K"]
RUN = ["SPE", "SR", "STE", "RUN"]
IF4 = ["IF_RNG", "IF_ERR", "IF_ARM", "TDP"]
OF3 = ["OF_RNG", "OF_ERR", "OF_ARM"]
GROUP_TOOLS = {"C": ["C_ABI", "C_FRM", "C_ARM"], "1B": ["IF_RNG", "IF_ERR", "IF_ARM"],
               "2B": IF4, "3B": IF4, "SS": IF4, "LF": OF3, "CF": OF3, "RF": OF3}
POS_H = ["C", "1B", "2B", "3B", "SS", "LF", "CF", "RF", "DH"]
POS_CODE = {"C": 2, "1B": 3, "2B": 4, "3B": 5, "SS": 6, "LF": 7, "CF": 8, "RF": 9}
SK_P = ["STU", "HRR", "PBABIP", "CON"]
PITCHES = ["FB", "CH", "CB", "SL", "SI", "SP", "CT", "FO", "CC", "SC", "KC", "KN"]
HIT_F = ["pa", "ab", "ibb", "hp", "bb", "hr", "k", "h", "d", "t", "sb", "cs", "sf"]
PIT_F = ["bf", "g", "gs", "hp", "bb", "k", "hra", "ha", "sa", "da", "ta", "iw", "ab", "sf", "r", "outs"]
VS_R_SHARE = 0.72            # share of PA vs RHP used to blend the two split ratings


def num(v):
    try:
        x = float(v)
        return x if x == x else float("nan")
    except (TypeError, ValueError):
        return float("nan")


# ------------------------------------------------------------------ loaders

def metadata():
    g = json.load(open(os.path.join(CAL, "metadata-latest.json"), encoding="utf-8"))["groups"]
    w = defaultdict(dict)
    for i in g["woba_weights"]:
        w[i["section"]][i["label"]] = float(i["value"])
    ls = {(i.get("section"), i["label"]): float(i["value"]) for i in g["league_stats"]}
    return w, ls


def lab_hitters():
    out = {}
    with open(os.path.join(CAL, "Hitters.csv"), newline="", encoding="utf-8", errors="replace") as fh:
        for r in csv.DictReader(fh):
            pid = num(r.get("ID"))
            if pid != pid:
                continue
            rat = {}
            for s in SK_H:
                rat[s + "_vR"] = num(r.get(f"{s} vR")); rat[s + "_vL"] = num(r.get(f"{s} vL"))
            for k in RUN + ["TDP"]:
                rat[k] = num(r.get(k))
            for k in ("IF_RNG", "IF_ERR", "IF_ARM", "OF_RNG", "OF_ERR", "OF_ARM", "C_ABI", "C_FRM", "C_ARM"):
                rat[k] = num(r.get(k.replace("_", " ")))
            out[int(pid)] = dict(id=int(pid), pos=r["POS"].strip(), ovr=num(r.get("OVR")), age=27.0, r=rat)
    return out


def lab_pitchers():
    out = {}
    with open(os.path.join(CAL, "Pitchers.csv"), newline="", encoding="utf-8", errors="replace") as fh:
        for r in csv.DictReader(fh):
            pid = num(r.get("ID"))
            if pid != pid:
                continue
            rat = {}
            for s in SK_P:
                rat[s + "_vR"] = num(r.get(f"{s} vR")); rat[s + "_vL"] = num(r.get(f"{s} vL"))
            rat["STM"] = num(r.get("STM")); rat["HLD"] = num(r.get("HLD"))
            for p in PITCHES:
                v = num(r.get(p)); rat["p_" + p] = 0.0 if v != v else v
            out[int(pid)] = dict(id=int(pid), pos=r["POS"].strip(), ovr=num(r.get("OVR")), age=27.0, r=rat)
    return out


def vintage(year):
    """The saved ratings pull whose game date is nearest July 1 of `year`."""
    best = None
    with open(os.path.join(VINT, "_pulls.csv"), newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            gd = r.get("game_date") or ""
            if len(gd) < 10 or int(num(r.get("n_players")) or 0) < 10000:
                continue
            y, m, d = int(gd[:4]), int(gd[5:7]), int(gd[8:10])
            dist = abs((y - year) * 365 + (m - 7) * 30.4 + (d - 1))
            if best is None or dist < best[0]:
                best = (dist, r["pull_id"], r["real_date"], gd)
    _, pull, real, gd = best
    path = os.path.join(VINT, f"{real}_p{pull}.csv.gz")
    hit, pit = {}, {}
    with gzip.open(path, "rt", encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            pid = num(r.get("player_id")); ovr = num(r.get("c_Ovr"))
            if pid != pid or ovr != ovr:
                continue
            pos = (r.get("pos") or "").strip()
            base = dict(id=int(pid), pos=pos, ovr=ovr, age=num(r.get("age")))
            if pos in ("SP", "RP", "CL"):
                rat = {}
                for s in SK_P:
                    rat[s + "_vR"] = num(r.get(f"c_{s}_vR")); rat[s + "_vL"] = num(r.get(f"c_{s}_vL"))
                rat["STM"] = num(r.get("c_STM")); rat["HLD"] = num(r.get("c_HLD"))
                for p in PITCHES:
                    v = num(r.get("c_" + p)); rat["p_" + p] = 0.0 if v != v else v
                pit[int(pid)] = dict(base, r=rat)
            elif pos in POS_H:
                rat = {}
                for s in SK_H:
                    rat[s + "_vR"] = num(r.get(f"c_{s}_vR")); rat[s + "_vL"] = num(r.get(f"c_{s}_vL"))
                for k in RUN + ["TDP", "IF_RNG", "IF_ERR", "IF_ARM", "OF_RNG", "OF_ERR", "OF_ARM", "C_ABI", "C_FRM", "C_ARM"]:
                    rat[k] = num(r.get("c_" + k))
                hit[int(pid)] = dict(base, r=rat)
    return dict(pull=pull, game_date=gd, hit=hit, pit=pit)


def archive_sums(fname, fields, keep):
    """Sum `fields` per player over the archive rows that pass keep(get)."""
    agg = defaultdict(lambda: np.zeros(len(fields)))
    blocks, prev, years = 1, -1, set()
    with open(os.path.join(CAL, fname), newline="") as fh:
        rd = csv.reader(fh); hdr = next(rd); ix = {h: i for i, h in enumerate(hdr)}
        fi = [ix[f] for f in fields]
        for row in rd:
            try:
                pid = int(float(row[ix["player_id"]]))
            except ValueError:
                continue
            if pid < prev:
                blocks += 1          # a new clone block starts where the id drops back
            prev = pid
            get = lambda k: float(row[ix[k]] or 0)
            if not keep(get):
                continue
            years.add(get("year"))
            a = agg[pid]
            for j, c in enumerate(fi):
                v = row[c]
                if v:
                    a[j] += float(v)
    return {p: dict(zip(fields, a)) for p, a in agg.items()}, blocks, len(years)


def season_rows(year, kind):
    """Rows of a full real season (batting or pitching), MLB level, overall split."""
    p = os.path.join(ACTUALS, str(year), f"{kind}.csv")
    if os.path.exists(p):
        with open(p, newline="", encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        src = os.path.relpath(p, ROOT)
    else:
        p = os.path.join(CACHE, f"metadata_{LEAGUE.lower()}_{year}", ("bat1" if kind == "batting" else "pit1") + ".json")
        rows = json.load(open(p, encoding="utf-8"))
        src = os.path.relpath(p, ROOT)
    out = [r for r in rows if int(num(r.get("league_id"))) == MLB_LEAGUE_ID and int(num(r.get("level_id"))) == 1
           and int(num(r.get("split_id"))) == 1]
    return out, src


def season_sums(rows, fields):
    agg = defaultdict(lambda: np.zeros(len(fields)))
    for r in rows:
        a = agg[int(num(r["player_id"]))]
        for j, f in enumerate(fields):
            v = num(r.get(f))
            if v == v:
                a[j] += v
    return {p: dict(zip(fields, a)) for p, a in agg.items()}


# ------------------------------------------------------------------ outcomes

def div(n, d):
    return n / d if d else float("nan")


def hit_outcomes(a, W):
    s = a["h"] - a["d"] - a["t"] - a["hr"]
    den = a["ab"] + a["bb"] - a["ibb"] + a["sf"] + a["hp"]
    woba = div(W["HBP"] * a["hp"] + W["BB"] * (a["bb"] - a["ibb"]) + W["1B"] * s + W["2B"] * a["d"]
               + W["3B"] * a["t"] + W["HR"] * a["hr"], den)
    return dict(runs=woba / W["Scale"] * 650,                      # offence, runs per 650 PA
                ubb=div(a["bb"] - a["ibb"], a["pa"] - a["ibb"] - a["hp"]),
                hr=div(a["hr"], a["pa"] - a["ibb"] - a["bb"] - a["hp"]),
                k=div(a["k"], a["pa"] - a["ibb"] - a["bb"] - a["hp"]),
                babip=div(a["h"] - a["hr"], a["ab"] - a["hr"] - a["k"] + a["sf"]),
                xbh=div(a["d"] + a["t"], a["h"] - a["hr"]))


def pit_outcomes(a, W, bf_role):
    den = a["ab"] + a["bb"] - a["iw"] + a["sf"] + a["hp"]
    woba = div(W["HBP"] * a["hp"] + W["BB"] * (a["bb"] - a["iw"]) + W["1B"] * a["sa"] + W["2B"] * a["da"]
               + W["3B"] * a["ta"] + W["HR"] * a["hra"], den)
    return dict(runs=-woba / W["Scale"] * bf_role,                  # runs SAVED per role season, rate based
                ra_runs=-div(a["r"], a["bf"]) * bf_role,            # runs saved per role season, runs allowed
                k=div(a["k"], a["bf"] - a["hp"] - a["bb"]),
                ubb=div(a["bb"] - a["iw"], a["bf"] - a["iw"] - a["hp"]),
                hr=div(a["hra"], a["bf"] - a["bb"] - a["hp"]),
                babip=div(a["ha"] - a["hra"], a["ab"] - a["hra"] - a["k"] + a["sf"]))


# ------------------------------------------------------------------ design

def hit_design(players, spec="nl", live=False):
    n = len(players); names, cols = [], []
    arr = lambda k: np.array([p["r"][k] for p in players], float)
    pos = np.array([p["pos"] for p in players])

    def add(name, v):
        names.append(name); cols.append(np.asarray(v, float))
    add("const", np.ones(n))
    for s in SK_H:
        vr, vl = arr(s + "_vR"), arr(s + "_vL"); b = VS_R_SHARE * vr + (1 - VS_R_SHARE) * vl
        if spec == "bucket":
            lv = np.round(b / 5) * 5
            base = Counter(lv.tolist()).most_common(1)[0][0]
            for L in sorted(set(lv.tolist())):
                if L != base:
                    add(f"{s}_at{int(L)}", lv == L)
            add(s + "_lean", (vr - vl) / 10); add(s + "_in_step", (b - lv) / 10)
        else:
            add(s + "_vR", (vr - 50) / 10); add(s + "_vL", (vl - 50) / 10)
            if spec == "nl":
                add(s + "_sq", ((b - 50) / 10) ** 2); add(s + "_bend50", np.maximum(b - 50, 0) / 10)
    for k in RUN:
        add(k, (arr(k) - 50) / 10)
    for p in POS_H[1:]:
        add("pos_" + p, pos == p)
    for p, tools in GROUP_TOOLS.items():
        for t in tools:
            add(f"{p}:{t}", (pos == p) * (arr(t) - 50) / 10)
    if live:
        age = np.array([p["age"] for p in players], float)
        add("age", age - 27); add("age_sq", (age - 27) ** 2 / 10)
        for y in sorted({p.get("season") for p in players})[1:]:
            add(f"season_{y}", np.array([p.get("season") == y for p in players]))
    return np.column_stack(cols), names


def pit_design(players, spec="nl", live=False):
    n = len(players); names, cols = [], []
    arr = lambda k: np.array([p["r"][k] for p in players], float)
    pos = np.array([p["pos"] for p in players])

    def add(name, v):
        names.append(name); cols.append(np.asarray(v, float))
    add("const", np.ones(n))
    for s in SK_P:
        vr, vl = arr(s + "_vR"), arr(s + "_vL"); b = (vr + vl) / 2
        add(s + "_vR", (vr - 50) / 10); add(s + "_vL", (vl - 50) / 10)
        if spec == "nl":
            add(s + "_sq", ((b - 50) / 10) ** 2); add(s + "_bend50", np.maximum(b - 50, 0) / 10)
    add("STM", (arr("STM") - 50) / 10); add("HLD", (arr("HLD") - 50) / 10)
    pm = np.sort(np.column_stack([arr("p_" + p) for p in PITCHES]), axis=1)[:, ::-1]
    add("n_pitches", (pm >= 25).sum(axis=1) - 3)
    add("best_pitch", (pm[:, 0] - 50) / 10); add("pitch_2", (pm[:, 1] - 50) / 10); add("pitch_3", (np.maximum(pm[:, 2], 20) - 50) / 10)
    add("closer", pos == "CL")
    if live:
        age = np.array([p["age"] for p in players], float)
        add("age", age - 27); add("age_sq", (age - 27) ** 2 / 10)
        for y in sorted({p.get("season") for p in players})[1:]:
            add(f"season_{y}", np.array([p.get("season") == y for p in players]))
    return np.column_stack(cols), names


def in_range(p, skills, floor=40.0):
    """Shown ratings in the range of the players the engine is fitted on (a rule on the
    ratings, never on OVR, so it cannot bias the OVR fit)."""
    return float(np.mean([(p["r"][s + "_vR"] + p["r"][s + "_vL"]) / 2 for s in skills])) >= floor


def complete(p):
    return p["ovr"] == p["ovr"] and all(v == v for v in p["r"].values()) and p["age"] == p["age"]


# ------------------------------------------------------------------ fitting

def wls(X, y, w, cluster=None):
    """Weighted least squares. Robust covariance: HC1, or by cluster when given."""
    Xw = X * w[:, None]
    bread = np.linalg.pinv(X.T @ Xw)
    b = bread @ (Xw.T @ y)
    e = y - X @ b
    n, k = X.shape[0], int(np.linalg.matrix_rank(X))
    if cluster is None:
        meat = (Xw * e[:, None]).T @ (Xw * e[:, None])
        adj = n / max(n - k, 1)
    else:
        sc = defaultdict(lambda: np.zeros(X.shape[1]))
        for i, c in enumerate(cluster):
            sc[c] += Xw[i] * e[i]
        S = np.array(list(sc.values())); meat = S.T @ S
        g = len(sc); adj = g / max(g - 1, 1) * (n - 1) / max(n - k, 1)
    return b, adj * bread @ meat @ bread, e


def wsd(v, w):
    m = np.average(v, weights=w)
    return math.sqrt(np.average((v - m) ** 2, weights=w))


def partial(C, ovr, y, w, cluster=None):
    """Value of one OVR point at equal shown ratings, and without the ratings (raw)."""
    ok = np.isfinite(y) & np.isfinite(ovr) & (w > 0)
    C, ovr, y, w = C[ok], ovr[ok], y[ok], w[ok]
    cl = None if cluster is None else [c for c, o in zip(cluster, ok) if o]
    b, cov, _ = wls(np.column_stack([C, ovr]), y, w, cl)
    one = np.column_stack([np.ones(len(y)), ovr])
    br, covr, _ = wls(one, y, w, cl)
    bo, _, ro = wls(C, ovr, w)
    return dict(n=int(ok.sum()), slope=float(b[-1]), se=float(math.sqrt(cov[-1, -1])),
                raw=float(br[1]), raw_se=float(math.sqrt(covr[1, 1])),
                ovr_r2=float(1 - wsd(ro, w) ** 2 / wsd(ovr, w) ** 2), ovr_resid_sd=float(wsd(ro, w)))


def by_group(C, ovr, y, w, groups, order, min_n=20):
    """One OVR slope per group (shared controls), then shrunk toward the pooled slope."""
    ok = np.isfinite(y) & np.isfinite(ovr) & (w > 0)
    C, ovr, y, w, groups = C[ok], ovr[ok], y[ok], w[ok], np.asarray(groups)[ok]
    use = [g for g in order if (groups == g).sum() >= min_n]
    inter = np.column_stack([(groups == g) * ovr for g in use])
    rest = ~np.isin(groups, use)
    X = np.column_stack([C, inter] + ([rest * ovr] if rest.any() else []))
    b, cov, _ = wls(X, y, w)
    k0 = C.shape[1]
    est = np.array([b[k0 + j] for j in range(len(use))]); var = np.array([cov[k0 + j, k0 + j] for j in range(len(use))])
    wi = 1 / var; mu = (wi * est).sum() / wi.sum()
    q = (wi * (est - mu) ** 2).sum()
    tau2 = max(0.0, (q - (len(use) - 1)) / (wi.sum() - (wi ** 2).sum() / wi.sum()))
    if tau2 > 0:
        wr = 1 / (var + tau2); mu_r = (wr * est).sum() / wr.sum()
        shr = (est / var + mu_r / tau2) / (1 / var + 1 / tau2)
    else:
        shr = np.full(len(use), mu)
    return {g: dict(n=int((groups == g).sum()), slope=float(est[j]), se=float(math.sqrt(var[j])), shrunk=float(shr[j]))
            for j, g in enumerate(use)}, float(math.sqrt(tau2))


def ovr_scale(design, skills, lab_players, live_players):
    """OVR points bought by +10 on every rating in `skills`, lab against live."""
    tot = {}
    for tag, pl in (("lab", lab_players), ("live", live_players)):
        C, names = design(pl, "linear")
        b, _, _ = wls(C, np.array([p["ovr"] for p in pl]), np.ones(len(pl)))
        tot[tag] = float(sum(b[names.index(s + x)] for s in skills for x in ("_vR", "_vL")))
    tot["live_points_per_lab_point"] = tot["lab"] / tot["live"]
    return tot


def r3(d):
    if isinstance(d, dict):
        return {k: r3(v) for k, v in d.items()}
    if isinstance(d, float):
        return round(d, 5)
    return d


def line(tag, f, unit=""):
    z = f["slope"] / f["se"] if f["se"] else float("nan")
    print(f"  {tag:34} n {f['n']:4d}   per OVR point {f['slope']:+8.4f} +- {f['se']:.4f} (z {z:+5.1f})   "
          f"raw {f['raw']:+8.4f}   ratings explain {f['ovr_r2'] * 100:4.1f}% of OVR, rest SD {f['ovr_resid_sd']:.2f} {unit}")


# ------------------------------------------------------------------ hitters

def hitters(W, out):
    lab = lab_hitters()
    agg, blocks, years = archive_sums("Batting.csv", HIT_F, lambda g: g("level_id") == 1 and g("split_id") == 1)
    fld, _, _ = archive_sums("Fielding.csv", ["zr", "ip"], lambda g: g("level_id") == 1 and g("split_id") == 0 and g("position") >= 2)
    fpos = defaultdict(lambda: defaultdict(lambda: [0.0, 0.0]))
    with open(os.path.join(CAL, "Fielding.csv"), newline="") as fh:
        rd = csv.reader(fh); hdr = next(rd); ix = {h: i for i, h in enumerate(hdr)}
        for row in rd:
            try:
                if float(row[ix["level_id"]]) != 1 or float(row[ix["split_id"]]) != 0:
                    continue
                a = fpos[int(float(row[ix["player_id"]]))][int(float(row[ix["position"]]))]
                a[0] += float(row[ix["zr"]] or 0); a[1] += float(row[ix["ip"]] or 0)
            except ValueError:
                continue
    seasons = blocks * years
    P = [dict(lab[i], st=agg[i]) for i in sorted(lab) if i in agg and agg[i]["pa"] >= 3000 and complete(lab[i])]
    w = np.array([p["st"]["pa"] for p in P]); ovr = np.array([p["ovr"] for p in P])
    oc = [hit_outcomes(p["st"], W) for p in P]
    Y = {k: np.array([o[k] for o in oc]) for k in oc[0]}
    zr = np.array([div(fpos[p["id"]][POS_CODE[p["pos"]]][0], fpos[p["id"]][POS_CODE[p["pos"]]][1]) * 1200 for p in P])
    zw = np.array([fpos[p["id"]][POS_CODE[p["pos"]]][1] for p in P])
    pos = [p["pos"] for p in P]
    print(f"\nHITTERS, lab: {len(P)} players, {int(w.sum()):,} PA, {blocks} clone blocks x {years} seasons = {seasons} seasons")
    res = dict(n=len(P), pa=int(w.sum()), clone_blocks=blocks, seasons=seasons, specs={}, channels={})
    for spec, label in (("linear", "ratings, straight lines"), ("nl", "ratings + curves (main)"), ("bucket", "one level per 5-point step")):
        C, _ = hit_design(P, spec)
        f = partial(C, ovr, Y["runs"], w); res["specs"][spec] = f
        line(f"runs/650 PA, {label}", f)
    C, names = hit_design(P, "nl")
    main = res["specs"]["nl"]
    for k in ("ubb", "hr", "k", "babip", "xbh"):
        f = partial(C, ovr, Y[k], w); res["channels"][k] = f
        line(f"  {k} rate", f)
    f = partial(C, ovr, zr, zw); res["defense_zr_per_1200"] = f
    line("zone rating / 1200 inn, own spot", f)
    gp, tau = by_group(C, ovr, Y["runs"], w, pos, POS_H[:8])
    res["by_position"] = gp; res["by_position_tau"] = tau
    print("  by position (runs/650 per OVR point; shrunk toward the pooled slope, tau %.2f):" % tau)
    print("   " + "  ".join(f"{g} {v['slope']:+.2f}+-{v['se']:.2f}>{v['shrunk']:+.2f}" for g, v in gp.items()))
    # split halves of the OVR range: is the slope the same for weak and strong players?
    med = float(np.median(ovr))
    for tag, m in (("OVR below median", ovr < med), ("OVR median and up", ovr >= med)):
        Cm, _ = hit_design([p for p, q in zip(P, m) if q], "nl")
        f = partial(Cm, ovr[m], Y["runs"][m], w[m]); res.setdefault("by_ovr_half", {})[tag] = f
        line(f"  runs/650, {tag}", f)
    out["hitters_lab"] = res

    # ---- live seasons
    live = dict(seasons={}, )
    stack = []; pop_resid = {}
    for yr in LIVE_YEARS:
        V = vintage(yr); rows, src = season_rows(yr, "batting"); st = season_sums(rows, HIT_F)
        S = [dict(V["hit"][i], st=st[i], season=yr) for i in sorted(st) if i in V["hit"] and st[i]["pa"] >= 250 and complete(V["hit"][i])]
        # the residual as the app would compute it: OVR minus the fit over EVERY hitter in the pull
        allp = [p for p in V["hit"].values() if complete(p) and in_range(p, SK_H)]
        Ca, _ = hit_design(allp, "nl"); oa = np.array([p["ovr"] for p in allp])
        ba, _, ra = wls(Ca, oa, np.ones(len(allp)))
        Cs, _ = hit_design(S, "nl")
        for p, v in zip(S, np.array([p["ovr"] for p in S]) - Cs @ ba):
            p["pop_resid"] = float(v)
        C, _ = hit_design(S, "nl", live=True); o = np.array([p["ovr"] for p in S]); ws = np.array([p["st"]["pa"] for p in S])
        y = np.array([hit_outcomes(p["st"], W)["runs"] for p in S])
        f = partial(C, o, y, ws); f.update(pull=V["pull"], ratings_game_date=V["game_date"], stats=src,
                                           pull_hitters=len(allp), pull_ovr_r2=float(1 - ra.var() / oa.var()), pull_resid_sd=float(ra.std()))
        live["seasons"][str(yr)] = f
        line(f"live {yr} runs/650 (ratings {V['game_date']})", f)
        stack += S
    C, _ = hit_design(stack, "nl", live=True); o = np.array([p["ovr"] for p in stack]); ws = np.array([p["st"]["pa"] for p in stack])
    y = np.array([hit_outcomes(p["st"], W)["runs"] for p in stack]); ids = [p["id"] for p in stack]
    f = partial(C, o, y, ws, cluster=ids); live["pooled"] = f
    line("live 2044+2045 pooled (by player)", f)
    for tag, keep in (("ages 27 and up", lambda p: p["age"] >= 27), ("ages under 27", lambda p: p["age"] < 27)):
        sub = [p for p in stack if keep(p)]
        Cb, _ = hit_design(sub, "nl", live=True)
        fb = partial(Cb, np.array([p["ovr"] for p in sub]), np.array([hit_outcomes(p["st"], W)["runs"] for p in sub]),
                     np.array([p["st"]["pa"] for p in sub]), cluster=[p["id"] for p in sub])
        live.setdefault("by_age", {})[tag] = fb
        line(f"  live pooled, {tag}", fb)
    Cb, _ = hit_design(stack, "bucket", live=True)
    fb = partial(Cb, o, y, ws, cluster=ids); live["pooled_bucket_spec"] = fb
    line("  live pooled, one level per step", fb)
    # as applied: results left over after the ratings, against the pull-wide OVR residual
    _, _, ey = wls(C, y, ws)
    pr = np.array([p["pop_resid"] for p in stack])
    b, cov, _ = wls(np.column_stack([np.ones(len(pr)), pr]), ey, ws, ids)
    live["pull_wide_gap"] = dict(note="OVR gap from one fit over every hitter in the pull with ratings in range; lopsided for regulars, so weaker than the fit among regulars", slope=float(b[1]), se=float(math.sqrt(cov[1, 1])), resid_sd_regulars=float(wsd(pr, ws)),
                              resid_p05_p95=[float(np.percentile(pr, 5)), float(np.percentile(pr, 95))],
                              resid_min_max=[float(pr.min()), float(pr.max())])
    print(f"  live, gap from a pull-wide OVR fit   n {len(pr):4d}   per OVR point {b[1]:+8.4f} +- {math.sqrt(cov[1, 1]):.4f}   "
          f"regulars sit {wsd(pr, ws):.2f} OVR points (1 SD) off their ratings; 5%..95% {np.percentile(pr, 5):+.1f}..{np.percentile(pr, 95):+.1f}, extremes {pr.min():+.1f}..{pr.max():+.1f}")
    gp, tau = by_group(C, o, y, ws, [p["pos"] for p in stack], POS_H[:8])
    live["by_position"] = gp
    print("  live by position: " + "  ".join(f"{g} {v['slope']:+.2f}+-{v['se']:.2f}" for g, v in gp.items()))
    live["ratio_to_lab"] = live["pooled"]["slope"] / main["slope"]
    # Is an OVR point the same size in the lab and in the live league? Count the OVR
    # points that +10 on every batting rating buys in each (straight-line model).
    sc = ovr_scale(hit_design, SK_H, P, stack)
    live["ovr_scale"] = sc
    live["lab_slope_in_live_points"] = dict(main=main["slope"] * sc["live_points_per_lab_point"],
                                            strict=res["specs"]["bucket"]["slope"] * sc["live_points_per_lab_point"])
    print(f"  OVR scale: +10 on all five ratings = {sc['lab']:.1f} OVR points in the lab, {sc['live']:.1f} live. "
          f"Lab slope per LIVE point: {live['lab_slope_in_live_points']['strict']:+.2f} to {live['lab_slope_in_live_points']['main']:+.2f}")
    out["hitters_live"] = live


# ------------------------------------------------------------------ pitchers

def pitchers(Wm, LS, out):
    lab = lab_pitchers()
    bf_role = {"SP": LS[("pitching", "BF")], "RP": LS[("pitching", "BF RP")]}
    all1, blocks, years = archive_sums("Pitching.csv", PIT_F, lambda g: g("level_id") == 1 and g("split_id") == 1)
    rel1, _, _ = archive_sums("Pitching.csv", PIT_F, lambda g: g("level_id") == 1 and g("split_id") == 1 and g("gs") == 0)
    res = {}; lab_role_players = {}
    print(f"\nPITCHERS, lab ({blocks} clone blocks x {years} seasons)")
    for role in ("SP", "RP"):
        W = Wm["sp" if role == "SP" else "rp"]
        if role == "SP":
            P = [dict(lab[i], st=all1[i]) for i in sorted(lab) if lab[i]["pos"] == "SP" and i in all1
                 and all1[i]["bf"] >= 5000 and all1[i]["gs"] >= 0.5 * all1[i]["g"] and complete(lab[i])]
        else:
            P = [dict(lab[i], st=rel1[i]) for i in sorted(lab) if lab[i]["pos"] in ("RP", "CL") and i in rel1
                 and rel1[i]["bf"] >= 2000 and complete(lab[i])]
        w = np.array([p["st"]["bf"] for p in P]); ovr = np.array([p["ovr"] for p in P])
        oc = [pit_outcomes(p["st"], W, bf_role[role]) for p in P]
        Y = {k: np.array([o[k] for o in oc]) for k in oc[0]}
        r = dict(n=len(P), bf=int(w.sum()), bf_role=bf_role[role], specs={}, channels={})
        for spec, label in (("linear", "straight lines"), ("nl", "curves (main)")):
            C, _ = pit_design(P, spec)
            f = partial(C, ovr, Y["runs"], w); r["specs"][spec] = f
            line(f"{role} runs saved/{int(bf_role[role])} BF, {label}", f)
        C, _ = pit_design(P, "nl")
        f = partial(C, ovr, Y["ra_runs"], w); r["runs_allowed"] = f
        line(f"{role} same, from runs allowed", f)
        for k in ("k", "ubb", "hr", "babip"):
            f = partial(C, ovr, Y[k], w); r["channels"][k] = f
            line(f"  {role} {k} rate", f)
        res[role] = r; lab_role_players[role] = P
    out["pitchers_lab"] = res

    live = {}
    for role in ("SP", "RP"):
        W = Wm["sp" if role == "SP" else "rp"]; stack = []; lr = dict(seasons={})
        for yr in LIVE_YEARS:
            V = vintage(yr); rows, src = season_rows(yr, "pitching"); st = season_sums(rows, PIT_F)
            S = []
            for i in sorted(st):
                p = V["pit"].get(i)
                if not p or not complete(p):
                    continue
                a = st[i]
                if role == "SP" and p["pos"] == "SP" and a["bf"] >= 300 and a["gs"] >= 0.6 * a["g"]:
                    S.append(dict(p, st=a, season=yr))
                if role == "RP" and p["pos"] in ("RP", "CL") and a["bf"] >= 120 and a["gs"] <= 0.1 * a["g"]:
                    S.append(dict(p, st=a, season=yr))
            allp = [p for p in V["pit"].values() if complete(p) and (p["pos"] == "SP") == (role == "SP") and in_range(p, SK_P)]
            Ca, _ = pit_design(allp, "nl"); ba, _, _ = wls(Ca, np.array([p["ovr"] for p in allp]), np.ones(len(allp)))
            Cs, _ = pit_design(S, "nl")
            for p, v in zip(S, np.array([p["ovr"] for p in S]) - Cs @ ba):
                p["pop_resid"] = float(v)
            C, _ = pit_design(S, "nl", live=True); o = np.array([p["ovr"] for p in S]); ws = np.array([p["st"]["bf"] for p in S])
            y = np.array([pit_outcomes(p["st"], W, bf_role[role])["runs"] for p in S])
            f = partial(C, o, y, ws); f.update(pull=V["pull"], ratings_game_date=V["game_date"], stats=src)
            lr["seasons"][str(yr)] = f
            line(f"live {yr} {role} runs saved", f)
            stack += S
        C, _ = pit_design(stack, "nl", live=True); o = np.array([p["ovr"] for p in stack]); ws = np.array([p["st"]["bf"] for p in stack])
        ids = [p["id"] for p in stack]
        for key, label in (("runs", "pooled, rate based"), ("ra_runs", "pooled, runs allowed")):
            y = np.array([pit_outcomes(p["st"], W, bf_role[role])[key] for p in stack])
            f = partial(C, o, y, ws, cluster=ids); lr["pooled" if key == "runs" else "pooled_runs_allowed"] = f
            line(f"live 2044+2045 {role} {label}", f)
        y = np.array([pit_outcomes(p["st"], W, bf_role[role])["runs"] for p in stack])
        _, _, ey = wls(C, y, ws); pr = np.array([p["pop_resid"] for p in stack])
        b, cov, _ = wls(np.column_stack([np.ones(len(pr)), pr]), ey, ws, ids)
        lr["pull_wide_gap"] = dict(slope=float(b[1]), se=float(math.sqrt(cov[1, 1])), resid_sd_regulars=float(wsd(pr, ws)),
                                resid_p05_p95=[float(np.percentile(pr, 5)), float(np.percentile(pr, 95))])
        print(f"  live {role}, gap from a pull-wide fit   n {len(pr):4d}   per OVR point {b[1]:+8.4f} +- {math.sqrt(cov[1, 1]):.4f}   "
              f"regulars sit {wsd(pr, ws):.2f} OVR points (1 SD) off their ratings")
        sc = ovr_scale(pit_design, SK_P, lab_role_players[role], stack); lr["ovr_scale"] = sc
        lr["lab_slope_in_live_points"] = res[role]["specs"]["nl"]["slope"] * sc["live_points_per_lab_point"]
        print(f"  {role} OVR scale: +10 on all four ratings = {sc['lab']:.1f} OVR points in the lab, {sc['live']:.1f} live. "
              f"Lab slope per LIVE point: {lr['lab_slope_in_live_points']:+.2f}")
        lr["ratio_to_lab"] = lr["pooled"]["slope"] / res[role]["specs"]["nl"]["slope"]
        live[role] = lr
    out["pitchers_live"] = live


def main():
    t0 = time.time()
    W, LS = metadata()
    out = dict(league=LEAGUE, fitted_at=time.strftime("%Y-%m-%dT%H:%M:%S"), wired=False,
               purpose="What one OVR point is worth at equal shown ratings. NOT read by the engine or the app.",
               units=dict(hitters="offensive runs per 650 PA (the app's wOBA weights and scale)",
                          pitchers="runs saved per role season (BF from the metadata), from the wOBA allowed",
                          waa_per_run=1 / LS[("hitting", "WAA Constant")]),
               method=__doc__.strip().split("Output:")[0].strip())
    hitters(W["hitting"], out)
    pitchers(W, LS, out)
    path = os.path.join(CAL, "ovr_lean.json")
    if "--no-write" not in sys.argv:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(r3(out), fh, indent=1)
        print(f"\nwrote {os.path.relpath(path, ROOT)}  ({time.time() - t0:.0f} s)")


if __name__ == "__main__":
    main()
