/**
 * orgDepth.js: who our own org already has at a draft prospect's position
 * and around his age, against what our minor league teams need there.
 *
 * User, 2026-11-22: "need a way to be a bit positionally aware on our draft
 * board ... there are soo many C in our board", then "how many players we
 * already have in our org around the players age at those positions", then
 * "i see many positions where there are like only 4 dudes depth after the
 * first couple of rounds i would really like to focus on filling out depth".
 *
 * THE COUNT. For one prospect: the players of our org at his listed position
 * (CL counts with RP, LF and RF count together as corner OF) who are his age
 * or younger, or up to DEPTH_AGE_BAND years older, plus the players we
 * already took in this draft (they are not in the org rows until they sign).
 * The window has no lower end (user: a young player should "count for anyone
 * their age and up"). "Ahead" = those with more Ctrl wins than him.
 *
 * FULL (user, same day): "2 for each minor league team C, 2 SS ..., 2 2B,
 * 2 3B, 2 CF, 4 COF - DH and 1B are dime a dozen we only want elite bats
 * there. 7 SP, 10~ RP". So full = DEPTH_PER_TEAM x our minor league teams,
 * and need = (full - count) / full, from +1 (nobody) through 0 (full) down to
 * -1 (twice full or more). 1B and DH have no need: they never move.
 *
 * FLEXIBILITY (same message): "if a player is SS they should be valued higher
 * because they can play 2B, 3B as well ... SP can also be RP so valued
 * slightly higher. CF can also be COF so valued slightly higher. some players
 * will have multi positional value such as being able to pitch and hit or
 * being able to play IF and OF or C and OF". So a prospect gets DEPTH_FLEX
 * for each OTHER spot he covers where we are short: the spots his listed
 * position covers (DEPTH_COVERS, the user's rule), the spots his row is
 * flagged Eligible at (the app's own rule), and one more for a two-way
 * player. DEPTH_FLEX and its cap are my numbers, not the user's.
 *
 * The Depth switch (BOARD_DEPTH, off by default) adds (need + flex) x wins
 * to the Draft Board's score. It is the user's preference, not a measured
 * value, and it is ours alone: the Mock Draft and the team grades do not use
 * it.
 *
 * REJECTED: the first build measured need against the other orgs' average
 * count. User: "why is neal gosselin #1 ... why would it not be like sancho
 * aguirre ... those guys are less average depth because they are rare ... if
 * a league has a shortage of them it increases their value". A position that
 * is thin in every org is scarce, not fine. Do not bring that baseline back.
 *
 * Pure module, so a node check can import it.
 */

/** An org player counts for a prospect when he is at most this many years older; every younger player counts. */
export const DEPTH_AGE_BAND = 2;
/** The hover lists at most this many of our players (the best by Ctrl wins). */
export const DEPTH_LIST_MAX = 15;
/** Board wins at need 1 (nobody at the spot) when the user leaves the box empty. */
export const DEPTH_WINS_DEFAULT = 1;
/** Minor league teams when the rows do not show them and the box is empty. */
export const DEPTH_TEAMS_DEFAULT = 6;
/** Players wanted per minor league team (the user's numbers). 1B and DH have none. */
export const DEPTH_PER_TEAM = Object.freeze({ C: 2, SS: 2, '2B': 2, '3B': 2, CF: 2, COF: 4, SP: 7, RP: 10 });
/** The other spots a listed position covers (the user's rule). */
export const DEPTH_COVERS = Object.freeze({ SS: ['2B', '3B'], CF: ['COF'], SP: ['RP'] });
/** Need added for each other short spot he covers, and the most it adds up to. */
export const DEPTH_FLEX = 0.1;
export const DEPTH_FLEX_MAX = 0.3;

export const BOARD_DEPTH = Object.freeze({ on: false, wins: null, teams: null });
const DEPTH_KEY = 'tgs.boardDepth';

// Row flags (the app's own eligibility rule) and the spot each one means.
const ELIGIBLE = [['C Eligible', 'C'], ['2B Eligible', '2B'], ['3B Eligible', '3B'], ['SS Eligible', 'SS'],
  ['CF Eligible', 'CF'], ['LF Eligible', 'COF'], ['RF Eligible', 'COF']];
// Levels that are not a minor league team of ours to fill.
const NOT_A_TEAM = new Set(['', 'MLB', 'WL', 'INT', 'FA', 'AMA']);
const SPOT_NAME = { COF: 'corner OF' };

