/**
 * ratingTrends.js — loader/helpers for /data/<LG>/rating_trends.json, the
 * ratings-history export built by backtest/ratings_db.py --export.
 *
 * INFORMATIONAL ONLY: this data shows how scouting ratings moved across pulls.
 * Nothing here feeds any projection — projections are ratings-only from the
 * CURRENT pull, exactly as before.
 */

const cache = {};

/**
 * Rating display scales the export can stamp in age_curves.scale, and the
 * size of one display step on each: 1 point on 20-80, and 100/60 = 1.67
 * points on 1-100 (one 20-80 point spans that much of 1-100). An export
 * without a stamp is a 20-80 league (TGS, BLM).
 */
export const DISPLAY_UNIT = { '20-80': 1, '1-100': 100 / 60 };

/** The league's rating display scale: "20-80" (default) or "1-100". */
export function ratingScale(ageCurves) {
  const s = ageCurves?.scale;
  return DISPLAY_UNIT[s] ? s : '20-80';
}

/**
 * Forget the cached trends of one league, so the next load fetches the file
 * again (live refresh, lib/dataVersion.js). No league: forget every league.
 */
export function invalidateRatingTrends(league) {
  if (league === undefined || league === null) {
    for (const k of Object.keys(cache)) delete cache[k];
    return;
  }
  delete cache[league];
}

/** Fetch (once per league) the trends file. Resolves to null when missing. */
export function loadRatingTrends(league) {
  const lg = league || 'TGS';
  if (!cache[lg]) {
    cache[lg] = fetch(`/data/${lg}/rating_trends.json`)
      .then(res => {
        const ctype = res.headers.get('content-type') || '';
        if (!res.ok || !ctype.includes('json')) throw new Error(`rating_trends.json ${res.status}`);
        return res.json();
      })
      .catch(() => null);
  }
  return cache[lg];
}

// Columns the movers lists do not count. Mirrors ratings_db.py _TREND_DROP:
// the single pitch grades (a pitch that appears or goes is a repertoire
// change), the pitcher vR / vL splits (they repeat their core column), and
// OOTP's own Ovr / Pot grades. A file that carries trend_cols uses that list.
const PITCH_GRADES = ['FB', 'CH', 'CB', 'SL', 'SI', 'SP', 'CT', 'FO', 'CC', 'SC', 'KC', 'KN',
  'KNP', 'FBP', 'CHP', 'CBP', 'SLP', 'SIP', 'SPP', 'CTP', 'FOP', 'CCP', 'SCP', 'KCP'];
const PIT_CORE = ['STU', 'HRR', 'PBABIP', 'CON'];
const NOT_TREND = new Set([...PITCH_GRADES, ...PIT_CORE.flatMap(c => [`${c} vR`, `${c} vL`]), 'Ovr', 'Pot']);

/** Indexes into trends.cols of the columns the movers lists count. */
function trendColIndexes(trends) {
  const named = Array.isArray(trends.trend_cols) ? new Set(trends.trend_cols) : null;
  const out = [];
  (trends.cols || []).forEach((c, i) => {
    if (named ? named.has(c) : !NOT_TREND.has(c)) out.push(i);
  });
  return out;
}

const round1 = v => Math.round(v * 10) / 10;

// Short names shown in place of a column's stored name. 'HT P' is the sheet's
// name for the potential BABIP rating; the app shows it as 'BA P', in line
// with 'BA vR' / 'BA vL' (user, 2026-12-14).
const SHORT_LABEL = { 'HT P': 'BA P' };

/** The short name the app shows for a rating column of the trends file. */
export const shortRatingLabel = col => SHORT_LABEL[col] || col;

/**
 * Risers and fallers of one org over the last `w` pulls, from the per-player
 * series in the file. org = null scores the whole league.
 *
 * Same rules as ratings_db.py movers(): the change from the pull `w` pulls
 * back to the newest pull, summed over the trend columns. A rating that
 * crosses the rated floor (20, or 1 on a 1-100 league) is a skill that
 * appeared or went, and is not counted.
 *
 * Returns null when the file has no such window, else
 * { from, to, changed, risers, fallers }. Rows have the shape of the
 * trends.movers rows, plus l (level). Risers: biggest gain first. Fallers:
 * biggest loss first. Every mover is listed (no top-N cut).
 *
 * A player's org is the newest one on file in the window. A player who is on
 * no roster in the newest pull (a dump league's retired players) counts for
 * his last org.
 */
