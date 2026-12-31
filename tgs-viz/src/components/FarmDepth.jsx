import React, { useMemo, useState } from 'react';
import { Layers } from 'lucide-react';
import { buildFarmDepth, DONE_AGE } from '../lib/farmDepth';

const LIST_MAX = 8;
const pct = (v) => (v === null || v === undefined ? '?' : `${Math.round(v * 100)}%`);
const waa = (v) => (v === null || v === undefined ? '—' : (v > 0 ? '+' : '') + Number(v).toFixed(1));
const one = (v) => Number(v).toFixed(1);
const starterColor = (v) => (v === null || v === undefined ? 'text-slate-500'
  : v >= 0.5 ? 'text-emerald-300 font-semibold' : v >= 0.25 ? 'text-slate-200' : v >= 0.1 ? 'text-slate-400' : 'text-slate-600');
const peakColor = (v) => (v === null || v === undefined ? 'text-slate-600'
  : v > 1 ? 'text-emerald-400' : v > 0 ? 'text-slate-200' : v > -1.5 ? 'text-amber-400/80' : 'text-rose-400/80');

function rowTitle(r) {
  const spots = r.all.map((x) => `${x.pos} ${waa(x.v)}`).join(', ');
  const chance = r.source === 'now'
    ? `He is ${DONE_AGE} or older, so he is judged on his current value: ${r.mlb ? 'at MLB level now' : 'under MLB level'}${r.starter ? ', an average regular or better' : ''}.`
    : `MLB ${pct(r.mlb)}${r.source === 'stand-in' ? '*' : ''} / Starter ${pct(r.starter)} / Star ${pct(r.star)}${r.source === 'stand-in' ? ' (* stand-in from Proj Potential: he has no DEV group)' : ''}.`;
  return `${r.name}, listed ${r.listed || '?'}, placed at ${r.pos}. WAA at each spot he can play, at his ${r.basis}: ${spots}. Now ${waa(r.now)} at ${r.pos}, Proj Potential ${waa(r.peak)}. ${chance}`;
}

function Row({ r }) {
  return (
    <div className="flex items-center justify-between gap-2 px-2 py-0.5 border-t border-slate-800/40 text-xs" title={rowTitle(r)}>
      <span className="truncate text-slate-200">
        {r.name}
        {r.listed && r.listed !== r.pos && !(r.isPitcher && r.listed === 'CL') && <span className="text-amber-300/70"> ({r.listed})</span>}
        {r.also.length > 0 && <span className="text-slate-600"> +{r.also.join('/')}</span>}
      </span>
      <span className="flex items-center gap-1.5 tabular-nums shrink-0">
        <span className="text-slate-500">{r.age ?? '—'}</span>
        <span className="text-slate-600 w-7 text-right">{r.lev}</span>
        <span className={`w-8 text-right ${starterColor(r.starter)}`}>{r.source === 'now' ? (r.starter ? 'now' : 'MLB') : pct(r.starter)}</span>
        <span className={`w-8 text-right ${peakColor(r.peak)}`}>{waa(r.peak)}</span>
      </span>
    </div>
  );
}