const num = v => { const n = parseFloat(v); return Number.isFinite(n) ? n : null; };
const yes = v => v === true || ['true', '1', 'yes', 'y'].includes(String(v ?? '').trim().toLowerCase());
const spotOf = pos => {
  const p = String(pos || '').trim().toUpperCase();
  return p === 'CL' ? 'RP' : (p === 'LF' || p === 'RF') ? 'COF' : p;
};
const spotName = s => SPOT_NAME[s] || s;
// Unsigned players (the draft class, free agents) carry org '0'.
const orgName = o => { const s = String(o ?? '').trim(); return s && s !== '0' ? s : null; };
const clamp = v => Math.max(-1, Math.min(1, v));

/**
 * Index our org's players by spot.
 * @param {Array} orgRows   every league row (hitters and pitchers); filtered to myOrg here
 * @param {Array} classRows the full draft class (rows carry DraftedTeam once picked)
 * @param {string} myOrg    our org's name as the rows spell it (ORG / DraftedTeam)
 * @returns {Map<string, Array>} spot -> [{ id, name, age, lev, ctrl, picked }],
 *   with .teams = our minor league teams seen in the rows (0 when none)
 */
export function buildOrgDepth(orgRows, classRows, myOrg) {
  const index = new Map();
  index.teams = 0;
  if (!myOrg) return index;
  const seen = new Set();
  const levels = new Set();
  const add = (p, picked) => {
    const id = String(p.ID ?? p.Name);
    const age = num(p.Age);
    const s = spotOf(p.POS);
    if (seen.has(id) || age === null || !s) return;
    seen.add(id);
    if (!index.has(s)) index.set(s, []);
    index.get(s).push({ id, name: p.Name, age, lev: picked ? 'drafted this year' : (p.Lev || ''), ctrl: num(p.Dev_CtrlWins), picked });
  };
  for (const p of orgRows || []) {
    if (orgName(p.ORG) !== myOrg) continue;
    const lev = String(p.Lev ?? '').trim().toUpperCase();
    if (!NOT_A_TEAM.has(lev)) levels.add(lev);
    add(p, false);
  }
  for (const p of classRows || []) if (orgName(p.DraftedTeam) === myOrg) add(p, true);
  index.teams = levels.size;
  return index;
}

/** Clean a Depth setting: on / off, Board wins at need 1 and the minor league teams (null = the defaults). */
export function normalizeDepth(d) {
  const pos = v => { const n = Number(v); return v !== null && v !== undefined && v !== '' && Number.isFinite(n) && n > 0 ? n : null; };
  return { on: !!(d && d.on), wins: pos(d && d.wins), teams: pos(d && d.teams) };
}

export function loadBoardDepth() {
  try {
    const raw = typeof localStorage !== 'undefined' ? localStorage.getItem(DEPTH_KEY) : null;
    return raw ? normalizeDepth(JSON.parse(raw)) : { ...BOARD_DEPTH };
  } catch {
    return { ...BOARD_DEPTH };
  }
}

/** Save the Depth setting for the next visit and tell the open pages. Returns the cleaned setting. */
export function saveBoardDepth(d) {
  const n = normalizeDepth(d);
  try {
    if (typeof localStorage !== 'undefined') localStorage.setItem(DEPTH_KEY, JSON.stringify(n));
  } catch { /* storage blocked: the page keeps the setting until a reload */ }
  try {
    if (typeof window !== 'undefined') window.dispatchEvent(new CustomEvent('tgs:boardDepth', { detail: n }));
  } catch { /* no window (node check) */ }
  return n;
}

/** Board wins at need 1: the user's, else the default. */
export function depthWins(setting) {
  return setting && setting.wins > 0 ? setting.wins : DEPTH_WINS_DEFAULT;
}

/** Our minor league teams: the user's box, else the levels seen in our rows, else the default. */
export function depthTeams(setting, index) {
  if (setting && setting.teams > 0) return setting.teams;
  return index && index.teams > 0 ? index.teams : DEPTH_TEAMS_DEFAULT;
}

/**
 * Our depth for one prospect. null when there is no org index (no my_org set).
 * @param {object} setting the Depth setting (its teams box sets "full"); the on / off switch is not read here
 * @returns {{ n, ahead, hi, pos, full, need, flex, total, covers, twoWay, words }}
 *   n = our players at his spot in the age window, full = what our teams
 *   need there (null at 1B / DH), need = (full - n) / full, flex = the bonus
 *   for the other short spots he covers, total = need + flex (null at 1B / DH)
 */
