/**
 * waivers.js — waiver / DFA claim board.
 *
 * Every roster row already ships `OnWaivers` and `DFA`; nothing surfaced them,
 * so free talent passed by unnoticed. This module answers the only question a
 * claim actually poses: is this man worth a roster spot to US?
 *
 * VALUE BASIS — ORG replacement ("next man up"), leagueCalib.replacementOrg.
 * A claim is an INTERNAL cut/keep decision: the alternative to claiming him is
 * the body already holding the spot, not what the open market sells. That is
 * precisely the question replacementOrg was measured for (see leagueCalib.js
 * header), so `vor` = role WAA + the measured org offset for that role. The
 * market offsets (the $ currency) are deliberately NOT used here.
 *
 * DISPLAY stays WAA — `waa` is the raw value-vs-average the boards show; `vor`
 * is labelled as value above ORG replacement wherever it appears, never as WAA.
 *
 * ROSTER FIT is measured against the claiming org's OWN players: the weakest
 * MLB-level body in the same role bucket is the man he would push off. No
 * 40-man logic: the data carries no 40-man flag, so this module never counts
 * roster spots it cannot see.
 *
 * Everything numeric here comes from the league's own shipped rows or from the
 * measured per-league offsets — there are no constants in this file.
 */

import { replacementOrgOffset } from './leagueCalib.js';
import { starterValueCounts } from './starterRule.js';
import { getEligiblePositions } from './rosterOptimizer.js';
import { contractAAV } from './marketValue.js';

const num = (v) => { const n = parseFloat(v); return Number.isFinite(n) ? n : null; };

// StatsPlus writes these as real booleans, but the same fields arrive as 'Yes'
// strings from other exports — accept both, the way isInjured does.
function isFlag(v) {
  return v === true || v === 'true' || v === 'True' || v === 'TRUE' || v === 'Yes';
}

export function isOnWaivers(p) { return isFlag(p.OnWaivers); }
export function isDFA(p) { return isFlag(p.DFA); }

/** Every player the league has made available: on waivers, DFA'd, or both. */
export function isClaimable(p) { return isOnWaivers(p) || isDFA(p); }

export function claimStatus(p) {
  if (isOnWaivers(p) && isDFA(p)) return 'DFA + Waivers';
  if (isOnWaivers(p)) return 'Waivers';
  return 'DFA';
}

const isPitcherRow = (p) => p['WAA wtd'] !== undefined || p['WAA wtd RP'] !== undefined;

/**
 * Best position a hitter can actually be used at, and his WAA there. Uses the
 * optimizer's own eligibility rule (an explicit False means OOTP says he can't
 * field there), so a claim is never priced at a position he can't play — which
 * the shipped 'Max WAA wtd' would allow.
 */
function bestHitterSpot(p) {
  let pos = null, waa = null;
  for (const cand of getEligiblePositions(p)) {
    const v = num(p[`${cand} WAA wtd`]);
    if (v !== null && (waa === null || v > waa)) { waa = v; pos = cand; }
  }
  return { pos, waa };
}

/**
 * SP or RP, decided in the SAME currency the board ranks on: the role whose
 * WAA plus its measured org offset is larger. (A swingman's spot is worth what
 * his better role is worth.)
 */
function bestPitcherSpot(p, league) {
  // Cannot start in MLB now = scored on his reliever number (starterRule.js).
  const sp = starterValueCounts(p) ? num(p['WAA wtd']) : null;
  const rp = num(p['WAA wtd RP']);
  const spV = sp === null ? null : sp + replacementOrgOffset(league, 'sp');
  const rpV = rp === null ? null : rp + replacementOrgOffset(league, 'rp');
  if (spV === null && rpV === null) return { role: null, pos: p.POS || null, waa: null, vor: null };
  // `role` is the VALUE bucket we score him in, not a claim about where he plays:
  // 'WAA wtd' and 'WAA wtd RP' are quoted over different workloads, so the org
  // offsets are what make them comparable. `pos` stays whatever OOTP lists him as.
  const useRP = spV === null || (rpV !== null && rpV > spV);
  return useRP
    ? { role: 'rp', pos: p.POS || 'RP', waa: rp, vor: rpV }
    : { role: 'sp', pos: p.POS || 'SP', waa: sp, vor: spV };
}

/**
 * Score one player as a claim. `league` keys the measured org replacement
 * offsets — pass the app's league id (the same one the pages carry), never a
 * value derived from another league.
 */