function Spot({ s, tone }) {
  const [open, setOpen] = useState(false);
  const shown = open ? s.players : s.players.slice(0, LIST_MAX);
  const border = tone === 'thin' ? 'border-rose-500/40' : tone === 'deep' ? 'border-emerald-500/40' : 'border-slate-800';
  return (
    <div className={`bg-slate-950/40 border ${border} rounded-lg overflow-hidden`}>
      <div className="flex items-baseline justify-between px-2 py-1.5 bg-slate-900/80">
        <span className="text-sm font-black text-white">{s.key}{s.slots > 1 && <span className="text-slate-600 font-normal text-xs"> ×{s.slots}</span>}
          {tone === 'thin' && <span className="ml-1.5 text-[10px] font-semibold uppercase text-rose-400">thinnest</span>}
          {tone === 'deep' && <span className="ml-1.5 text-[10px] font-semibold uppercase text-emerald-400">deepest</span>}
        </span>
        {s.isArm ? (
          <span className="text-[11px] text-slate-400 tabular-nums" title={`The Starter % of every arm listed here, added up (${one(s.expStarters)}). For an arm that % is the chance the better of his SP and RP lines peaks at average or better: it does not say in which role. A club carries ${s.slots} here, so that is ${s.perSlot.toFixed(2)} per slot. MLB % is not added up for arms: the bar is easy to clear in relief.`}>
            <span className="text-slate-200 font-semibold">{one(s.expStarters)}</span> average or better · {s.players.length} arms
          </span>
        ) : (
          <span className="text-[11px] text-slate-400 tabular-nums" title={`Expected starters = the Starter % of every player listed here, added up (${one(s.expStarters)}). Expected MLB players = the same sum on MLB % (${one(s.expMlb)}).`}>
            <span className="text-slate-200 font-semibold">{one(s.expStarters)}</span> starters · {one(s.expMlb)} MLB
          </span>
        )}
      </div>
      {s.players.length === 0 && s.key === 'DH' && <div className="px-2 py-1.5 text-xs text-slate-500">Nobody is a DH only. Any bat can DH.</div>}
      {s.players.length === 0 && s.key !== 'DH' && (
        <div className="px-2 py-1.5 text-xs text-rose-400/80">
          Nobody with a chance projects here.
          {s.bestFillers.length > 0 && (
            <span className="text-slate-500"> Nearest: {s.bestFillers.map((r) => `${r.name} (${r.age}, ${r.lev}, ${waa(r.peak)})`).join(', ')}.</span>
          )}
        </div>
      )}
      {shown.map((r) => <Row key={r.id} r={r} />)}
      {s.players.length > LIST_MAX && (
        <button type="button" onClick={() => setOpen(!open)} className="w-full px-2 py-0.5 text-left text-[11px] text-sky-400/80 hover:text-sky-300 border-t border-slate-800/40">
          {open ? 'show fewer' : `+${s.players.length - LIST_MAX} more`}
        </button>
      )}
      {s.cover.length > 0 && (
        <div className="px-2 py-1 text-[11px] text-slate-500 border-t border-slate-800/40" title="Players placed at another spot whose value here is within 0.5 WAA of their best spot.">
          could also play here: {s.cover.slice(0, 4).map((r) => `${r.name} (${r.pos})`).join(', ')}{s.cover.length > 4 ? `, +${s.cover.length - 4}` : ''}
        </div>
      )}
      {s.fillers > 0 && <div className="px-2 py-0.5 text-[10px] text-slate-600 border-t border-slate-800/40">{s.fillers} filler{s.fillers > 1 ? 's' : ''} not listed</div>}
    </div>
  );
}

/**
 * One org's minor leaguers by the spot each would play in the majors
 * (farmDepth.js). `hitters` / `pitchers` are the page's rows (neutral park,
 * Proj Potential and the Dev chance fields stamped on).
 */
export function FarmDepthCard({ hitters, pitchers, league, team }) {
  const d = useMemo(() => buildFarmDepth(team, hitters, pitchers, { league }), [team, hitters, pitchers, league]);
  const by = Object.fromEntries(d.spots.map((s) => [s.key, s]));
  const words = (keys) => keys.map((k) => {
    const s = by[k];
    return s.players.length === 0 ? `${k} nobody` : `${k} ${one(s.expStarters)}${s.slots > 1 ? ` for ${s.slots} slots` : ''}`;
  }).join(' · ');
  const tone = (k) => (d.thinnest.includes(k) ? 'thin' : d.deepest.includes(k) ? 'deep' : null);
  if (!d.players && !d.fillers) return null;
  return (
    <div className="bg-slate-900/60 border border-slate-800 rounded-xl overflow-hidden">
      <div className="px-4 py-2.5 bg-slate-900 border-b border-slate-800">
        <div className="flex items-center gap-2 flex-wrap">
          <Layers size={15} className="text-blue-400" />
          <span className="text-sm font-black text-white">Farm depth by big-league spot</span>
          <span className="text-xs text-slate-500">{team} minors · each player once, at the spot he would play in the majors · {d.players} with a chance, {d.fillers} fillers</span>
        </div>
        <div className="mt-1 text-xs">
          <span className="text-rose-300 font-semibold">Thinnest:</span> <span className="text-slate-300">{words(d.thinnest)}</span>
          <span className="text-slate-600"> · </span>
          <span className="text-emerald-300 font-semibold">Deepest:</span> <span className="text-slate-300">{words(d.deepest)}</span>
          <span className="text-slate-500"> (expected average-or-better players, ranked per slot)</span>
        </div>
      </div>
      <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-2 p-2">
        {d.spots.map((s) => <Spot key={s.key} s={s} tone={tone(s.key)} />)}
      </div>
      <div className="px-3 py-1.5 text-[10px] text-slate-600 border-t border-slate-800/60">
        Columns: age · level now · Starter % (chance his peak is an average regular; "now" / "MLB" for a {DONE_AGE}+ player judged on his current value) · Proj Potential.
        A bat goes at the eligible spot with his highest WAA at his potential. A starter-capable arm goes at SP when starting is worth more wins above replacement than relief.
        For an arm, Starter % is the chance his better role peaks at average: it does not say which role.
        <span className="text-amber-300/70"> (CF)</span> = his listed position when it differs · +2B/3B = other spots within 0.5 WAA of his best. Hover a row for every spot.
      </div>
    </div>
  );
}