export function depthFor(index, player, myOrg, setting = null, band = DEPTH_AGE_BAND) {
  if (!index || !index.size || !player) return null;
  const age = num(player.Age);
  const s = spotOf(player.POS);
  if (age === null || !s) return null;
  const own = String(player.ID ?? player.Name);
  const ctrl = num(player.Dev_CtrlWins);
  const teams = depthTeams(setting, index);
  const inWindow = spot => (index.get(spot) || []).filter(o => o.id !== own && o.age <= age + band);
  const fullAt = spot => (DEPTH_PER_TEAM[spot] ? DEPTH_PER_TEAM[spot] * teams : null);

  const near = inWindow(s).sort((x, y) => (y.ctrl ?? -99) - (x.ctrl ?? -99));
  const n = near.length;
  const ahead = ctrl === null ? 0 : near.filter(o => o.ctrl !== null && o.ctrl > ctrl).length;
  const full = fullAt(s);
  const need = full === null ? null : clamp((full - n) / full);

  // The other spots he covers where we are short.
  const others = new Set(DEPTH_COVERS[s] || []);
  for (const [key, spot] of ELIGIBLE) if (spot !== s && yes(player[key])) others.add(spot);
  const covers = [...others]
    .map(spot => ({ spot, n: inWindow(spot).length, full: fullAt(spot) }))
    .filter(c => c.full !== null && c.n < c.full);
  const twoWay = player['Bat Peak'] != null || player['Arm Peak'] != null;
  const flex = need === null ? 0 : Math.min(DEPTH_FLEX_MAX, DEPTH_FLEX * (covers.length + (twoWay ? 1 : 0)));
  const total = need === null ? null : need + flex;

  const hi = Math.round(age) + band;
  const head = `${myOrg} at ${spotName(s)}, age ${hi} and under: ${n} player${n === 1 ? '' : 's'}. `
    + (full === null ? 'No depth boost at 1B or DH'
      : `Full is ${full} (${DEPTH_PER_TEAM[s]} a team x ${teams} minor league teams)`);
  const flexLine = flex > 0
    ? [`Also covers ${[...covers.map(c => `${spotName(c.spot)} (${c.n} of ${c.full})`), ...(twoWay ? ['two-way'] : [])].join(', ')}: +${flex.toFixed(1)}`]
    : [];
  const second = ctrl === null ? [] : [`${ahead} of them ${ahead === 1 ? 'has' : 'have'} more Ctrl wins than his ${ctrl.toFixed(1)}`];
  const lines = near.slice(0, DEPTH_LIST_MAX).map(o => `${o.name}, ${Math.round(o.age)}, ${o.lev}${o.ctrl === null ? '' : `, ${o.ctrl.toFixed(1)} Ctrl wins`}`);
  if (n > DEPTH_LIST_MAX) lines.push(`and ${n - DEPTH_LIST_MAX} more`);
  return { n, ahead, hi, pos: s, full, need, flex, total, covers, twoWay, words: [head, ...flexLine, ...second, ...lines].join('\n') };
}

/** Wins the Depth setting adds to a player's Board score (negative where we are crowded); 0 when off, at 1B / DH, or when the depth is unknown. */
export function depthBump(depth, setting) {
  if (!setting || !setting.on || !depth || !Number.isFinite(depth.total)) return 0;
  return depthWins(setting) * depth.total;
}

/** A few words on one player's bump, for the Board cell's hover. */
export function depthBumpWords(depth) {
  if (!depth || depth.full === null) return '';
  const also = [...depth.covers.map(c => spotName(c.spot)), ...(depth.twoWay ? ['two-way'] : [])];
  return `${spotName(depth.pos)} ${depth.n} of ${depth.full}` + (depth.flex > 0 ? `; also covers ${also.join(', ')}` : '');
}

/** One line for the header; '' when the setting is off. */
export function depthWords(setting, myOrg, index) {
  if (!setting || !setting.on) return '';
  const w = depthWins(setting).toFixed(1);
  const teams = depthTeams(setting, index);
  const per = Object.entries(DEPTH_PER_TEAM).map(([spot, k]) => `${k} ${spotName(spot)}`).join(', ');
  return `Depth on: up to +${w} Board wins at a position where ${myOrg || 'your org'} is short (the first number under Our depth), down to -${w} where it is crowded. `
    + `Full = a team needs ${per}, times ${teams} minor league teams. A player who also covers another short spot gets a little more. 1B and DH do not change`;
}
