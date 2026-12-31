"""
promote_scurves.py — zero-touch S-curve promotion (grind-loop step).

scurve_fit.py refits the preview every recalibrate; this writes the live
calib/<LG>/scurves.json from it and chooses the curve PER BLOCK
(role x SO/uBB/HR/HHR), for every league. A block always gets THIS
recalibrate's fit, as the S-curve or as the two-segment line. No curve from
an earlier recalibrate is kept. Always exits 0 so an automation loop never
dies here.

The judge is the REAL season (the preview's live_gate: every pitcher in the
role's Data tab, both curves level-matched, bucket RMSE vs his actual season
rate). A block that is not monotone takes the two-segment line.
  * BLM (user, 2026-10-01): the S-curve only when its live RMSE beats the
    two-line's by more than 5%.
  * Every other league (TGS; user, 2026-12-25: "we need to make it not
    reject the curve in situations like these"): the S-curve unless its live
    RMSE is more than 5% worse than the two-line's.
  * A block with no real-season points: BLM takes the two-line; the other
    leagues let the sim buckets decide by the same 5% rule.

Until 2026-12-25 TGS had an all-or-nothing rule on the sim buckets: one block
more than 5% worse than the two-line there kept ALL the earlier live curves.
On 2026-12-25 that kept curves fitted on the OOTP 26 ratings file after the
sims' ratings moved to OOTP 27 (sim_ratings.py). On the same pile it would
have failed the same 4 blocks on every later cycle, although the S-curve
beats the two-line on the real season in each of them by 21% to 67%.

scurves.json keeps both role keys. "blocks" holds only the S-curve blocks
(pitchers.compute runs the two-segment line for a block missing there),
"twoline_offsets" holds the level offset of every block, "curve" names the
choice. A preview made before the live gate existed (no live_gate key)
leaves the current scurves.json as it is.

    python tgs-viz/engine/promote_scurves.py --league TGS
    python tgs-viz/engine/promote_scurves.py --league BLM --calib-dir <copy of calib/BLM>
"""
import os
import sys
import copy
import json
import time
import shutil

HERE = os.path.dirname(os.path.abspath(__file__))
BLOCKS = ("SO", "uBB", "HR", "HHR")
MARGIN = 0.05
# Leagues where the S-curve must BEAT the two-line by more than MARGIN (user,
# 2026-10-01, for BLM). Every other league keeps the S-curve unless it is more
# than MARGIN WORSE (user, 2026-12-25, for TGS). TGS and BLM are separate
# leagues: a rule of one is never copied to the other without the user.
MUST_BEAT = {"BLM"}


def choose(b, league):
    """('S-curve' | 'two-line', reason) for one preview block."""
    if b.get("monotone_ok") is not True:
        return "two-line", "S-curve not monotone"
    g = b.get("live_gate")
    if g:
        s, t, what = g["rmse_sigmoid"], g["rmse_twoline"], "live RMSE"
    elif league in MUST_BEAT:
        return "two-line", "no live-season points"
    else:
        s, t, what = b.get("bucket_rmse_sigmoid"), b.get("bucket_rmse_twoline"), "sim RMSE (no live-season points)"
        if s is None or t is None:
            return "two-line", "no live-season points and no sim buckets"
    gain = 1.0 - s / t if t > 0 else 0.0
    txt = f"{what} {s:.5f} vs two-line {t:.5f} (S-curve {gain:+.1%}"
    if league in MUST_BEAT:
        if s < (1.0 - MARGIN) * t:
            return "S-curve", txt + ")"
        return "two-line", txt + f", needs more than {MARGIN:.0%})"
    if s <= (1.0 + MARGIN) * t:
        return "S-curve", txt + ")"
    return "two-line", txt + f", more than {MARGIN:.0%} worse)"


def gate_text(league):
    if league in MUST_BEAT:
        return (f"per block on the live season: level-matched bucket RMSE, "
                f"S-curve only when more than {MARGIN:.0%} better")
    return (f"per block on the live season: level-matched bucket RMSE, "
            f"S-curve unless more than {MARGIN:.0%} worse")


def main():
    league = sys.argv[sys.argv.index("--league") + 1] if "--league" in sys.argv else "TGS"
    cal = (sys.argv[sys.argv.index("--calib-dir") + 1] if "--calib-dir" in sys.argv
           else os.path.join(HERE, "calib", league))
    prev_p, live_p = os.path.join(cal, "scurves-preview.json"), os.path.join(cal, "scurves.json")
    if not os.path.exists(prev_p):
        print(f"[scurve-promote {league}] no preview - nothing to do")
        return 0
    prev = json.load(open(prev_p, encoding="utf-8"))
    roles = prev.get("roles") or {}
    old = [f"{role}/{blk}" for role in ("SP", "RP")
           for blk, b in ((roles.get(role) or {}).get("blocks") or {}).items()
           if "live_gate" not in b or "twoline_offset" not in b]
    if old or any(role not in roles for role in ("SP", "RP")):
        print(f"[scurve-promote {league}] KEPT the current live curves - the preview has no "
              f"live-season gate (an older scurve_fit.py made it). Rerun scurve_fit.py --league {league}.")
        return 0

    live = copy.deepcopy(prev)
    picked = []
    print(f"[scurve-promote {league}] per-block choice on the live season "
          f"({prev.get('live_source', 'source not recorded')}):")
    for role in ("SP", "RP"):
        rd = live["roles"][role]
        blocks = rd.get("blocks") or {}
        rd["twoline_offsets"] = {blk: b["twoline_offset"] for blk, b in blocks.items()}
        rd["curve"] = {}
        keep = {}
        for blk in BLOCKS:
            b = blocks.get(blk)
            if b is None:
                continue
            curve, why = choose(b, league)
            rd["curve"][blk] = curve
            if curve == "S-curve":
                keep[blk] = b
                picked.append(f"{role} {blk}")
            print(f"    {role} {blk:4} -> {curve:8}  {why}")
        rd["blocks"] = keep
        if "SO" not in keep:
            # the live K%-by-STU ladder plots the S-curve's SO block, which is not live here
            rd.pop("live_k_by_stu", None)
            rd.pop("k_gap_45_50", None)
    live["promoted_at"] = time.strftime("%Y-%m-%d %H:%M")
    live["gate"] = gate_text(league)

    if os.path.exists(live_p):
        shutil.copy2(live_p, live_p + ".bak-" + time.strftime("%Y%m%d-%H%M%S"))
    with open(live_p, "w", encoding="utf-8") as fh:
        json.dump(live, fh, indent=1)
    print(f"[scurve-promote {league}] wrote scurves.json: S-curve for "
          f"{', '.join(picked) or 'no block'}; two-line (level-matched) for the rest.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
