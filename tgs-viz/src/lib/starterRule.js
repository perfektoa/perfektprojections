/**
 * Can he start for a major-league club right now?
 *
 * The engine's Starter rule (engine/pitchers.py: repertoire by potential
 * grades + stamina) decides who gets a starter line at all. The minors also
 * use that line to place a developing starter, so it stays as it is.
 *
 * This is the extra check for MLB rotations (user, 2026-12-08): a pitcher with
 * fewer than two pitches at 40 or better NOW cannot start. OOTP lists such an
 * arm as "Bullpen/Emergency Starter" and penalizes him heavily in a rotation
 * (Cory Merrigan, TB/BLM: 75 cutter, then 35, 35, 25). The knuckleball counts
 * as two pitches, as in ingest/ratings.py.
 */
export const MLB_STARTER_PITCH_BAR = 40;
export const MLB_STARTER_GOOD_PITCHES = 2;

// Current pitch grade columns of a pitcher row, with the weight of each.
const PITCHES = [
  ['FB', 1], ['CH', 1], ['CB', 1], ['SL', 1], ['SI', 1], ['SP', 1],
  ['CT', 1], ['FO', 1], ['CC', 1], ['SC', 1], ['KC', 1], ['KN', 2],
];

/** Pitches he throws now at the bar or better. null when the row has no pitch grades. */
export function goodPitchesNow(p) {
  if (!p) return null;
  let seen = false;
  let n = 0;
  for (const [col, weight] of PITCHES) {
    const raw = p[col];
    if (raw === undefined || raw === null || raw === '') continue;
    seen = true;
    const v = parseFloat(raw);
    if (Number.isFinite(v) && v >= MLB_STARTER_PITCH_BAR) n += weight;
  }
  return seen ? n : null;
}

/** False only when his pitch grades are known and fewer than two reach the bar. */
export function canStartMLBNow(p) {
  const n = goodPitchesNow(p);
  return n === null || n >= MLB_STARTER_GOOD_PITCHES;
}

/**
 * Does his starter number count toward a current value or price?
 * A pitcher who cannot start in MLB now is valued on his reliever number
 * (user, 2026-12-08). When the row has no reliever number the starter one
 * stays, so he is never left without a value.
 */
export function starterValueCounts(p) {
  if (canStartMLBNow(p)) return true;
  return !Number.isFinite(parseFloat(p && p['WAA wtd RP']));
}
