/**
 * draftBars.js: the user's rating bars for the draft. A switch on the draft
 * pages hides every player who misses them.
 *
 * User, 2026-12-08: "for bats POT at least: 45 babip/45 avk, current at least
 * 30/30. SP potential at least 40 stu/50 hra/45 ctrl/50 stam, RP 45/45/45 any
 * stam. ideally as a clickable." Then: "make the numbers editable on the page".
 *
 * These are the user's own preferences, not a measured finding. DRAFT_BARS
 * holds the numbers the user gave; the page can change them, and the changed
 * set is saved in the browser with the switch. The numbers are read off the
 * ratings as the files show them (the one-number rating, not a vR / vL split):
 *   bat   BABIP = 'BABIP' now, 'HT P' potential; Avoid K = 'Ks' now, 'K P' potential
 *   arm   Stuff = 'STU P', HRA = 'HRR P', Control = 'CON P' (potential);
 *         Stamina = 'STM' (OOTP has one stamina rating, no potential)
 * An arm passes when he clears the SP bar or the RP bar. A bar of 0 means
 * "any": it is not checked. A missing rating fails every bar above 0.
 */
export const DRAFT_BARS = {
  bat: { potBabip: 45, potAvoidK: 45, nowBabip: 30, nowAvoidK: 30 },
  sp: { stuff: 40, hra: 50, control: 45, stamina: 50 },
  rp: { stuff: 45, hra: 45, control: 45, stamina: 0 },
};

/** The boxes of the editor: [group key, group name, [[bar key, label], ...]]. */
export const DRAFT_BAR_FIELDS = [
  ['bat', 'Bats', [['potBabip', 'Pot BABIP'], ['potAvoidK', 'Pot Avoid K'], ['nowBabip', 'Now BABIP'], ['nowAvoidK', 'Now Avoid K']]],
  ['sp', 'SP', [['stuff', 'Pot Stuff'], ['hra', 'Pot HRA'], ['control', 'Pot Control'], ['stamina', 'Stamina']]],
  ['rp', 'RP', [['stuff', 'Pot Stuff'], ['hra', 'Pot HRA'], ['control', 'Pot Control'], ['stamina', 'Stamina']]],
];

const BAR_MAX = 80;
const num = (v) => { const n = parseFloat(v); return Number.isFinite(n) ? n : null; };
const atLeast = (v, bar) => { if (!(bar > 0)) return true; const n = num(v); return n !== null && n >= bar; };

/** A full set of bars: every number between 0 and 80, the defaults where one is missing or bad. */
export function cleanBars(b) {
  const out = {};
  for (const [g, , fields] of DRAFT_BAR_FIELDS) {
    out[g] = {};
    for (const [k] of fields) {
      const n = num(b && b[g] ? b[g][k] : null);
      out[g][k] = n === null ? DRAFT_BARS[g][k] : Math.min(BAR_MAX, Math.max(0, Math.round(n)));
    }
  }
  return out;
}

/** True when the set equals the numbers the user gave. */
export const isDefaultBars = (bars) => DRAFT_BAR_FIELDS.every(([g, , fields]) => fields.every(([k]) => bars[g][k] === DRAFT_BARS[g][k]));

/** True when a hitter clears the bat bar. */
export function batPasses(p, bars = DRAFT_BARS) {
  const b = bars.bat;
  return atLeast(p['HT P'], b.potBabip) && atLeast(p['K P'], b.potAvoidK)
    && atLeast(p['BABIP'], b.nowBabip) && atLeast(p['Ks'], b.nowAvoidK);
}

const armClears = (p, b) => atLeast(p['STU P'], b.stuff) && atLeast(p['HRR P'], b.hra)
  && atLeast(p['CON P'], b.control) && atLeast(p['STM'], b.stamina);

/** 'SP' when a pitcher clears the SP bar, else 'RP' when he clears the RP bar, else null. */
export function armPasses(p, bars = DRAFT_BARS) {
  if (armClears(p, bars.sp)) return 'SP';
  if (armClears(p, bars.rp)) return 'RP';
  return null;
}

/** kind: 'hitter' | 'pitcher' (the file the row came from). */
export const passesDraftBars = (p, kind, bars = DRAFT_BARS) => (kind === 'pitcher' ? armPasses(p, bars) !== null : batPasses(p, bars));

/** The bars in words, for the hover. */
export function draftBarsWords(bars = DRAFT_BARS) {
  const say = (g) => DRAFT_BAR_FIELDS.find(([k]) => k === g)[2]
    .map(([k, label]) => (bars[g][k] > 0 ? `${label} ${bars[g][k]}+` : `any ${label}`)).join(', ');
  return `Bats: ${say('bat')}. SP: ${say('sp')}. RP: ${say('rp')}. `
    + 'An arm stays when he clears the SP bar or the RP bar.';
}

const KEY = 'tgs.draftBars.v1';
const EVENT = 'tgs:draftBars';
const clean = (s) => ({ on: !!(s && s.on), bars: cleanBars(s && s.bars) });

/** The saved switch and numbers: off, with the user's numbers, by default. */
export function loadDraftBars() {
  try {
    const raw = typeof localStorage !== 'undefined' ? localStorage.getItem(KEY) : null;
    return clean(raw ? JSON.parse(raw) : null);
  } catch {
    return clean(null);
  }
}

/** Save the switch and numbers for the next visit and tell the open pages. Returns the cleaned setting. */
export function saveDraftBars(s) {
  const n = clean(s);
  try {
    if (typeof localStorage !== 'undefined') localStorage.setItem(KEY, JSON.stringify(n));
  } catch { /* storage blocked: the page keeps the setting until a reload */ }
  try {
    if (typeof window !== 'undefined') window.dispatchEvent(new CustomEvent(EVENT, { detail: n }));
  } catch { /* no window (node check) */ }
  return n;
}
export const DRAFT_BARS_EVENT = EVENT;