export function moversFor(trends, w, org = null) {
  const win = trends?.window || [];
  const ni = win.length - 1;
  const oi = ni - w;
  if (!trends?.players || !(w >= 1) || oi < 0) return null;
  const scale = trends.scale || trends.age_curves?.scale;
  const floor = scale === '1-100' ? 1 : 20;
  const cols = trends.cols || [];
  const idx = trendColIndexes(trends);
  const rows = [];
  for (const [id, p] of Object.entries(trends.players)) {
    if (org != null && String(p.o) !== String(org)) continue;
    let total = 0;
    const changes = [];
    const gained = [];
    const lost = [];
    for (const ci of idx) {
      const vals = p.s?.[ci];
      if (!vals) continue;
      const a = vals[oi];
      const b = vals[ni];
      if (a == null || b == null) continue;
      if (a < floor || b < floor) {
        if (b >= floor && a < floor) gained.push(cols[ci]);
        else if (a >= floor && b < floor) lost.push(cols[ci]);
        continue;
      }
      const d = b - a;
      if (d) { total += d; changes.push([cols[ci], d]); }
    }
    if (!changes.length && !gained.length && !lost.length) continue;
    changes.sort((x, y) => Math.abs(y[1]) - Math.abs(x[1]));
    rows.push({
      id, n: p.n, p: p.p, a: p.a, o: p.o, l: p.l,
      t: round1(total), c: changes.length, g: gained, x: lost,
      d: Object.fromEntries(changes.slice(0, 6).map(([c, d]) => [c, round1(d)])),
    });
  }
  const byName = (x, y) => String(x.n).localeCompare(String(y.n));
  return {
    from: trends.pulls?.[win[oi]]?.d,
    to: trends.pulls?.[win[ni]]?.d,
    changed: rows.length,
    risers: rows.filter(r => r.t > 0).sort((x, y) => y.t - x.t || byName(x, y)),
    fallers: rows.filter(r => r.t < 0).sort((x, y) => x.t - y.t || byName(x, y)),
  };
}

/**
 * The orgs in the trends file, for a team picker:
 * { named: org names A to Z, other: 'FA' and the team numbers that have no
 * name on file (StatsPlus ids the app data does not cover) }.
 */
export function trendOrgs(trends) {
  const seen = new Set();
  for (const p of Object.values(trends?.players || {})) if (p.o != null && p.o !== '') seen.add(String(p.o));
  const isOther = o => o === 'FA' || /^\d+$/.test(o);
  return {
    named: [...seen].filter(o => !isOther(o)).sort((a, b) => a.localeCompare(b)),
    other: [...seen].filter(isOther).sort((a, b) => (a === 'FA' ? -1 : b === 'FA' ? 1 : Number(a) - Number(b))),
  };
}

/**
 * Per-rating history for one player.
 * Returns null when the trends file is missing, or
 * { dates, rows: [{col, values (aligned to dates, null = not in that pull),
 *   first, last, delta}], vintages } — rows sorted by |delta| desc.
 * A player absent from the file had NO rating changes in the window.
 */
export function playerHistory(trends, playerId) {
  if (!trends || !trends.players) return null;
  const entry = trends.players[String(playerId)];
  const windowIdx = trends.window || [];
  const dates = windowIdx.map(i => (trends.pulls[i] ? trends.pulls[i].d : ''));
  if (!entry) return { dates, rows: [], vintages: trends.pulls.length };
  const rows = Object.entries(entry.s).map(([ci, values]) => {
    const present = values.filter(v => v !== null && v !== undefined);
    const first = present.length ? present[0] : null;
    const last = present.length ? present[present.length - 1] : null;
    return {
      col: trends.cols[Number(ci)] || `#${ci}`,
      values,
      first,
      last,
      delta: (first !== null && last !== null) ? last - first : 0,
    };
  });
  rows.sort((a, b) => Math.abs(b.delta) - Math.abs(a.delta));
  return { dates, rows, vintages: trends.pulls.length };
}
