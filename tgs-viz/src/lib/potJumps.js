/**
 * Potential jumps (backtest/pot_jumps.py; user, 2026-10-28: "find guys the
 * second they increase"). Who had a core potential rating move in the last
 * half game-year of pulls, ages 16-26, read pull by pull. It covers the new
 * draft and international classes, which the growth columns and the ML cannot
 * read until they have a year of pulls.
 *
 * Fields set on each player in the file:
 *   _jumpUp    rises of the core potential ratings, in 5-point steps (drops not netted)
 *   _jumpNet   net change of the same, in 5-point steps
 *   _jumpPot   net Pot change over the window
 *   _jumpLast  game date of the latest move
 *   _jumpNew   true when that move is in the latest pull
 *   _jumpWords every move, one line per pull, for the hover
 */

export async function fetchPotJumps(base) {
  try {
    const res = await fetch(`${base}/pot_jumps.json`);
    const ctype = res.headers.get('content-type') || '';
    if (!res.ok || !ctype.includes('json')) return null;
    const json = await res.json();
    return json && json.players ? json : null;
  } catch {
    return null;
  }
}

export function applyPotJumps(rows, file) {
  if (!Array.isArray(rows) || !file || !file.players) return rows;
  const players = file.players;
  return rows.map(p => {
    const e = players[String(p.ID)];
    if (!e) return p;
    const lines = (e.moves || []).map(([d, w]) => `${d}: ${w}`);
    return {
      ...p,
      _jumpUp: e.up,
      _jumpNet: e.steps,
      _jumpPot: e.pot,
      _jumpLast: e.last,
      _jumpNew: !!e.new,
      _jumpWords: lines.join('\n'),
    };
  });
}
