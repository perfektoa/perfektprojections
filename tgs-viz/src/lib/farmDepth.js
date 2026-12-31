/**
 * farmDepth.js: one org's minor leaguers, grouped by the spot each would play
 * in the majors.
 *
 * User, 2026-12-08: "can we add something that shows our minors positional
 * depth based on like what they would play if they made the bigs trying to be
 * more balanced there".
 *
 * WHERE A PLAYER GOES. Each player appears once.
 *  - Bats: the eligible position with his highest WAA. A player who still
 *    develops (under 27) is judged at his potential ('SS WAA P' ...), a
 *    finished one (27+) on his current value ('SS WAA wtd' ...). DH wins only
 *    when it beats every glove spot. The listed OOTP position is not read: a
 *    listed CF whose range does not carry center lands in a corner.
 *  - Arms: SP when the engine's Starter rule passes AND his starter line is
 *    worth at least as much as his relief line, both restated as wins above
 *    replacement (WAA + leagueCalib.replacementOffset, the market offsets:
 *    a full season of starts is worth far more innings than a season of
 *    relief, so the raw WAA lines cannot be compared). Else RP. In practice
 *    nearly every starter-capable arm lands at SP, the same call the Org
 *    Builder makes for minor-league rotations (pitcherRole, developmental).
 *
 * WHO COUNTS. A young player counts unless orgBuilder.noChance says he has no
 * chance. A finished player (27+) counts when he is at MLB level now (current
 * -1 WAA or better at that spot). Everyone else is a filler: counted, not
 * listed.
 *
 * THE DEPTH NUMBER. Expected starters = the sum of Starter % (chance his peak
 * reaches 0 WAA, an average regular) over the players at the spot. A finished
 * player is 1 when he is at 0 WAA or better now, else 0. Expected MLB players
 * is the same sum on MLB % (the -1 WAA bar). Both come from the app's own
 * chance fields (orgBuilder.chanceOf), nothing new is estimated here. A
 * player with no DEV group has no Starter %; he adds 0 and is marked.
 *
 * ARMS: the app's chance fields price a pitcher on the BETTER of his SP and
 * RP lines (dev_signals.py), so an arm's Starter % is "average or better in
 * his better role", not "average starter". His MLB % clears an easy bar in
 * relief and runs high, so the card does not add it up for arms.
 *
 * "Per slot" divides by the bodies a big-league club fields there (1 per
 * lineup spot, 5 SP, 8 RP, the roster optimizer's shape), so SP and RP can be
 * read beside the bats. Thinnest / deepest are our own spots ranked against
 * each other (ties with the third thinnest are all named). DH is left out of
 * that ranking: any bat can DH. No other org and no league average enters.
 *
 * Pure module: a node check can import it.
 */
import { isAffiliate, chanceOf, potentialValue, noChance } from './orgBuilder.js';
import { replacementOffset } from './leagueCalib.js';

export const FARM_SPOTS = [
  { key: 'C', slots: 1 }, { key: '1B', slots: 1 }, { key: '2B', slots: 1 }, { key: '3B', slots: 1 },
  { key: 'SS', slots: 1 }, { key: 'LF', slots: 1 }, { key: 'CF', slots: 1 }, { key: 'RF', slots: 1 },
  { key: 'DH', slots: 1 }, { key: 'SP', slots: 5 }, { key: 'RP', slots: 8 },
];
const GLOVES = ['C', '1B', '2B', '3B', 'SS', 'LF', 'CF', 'RF'];
export const DONE_AGE = 27;        // development is done (the app's turn-27 line)
export const MLB_BAR = -1.0;       // an MLB-level player
export const STARTER_BAR = 0.0;    // an average regular
export const ALSO_GAP = 0.5;       // "also plays": within this many WAA of his best spot

const num = (v) => { const n = parseFloat(v); return Number.isFinite(n) ? n : null; };
const ageOf = (p) => num(p?.Age);
const isDone = (p) => { const a = ageOf(p); return a !== null && a >= DONE_AGE; };
const isMinors = (p) => { const l = p?.Lev || ''; return l !== 'MLB' && isAffiliate(l); };

/** A bat's big-league spot, his value at every eligible spot, and the others he covers. */
export function batSpot(p) {
  const split = isDone(p) ? 'wtd' : 'P';
  const at = (pos) => num(p[`${pos} WAA ${split}`]) ?? num(p[`${pos} WAA wtd`]);
  const vals = GLOVES.filter((pos) => p[`${pos} Eligible`] === true)
    .map((pos) => ({ pos, v: at(pos) })).filter((x) => x.v !== null);
  const dh = at('DH');
  if (dh !== null) vals.push({ pos: 'DH', v: dh });
  if (!vals.length) return null;
  vals.sort((a, b) => b.v - a.v);
  const best = vals[0];
  return {
    pos: best.pos, value: best.v, basis: split === 'P' ? 'potential' : 'current', all: vals,
    also: vals.filter((x) => x.pos !== best.pos && x.pos !== 'DH' && x.v >= best.v - ALSO_GAP).map((x) => x.pos),
  };
}