export function evaluateClaim(p, league) {
  const pitcher = isPitcherRow(p);
  let role, pos, waa, vor;
  if (pitcher) {
    ({ role, pos, waa, vor } = bestPitcherSpot(p, league));
  } else {
    const spot = bestHitterSpot(p);
    role = 'hitter';
    pos = spot.pos;
    waa = spot.waa;
    vor = spot.waa === null ? null : spot.waa + replacementOrgOffset(league, 'hitter');
  }
  return {
    player: p,
    id: p.ID ?? p.Name,
    name: p.Name,
    org: p.ORG || null,
    level: p.Lev || null,
    age: num(p.Age),
    listedPos: p.POS || null,
    pos,
    role,
    isPitcher: pitcher,
    status: claimStatus(p),
    onWaivers: isOnWaivers(p),
    dfa: isDFA(p),
    onDL: isFlag(p.OnDL) || isFlag(p.OnDL60),
    waa,                                   // display currency (vs average)
    vor,                                   // value above ORG replacement
    // What `waa` is quoted for: a hitter's best eligible position, or the
    // pitcher role he is scored in (which can differ from his listed POS).
    valuedAs: pitcher ? (role ? role.toUpperCase() : null) : pos,
    spWaa: pitcher ? num(p['WAA wtd']) : null,       // both pitcher roles, as shipped
    rpWaa: pitcher ? num(p['WAA wtd RP']) : null,
    expPeak: num(p.Dev_PeakP50),           // dev signals, ages 16-26 only
    salary: contractAAV(p),                // null when the row carries no deal
    contractYr: num(p.ContractYr),
    contractYrs: num(p.ContractYrs),
    svcYears: num(p.MLBSvcYrs),
  };
}

/**
 * The man a claim would push off THIS org's active roster: the weakest
 * MLB-level player in the same role bucket. Players who are themselves on
 * waivers or DFA'd are excluded — they are already leaving, so they are not
 * the alternative to the claim.
 */
function weakestIncumbent(entries, role) {
  let worst = null;
  for (const e of entries) {
    if (e.role !== role || e.waa === null) continue;
    if (!worst || e.waa < worst.waa) worst = e;
  }
  return worst;
}

/**
 * Build the claim board for ONE league.
 *
 * @param {Array} hitters  that league's hitter rows
 * @param {Array} pitchers that league's pitcher rows
 * @param {{league: string, org?: string}} opts
 * @returns {{ entries, counts, offsets, incumbents }}
 *   entries    — claimable players, best first by value above org replacement,
 *                each carrying `fit` when an org was given
 *   counts     — how many are on waivers / DFA'd / both, and the role split
 *   offsets    — the measured org replacement offsets used, for labelling
 *   incumbents — the weakest MLB body per role in the selected org
 */
export function buildClaimBoard(hitters = [], pitchers = [], { league, org } = {}) {
  const rows = [...hitters, ...pitchers];
  const claimable = rows.filter(isClaimable);
  const entries = claimable
    .map(p => evaluateClaim(p, league))
    .sort((a, b) => (b.vor ?? -Infinity) - (a.vor ?? -Infinity));

  const counts = {
    total: entries.length,
    waivers: entries.filter(e => e.onWaivers).length,
    dfa: entries.filter(e => e.dfa).length,
    both: entries.filter(e => e.onWaivers && e.dfa).length,
    hitters: entries.filter(e => e.role === 'hitter').length,
    sp: entries.filter(e => e.role === 'sp').length,
    rp: entries.filter(e => e.role === 'rp').length,
  };

  const offsets = {
    hitter: replacementOrgOffset(league, 'hitter'),
    sp: replacementOrgOffset(league, 'sp'),
    rp: replacementOrgOffset(league, 'rp'),
  };

  let incumbents = null;
  if (org) {
    const roster = rows
      .filter(p => p.ORG === org && p.Lev === 'MLB' && !isClaimable(p))
      .map(p => evaluateClaim(p, league));
    incumbents = {
      hitter: weakestIncumbent(roster, 'hitter'),
      sp: weakestIncumbent(roster, 'sp'),
      rp: weakestIncumbent(roster, 'rp'),
    };
    for (const e of entries) {
      // Own DFA'd players are already ours — there is nothing to claim, and
      // pricing them against our own bench would be a made-up comparison.
      e.ownOrg = !!org && e.org === org;
      // A pitcher is tried in BOTH roles and keeps the better gain: a claim
      // helps when he beats our weakest starter OR our weakest reliever. Pricing
      // him only in his scored role hid Patrik Lichard (2026-11-11): scored as
      // SP he was -0.14 against the rotation, while as RP he was +0.25 on the pen.
      const tries = e.isPitcher
        ? [['sp', e.spWaa], ['rp', e.rpWaa]]
        : [[e.role, e.waa]];
      let best = null;
      for (const [role, waa] of tries) {
        const inc = role ? incumbents[role] : null;
        if (!inc || e.ownOrg || waa === null) continue;
        const gain = waa - inc.waa;
        if (!best || gain > best.gain) best = { incumbent: inc, gain, role };
      }
      e.fit = best || { incumbent: null, gain: null, role: null };
      e.fit.improves = e.fit.gain !== null && e.fit.gain > 0;
    }
  }

  return { entries, counts, offsets, incumbents };
}
