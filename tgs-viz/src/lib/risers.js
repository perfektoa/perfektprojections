/**
 * risers.js: loader and row builder for /data/<LG>/risers.json, the file
 * backtest/risers.py writes from the whole ratings archive. It lists the
 * players 26 and younger whose Pot went up, with their Pot and Ovr at every
 * pull on file and the dates of their rating jumps.
 *
 * Information only. Nothing here feeds a projection.
 */

const cache = {};

/** Forget the cached file of one league (live refresh). No league: forget all. */
export function invalidateRisers(league) {
  if (league === undefined || league === null) {
    for (const k of Object.keys(cache)) delete cache[k];
    return;
  }
  delete cache[league];
}

/** Fetch (once per league) the risers file. Resolves to null when missing. */
export function loadRisers(league) {
  if (!league) return Promise.resolve(null);
  if (!cache[league]) {
    cache[league] = fetch(`/data/${league}/risers.json`)
      .then(res => {
        const ctype = res.headers.get('content-type') || '';
        if (!res.ok || !ctype.includes('json')) throw new Error(`risers.json ${res.status}`);
        return res.json();
      })
      .then(json => (json && json.players && Array.isArray(json.pulls) ? json : null))
      .catch(() => null);
  }
  return cache[league];
}

/** Windows in the order the picker shows them. */
export const WINDOW_ORDER = ['d60', 'season', 'y1', 'career'];

/** Team picker value for "every team but mine". */
export const NOT_MINE = '!mine';

/** Org names of the file, A to Z, free agents left out. */
export function riserOrgs(file) {
  const set = new Set();
  for (const e of Object.values(file?.players || {})) {
    if (e.o && e.o !== 'FA') set.add(e.o);
  }
  return [...set].sort((a, b) => a.localeCompare(b));
}

/**
 * Table rows of one window with the filters applied, best Pot gain first.
 *
 * opts: team ('' = every team, NOT_MINE, 'FA' or an org name), myOrg,
 * type ('' | 'H' | 'P'), maxPot (number or null = any), minGain (Pot points),
 * hideMlb (leave out players on an MLB roster).
 *
 * Row: the player's file entry plus id, dPot / dOvr (gains over the window,
 * pulls with a position change left out), pot0 / ovr0 (values at the start),
 * from (index of the start pull), events (jumps inside the window, newest
 * first), moves (position changes inside the window), last (index of the
 * newest jump, or -1) and passed (his Ovr is now above his Pot at the start).
 */
export function riserRows(file, win, opts = {}) {
  const { team = '', myOrg = null, type = '', maxPot = null, minGain = 5, hideMlb = false } = opts;
  const out = [];
  for (const [id, e] of Object.entries(file?.players || {})) {
    const w = e.w?.[win];
    if (!w || w[0] < minGain) continue;
    if (type && e.r !== type) continue;
    if (maxPot != null && e.pot > maxPot) continue;
    if (hideMlb && e.l === 'MLB') continue;
    if (team === NOT_MINE) { if (myOrg && e.o === myOrg) continue; } else if (team && e.o !== team) continue;
    const from = w[4];
    const events = (e.ev || []).filter(x => x[0] > from).reverse();
    out.push({
      ...e, id,
      dPot: w[0], dOvr: w[1], pot0: w[2], ovr0: w[3], from,
      events,
      moves: (e.pc || []).filter(x => x[0] > from),
      last: events.length ? events[0][0] : -1,
      passed: w[2] != null && e.ovr != null && e.ovr > w[2],
    });
  }
  out.sort((a, b) => b.dPot - a.dPot || b.dOvr - a.dOvr || a.n.localeCompare(b.n));
  return out;
}

/** Points of one grade line: [{i, v}] for the pulls where the value is on file. */
export function gradeLine(entry, key) {
  const arr = entry?.[key] || [];
  const out = [];
  for (let k = 0; k < arr.length; k++) {
    if (arr[k] != null) out.push({ i: entry.f + k, v: arr[k] });
  }
  return out;
}

/** "2046-07-23" -> "Jul 23, 2046"; year left out when `year` is false. */
export function shortDate(iso, year = true) {
  if (!iso) return '';
  const [y, m, d] = String(iso).split('-').map(Number);
  const mon = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'][m - 1] || '';
  return year ? `${mon} ${d}, ${y}` : `${mon} ${d}`;
}