/** An arm's big-league role: SP only when the Starter rule passes and starting is worth more. */
export function armSpot(p, league) {
  const done = isDone(p);
  const sp = done ? num(p['WAA wtd']) : (num(p['WAP']) ?? num(p['WAA wtd']));
  const rp = done ? num(p['WAA wtd RP']) : (num(p['WAP RP']) ?? num(p['WAA wtd RP']));
  const starter = p['Starter'] === true || String(p['Starter']).toUpperCase() === 'TRUE';
  const spWar = sp === null ? null : sp + replacementOffset(league, 'sp');
  const rpWar = rp === null ? null : rp + replacementOffset(league, 'rp');
  const pos = starter && spWar !== null && (rpWar === null || spWar >= rpWar) ? 'SP' : 'RP';
  const value = pos === 'SP' ? sp : rp;
  if (value === null && sp === null && rp === null) return null;
  return { pos, value: value ?? sp ?? rp, basis: done ? 'current' : 'potential', all: [{ pos: 'SP', v: sp }, { pos: 'RP', v: rp }].filter((x) => x.v !== null), also: [] };
}

function record(p, isPitcher, league) {
  const spot = isPitcher ? armSpot(p, league) : batSpot(p);
  if (!spot) return null;
  const age = ageOf(p), done = isDone(p);
  const now = isPitcher ? num(p[spot.pos === 'SP' ? 'WAA wtd' : 'WAA wtd RP']) : num(p[`${spot.pos} WAA wtd`]);
  const peak = potentialValue(p, isPitcher);
  let mlb, starter, star, source;
  if (done) {
    mlb = now !== null && now >= MLB_BAR ? 1 : 0;
    starter = now !== null && now >= STARTER_BAR ? 1 : 0;
    star = null; source = 'now';
  } else {
    const c = chanceOf(p, isPitcher);
    mlb = c.mlb; starter = c.useful; star = c.good; source = c.source;
  }
  const counts = done ? mlb === 1 : !noChance(p, peak);
  return {
    p, id: p.ID ?? p.Name, name: p.Name, age, lev: p.Lev, listed: String(p.POS || ''), isPitcher,
    pos: spot.pos, also: spot.also, all: spot.all, basis: spot.basis,
    now, peak, mlb, starter, star, source, done, counts,
  };
}

const byChance = (a, b) => ((b.starter ?? -1) - (a.starter ?? -1)) || ((b.mlb ?? 0) - (a.mlb ?? 0))
  || ((b.peak ?? -99) - (a.peak ?? -99));

/**
 * @returns {{ org, spots: Array, thinnest: string[], deepest: string[], players: number, fillers: number }}
 *   spots[i] = { key, slots, players (counted, best chance first), cover (counted players
 *   placed elsewhere who also play here), fillers, expStarters, expMlb, perSlot }
 */
export function buildFarmDepth(org, hitters = [], pitchers = [], { league = null } = {}) {
  const recs = [];
  for (const h of hitters) if (h.ORG === org && isMinors(h)) { const r = record(h, false, league); if (r) recs.push(r); }
  for (const p of pitchers) if (p.ORG === org && isMinors(p)) { const r = record(p, true, league); if (r) recs.push(r); }
  const spots = FARM_SPOTS.map(({ key, slots }) => {
    const here = recs.filter((r) => r.pos === key);
    const players = here.filter((r) => r.counts).sort(byChance);
    const cover = recs.filter((r) => r.counts && r.pos !== key && r.also.includes(key)).sort(byChance);
    const expStarters = players.reduce((s, r) => s + (r.starter ?? 0), 0);
    const expMlb = players.reduce((s, r) => s + (r.mlb ?? 0), 0);
    const rest = here.filter((r) => !r.counts).sort((a, b) => (b.peak ?? -99) - (a.peak ?? -99));
    return {
      key, slots, players, cover, fillers: rest.length, bestFillers: rest.slice(0, 2),
      isArm: key === 'SP' || key === 'RP', expStarters, expMlb, perSlot: expStarters / slots,
    };
  });
  const cmp = (a, b) => (a.perSlot - b.perSlot) || (a.expMlb / a.slots - b.expMlb / b.slots);
  const ranked = spots.filter((s) => s.key !== 'DH').sort(cmp);
  const third = ranked[Math.min(2, ranked.length - 1)];
  const thin = ranked.filter((s) => cmp(s, third) <= 0);
  return {
    org, spots,
    thinnest: thin.map((s) => s.key),
    deepest: ranked.slice(-3).reverse().filter((s) => !thin.includes(s)).map((s) => s.key),
    players: spots.reduce((s, x) => s + x.players.length, 0),
    fillers: spots.reduce((s, x) => s + x.fillers, 0),
  };
}
