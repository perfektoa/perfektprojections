import React, { useState, useEffect, useMemo, useRef } from 'react';
import { LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, ReferenceLine, ReferenceDot } from 'recharts';
import { Sprout, Loader2, ChevronDown, ChevronRight, ArrowDown, ArrowUp } from 'lucide-react';
import { loadRisers, invalidateRisers, riserRows, riserOrgs, gradeLine, shortDate, WINDOW_ORDER, NOT_MINE } from '../lib/risers';
import { useDataVersion, registerInvalidator } from '../lib/dataVersion';
import { useAppConfig } from '../lib/controlApi';
import { fmtOdds, fmtWaa } from '../lib/devSignals';

/**
 * RisersPage (user, 2026-12-14: "catch the guys growing throughout the year or
 * over the course of their career ... with ideally date of big jumps ... the
 * point is finding guys who are gettable").
 *
 * Players 26 and younger whose Pot went up, read from the whole ratings
 * archive (backtest/risers.py -> risers.json). One row per player: Pot and Ovr
 * then and now, his career line, and the dates of his jumps. A row opens to
 * the full chart and every jump on file.
 *
 * Information only. Nothing on this page feeds a projection.
 */

// The file is written next to the trends file, so it follows the same refresh.
registerInvalidator('trends', league => invalidateRisers(league || undefined));

const POT_COLOR = '#fbbf24';
const OVR_COLOR = '#38bdf8';
const JUMP_COLOR = '#34d399';
const STORE_KEY = 'tgs-risers';
const ROW_CAP = 300;
const DEFAULTS = { win: 'season', team: '', type: '', maxPot: 55, minGain: 5, hideMlb: false };

function readSaved() {
  try {
    const v = JSON.parse(localStorage.getItem(STORE_KEY) || 'null');
    return v && typeof v === 'object' ? { ...DEFAULTS, ...v } : DEFAULTS;
  } catch {
    return DEFAULTS;
  }
}

const signed = v => (v > 0 ? `+${v}` : `${v}`);
const orgLabel = o => (o === 'FA' ? 'Free agent' : o);

/** The newest value at or before pull index i, or null. */
function valueAt(entry, key, i) {
  const arr = entry[key] || [];
  for (let k = Math.min(i - entry.f, arr.length - 1); k >= 0; k--) {
    if (arr[k] != null) return arr[k];
  }
  return null;
}

/** Small career line: Pot and Ovr at every pull on file, big jumps as dots. */
function Spark({ row, times, width = 170, height = 36 }) {
  const pot = gradeLine(row, 'P');
  const ovr = gradeLine(row, 'O');
  const all = [...pot, ...ovr];
  if (all.length < 2) return <span className="text-slate-600">—</span>;
  const t0 = times[row.f];
  const t1 = times[times.length - 1];
  const span = Math.max(t1 - t0, 1);
  let lo = Math.min(...all.map(p => p.v)) - 2;
  let hi = Math.max(...all.map(p => p.v)) + 2;
  if (hi - lo < 12) { const mid = (hi + lo) / 2; lo = mid - 6; hi = mid + 6; }
  const x = i => 2 + ((times[i] - t0) / span) * (width - 4);
  const y = v => 2 + (1 - (v - lo) / (hi - lo)) * (height - 4);
  const path = pts => pts.map((p, k) => `${k ? 'L' : 'M'}${x(p.i).toFixed(1)},${y(p.v).toFixed(1)}`).join(' ');
  const dots = (row.ev || []).filter(e => e[2]).map(e => ({ i: e[0], v: valueAt(row, 'P', e[0]) })).filter(d => d.v != null);
  return (
    <svg width={width} height={height} className="block">
      {row.from > row.f && (
        <line x1={x(row.from)} x2={x(row.from)} y1={0} y2={height} stroke="#475569" strokeDasharray="2 2" />
      )}
      <path d={path(ovr)} fill="none" stroke={OVR_COLOR} strokeWidth={1.25} />
      <path d={path(pot)} fill="none" stroke={POT_COLOR} strokeWidth={1.5} />
      {dots.map((d, k) => <circle key={k} cx={x(d.i)} cy={y(d.v)} r={2.2} fill={JUMP_COLOR} />)}
    </svg>
  );
}

function ChartTip({ active, payload }) {
  if (!active || !payload || !payload.length) return null;
  const p = payload[0].payload;
  return (
    <div className="bg-slate-900 border border-slate-700 rounded px-2.5 py-1.5 text-xs max-w-xs">
      <div className="text-slate-300 font-semibold">{shortDate(p.d)}</div>
      {p.Pot != null && <div style={{ color: POT_COLOR }}>Pot {p.Pot}</div>}
      {p.Ovr != null && <div style={{ color: OVR_COLOR }}>Ovr {p.Ovr}</div>}
      {p.pos && <div className="text-slate-500">Listed at {p.pos}</div>}
      {p.ev && <div className="text-emerald-300 mt-1">{p.ev}</div>}
    </div>
  );
}

/** The open row: the full chart, every jump on file and the position changes. */
function Detail({ row, pulls, times }) {
  const data = useMemo(() => {
    const ev = new Map((row.ev || []).map(e => [e[0], e[1]]));
    const out = [];
    for (let k = 0; k < row.P.length; k++) {
      const i = row.f + k;
      if (row.P[k] == null && row.O[k] == null) continue;
      out.push({ t: times[i], d: pulls[i], Pot: row.P[k], Ovr: row.O[k], ev: ev.get(i) || null });
    }
    return out;
  }, [row, pulls, times]);
  const big = (row.ev || []).filter(e => e[2]).map(e => ({ i: e[0], v: valueAt(row, 'P', e[0]) })).filter(d => d.v != null);
  // Jumps and position changes in one list, newest first.
  const log = [
    ...(row.ev || []).map(e => ({ i: e[0], text: e[1], cls: e[2] ? 'text-emerald-300' : 'text-slate-400' })),
    ...(row.pc || []).map(m => ({
      i: m[0], cls: 'text-violet-300',
      text: `Position ${m[1] || '?'} to ${m[2] || '?'}${m[3] != null ? `, Pot ${signed(m[3])}` : ''}${m[4] != null ? `, Ovr ${signed(m[4])}` : ''}`,
    })),
  ].sort((a, b) => b.i - a.i);
  const year = t => String(new Date(t).getUTCFullYear());
  // One tick per January 1 inside the line, so no year shows twice.
  const ticks = [];
  if (data.length) {
    for (let y = new Date(data[0].t).getUTCFullYear(); y <= new Date(data[data.length - 1].t).getUTCFullYear(); y++) {
      const t = Date.UTC(y, 0, 1);
      if (t >= data[0].t && t <= data[data.length - 1].t) ticks.push(t);
    }
  }
  const vals = data.flatMap(d => [d.Pot, d.Ovr]).filter(v => v != null);
  const lo = Math.floor((Math.min(...vals) - 3) / 5) * 5;
  const hi = Math.ceil((Math.max(...vals) + 3) / 5) * 5;
  return (
    <div className="px-4 py-3 bg-slate-950/60 border-t border-slate-800 grid grid-cols-1 xl:grid-cols-5 gap-4">
      <div className="xl:col-span-3">
        <div className="flex items-center gap-4 text-[11px] text-slate-400 mb-1">
          <span><span className="inline-block w-3 h-0.5 align-middle mr-1" style={{ background: POT_COLOR }} />Pot</span>
          <span><span className="inline-block w-3 h-0.5 align-middle mr-1" style={{ background: OVR_COLOR }} />Ovr</span>
          <span><span className="inline-block w-2 h-2 rounded-full align-middle mr-1" style={{ background: JUMP_COLOR }} />big jump</span>
          <span className="text-slate-500">{shortDate(pulls[row.f])} to {shortDate(pulls[pulls.length - 1])}</span>
        </div>
        <ResponsiveContainer width="100%" height={230}>
          <LineChart data={data} margin={{ top: 8, right: 16, bottom: 0, left: -18 }}>
            <CartesianGrid stroke="#1e293b" />
            <XAxis dataKey="t" type="number" scale="time" domain={['dataMin', 'dataMax']} tickFormatter={year}
              ticks={ticks.length ? ticks : undefined}
              tick={{ fill: '#64748b', fontSize: 11 }} stroke="#334155" />
            <YAxis domain={[lo, hi]} tick={{ fill: '#64748b', fontSize: 11 }} stroke="#334155" />
            <Tooltip content={<ChartTip />} />
            {row.from > row.f && <ReferenceLine x={times[row.from]} stroke="#475569" strokeDasharray="3 3" />}
            {(row.pc || []).map((m, k) => (
              <ReferenceLine key={`pc${k}`} x={times[m[0]]} stroke="#a78bfa" strokeDasharray="2 2"
                label={{ value: `${m[1] || '?'}→${m[2] || '?'}`, fill: '#a78bfa', fontSize: 10, position: 'insideTop' }} />
            ))}
            <Line type="stepAfter" dataKey="Ovr" stroke={OVR_COLOR} strokeWidth={1.5} dot={false} connectNulls isAnimationActive={false} />
            <Line type="stepAfter" dataKey="Pot" stroke={POT_COLOR} strokeWidth={2} dot={false} connectNulls isAnimationActive={false} />
            {big.map((d, k) => <ReferenceDot key={`b${k}`} x={times[d.i]} y={d.v} r={3.5} fill={JUMP_COLOR} stroke="none" />)}
          </LineChart>
        </ResponsiveContainer>
      </div>
      <div className="xl:col-span-2 text-xs">
        <p className="text-[10px] uppercase tracking-wider text-slate-500 mb-1">Every jump on file ({(row.ev || []).length})</p>
        <div className="max-h-[230px] overflow-auto space-y-0.5 pr-1">
          {log.length === 0 && <p className="text-slate-500">No dated jump. His rise is in the line only.</p>}
          {log.map((e, k) => (
            <div key={k} className={e.cls}>
              <span className="font-mono text-slate-500 mr-2">{pulls[e.i]}</span>{e.text}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

function Pick({ label, value, onChange, children }) {
  return (
    <label className="flex items-center gap-2 text-xs text-slate-400">
      {label}
      <select value={value} onChange={e => onChange(e.target.value)}
        className="bg-slate-800 border border-slate-700 rounded px-2 py-1 text-white text-sm">
        {children}
      </select>
    </label>
  );
}

function Grade({ from, to, gain }) {
  return (
    <span className="whitespace-nowrap font-mono">
      <span className="text-slate-500">{from ?? '—'} → </span>
      <span className="text-slate-200">{to ?? '—'}</span>
      <span className={`ml-1.5 font-bold ${gain > 0 ? 'text-green-400' : gain < 0 ? 'text-red-400' : 'text-slate-500'}`}>{signed(gain)}</span>
    </span>
  );
}

export default function RisersPage({ league, hitters, pitchers }) {
  const [file, setFile] = useState(undefined);
  const version = useDataVersion(league, 'trends');
  const shownLeague = useRef(null);
  useEffect(() => {
    const refresh = shownLeague.current === league;
    shownLeague.current = league;
    if (!refresh) setFile(undefined);
    let on = true;
    loadRisers(league).then(f => {
      if (!on) return;
      if (f == null && refresh) { invalidateRisers(league); setFile(prev => (prev ?? f)); return; }
      setFile(f);
    });
    return () => { on = false; };
  }, [league, version]);

  const [opt, setOpt] = useState(readSaved);
  const set = patch => setOpt(prev => {
    const next = { ...prev, ...patch };
    try { localStorage.setItem(STORE_KEY, JSON.stringify(next)); } catch { /* private mode */ }
    return next;
  });
  const [sort, setSort] = useState({ key: 'dPot', dir: -1 });
  const [open, setOpen] = useState(null);
  const [showAll, setShowAll] = useState(false);

  const myOrg = useAppConfig()?.leagues?.[league]?.my_org || null;
  const orgs = useMemo(() => riserOrgs(file), [file]);
  const times = useMemo(() => (file?.pulls || []).map(d => Date.parse(`${d}T00:00:00Z`)), [file]);
  const wins = useMemo(() => WINDOW_ORDER.filter(k => file?.windows?.[k]), [file]);
  const win = wins.includes(opt.win) ? opt.win : (wins.includes('season') ? 'season' : wins[0]);
  const team = opt.team === '' || opt.team === NOT_MINE || opt.team === 'FA' || orgs.includes(opt.team) ? opt.team : '';

  // The app's own read of each player (dev numbers), joined on ID.
  const app = useMemo(() => {
    const m = new Map();
    for (const p of hitters || []) m.set(String(p.ID), p);
    for (const p of pitchers || []) m.set(String(p.ID), p);
    return m;
  }, [hitters, pitchers]);

  const rows = useMemo(() => {
    if (!file || !win) return [];
    const base = riserRows(file, win, {
      team, myOrg, type: opt.type, maxPot: opt.maxPot === '' ? null : Number(opt.maxPot),
      minGain: Number(opt.minGain), hideMlb: opt.hideMlb,
    }).map(r => {
      const p = app.get(r.id);
      return { ...r, peak: p?.Dev_PeakP50 ?? null, mlb: p?.Dev_PeakMlb ?? null };
    });
    if (sort.key === 'dPot') return sort.dir < 0 ? base : [...base].reverse();
    const val = r => (r[sort.key] == null ? -Infinity : r[sort.key]);
    return [...base].sort((a, b) => (val(a) - val(b)) * sort.dir || b.dPot - a.dPot);
  }, [file, win, team, myOrg, opt.type, opt.maxPot, opt.minGain, opt.hideMlb, app, sort]);

  useEffect(() => { setShowAll(false); setOpen(null); }, [league, win, team, opt.type, opt.maxPot, opt.minGain, opt.hideMlb]);

  if (file === undefined) {
    return (
      <div className="flex items-center justify-center h-full text-slate-400 gap-2">
        <Loader2 size={18} className="animate-spin" /> Loading risers…
      </div>
    );
  }
  if (!file || !wins.length) {
    return (
      <div className="flex items-center justify-center h-full">
        <div className="text-center max-w-md text-slate-400 text-sm space-y-2">
          <p className="text-white font-bold">No risers file yet for {league}</p>
          <p>Run Get StatsPlus Ratings on the Control page. Every pull writes this file from the whole ratings archive.</p>
        </div>
      </div>
    );
  }

  const shown = showAll ? rows : rows.slice(0, ROW_CAP);
  const hasApp = app.size > 0;
  const th = (key, label, align = 'right') => (
    <th className={`px-2 py-1.5 ${align === 'left' ? 'text-left' : 'text-right'} cursor-pointer select-none hover:text-slate-300`}
      onClick={() => setSort(s => (s.key === key ? { key, dir: -s.dir } : { key, dir: -1 }))}>
      {label}
      {sort.key === key && (sort.dir < 0
        ? <ArrowDown size={10} className="inline ml-0.5" /> : <ArrowUp size={10} className="inline ml-0.5" />)}
    </th>
  );
  const cols = hasApp ? 12 : 10;

  return (
    <div className="h-full overflow-auto p-5 space-y-4">
      <div className="flex items-end justify-between flex-wrap gap-3">
        <div>
          <h1 className="text-xl font-black text-white flex items-center gap-2"><Sprout size={20} className="text-green-400" /> Risers — {league}</h1>
          <p className="text-xs text-slate-500 mt-0.5">
            Players 26 and younger whose Pot went up. {file.pulls.length} pulls on file, {shortDate(file.pulls[0])} to {shortDate(file.pulls[file.pulls.length - 1])}.
          </p>
        </div>
        <div className="flex items-center gap-4 flex-wrap">
          <Pick label="Window" value={win} onChange={v => set({ win: v })}>
            {wins.map(k => <option key={k} value={k}>{file.windows[k].label}</option>)}
          </Pick>
          <Pick label="Team" value={team} onChange={v => set({ team: v })}>
            <option value="">All teams</option>
            {myOrg && <option value={NOT_MINE}>Every team but mine</option>}
            <option value="FA">Free agents</option>
            {orgs.map(o => <option key={o} value={o}>{o}{o === myOrg ? ' (yours)' : ''}</option>)}
          </Pick>
          <Pick label="Type" value={opt.type} onChange={v => set({ type: v })}>
            <option value="">Hitters and pitchers</option>
            <option value="H">Hitters</option>
            <option value="P">Pitchers</option>
          </Pick>
          <Pick label="Pot now at most" value={opt.maxPot} onChange={v => set({ maxPot: v === '' ? '' : Number(v) })}>
            {[40, 45, 50, 55, 60, 65].map(v => <option key={v} value={v}>{v}</option>)}
            <option value="">Any</option>
          </Pick>
          <Pick label="Pot up at least" value={opt.minGain} onChange={v => set({ minGain: Number(v) })}>
            {[3, 5, 8, 10, 15].map(v => <option key={v} value={v}>{v}</option>)}
          </Pick>
          <label className="flex items-center gap-1.5 text-xs text-slate-400 cursor-pointer">
            <input type="checkbox" checked={!!opt.hideMlb} onChange={e => set({ hideMlb: e.target.checked })} />
            Hide MLB players
          </label>
        </div>
      </div>

      <p className="text-xs text-slate-500">
        {file.windows[win].label}{win !== 'career' ? `: since ${shortDate(file.windows[win].from)}` : ': every pull on file for the player'}.{' '}
        <span className="text-slate-300 font-semibold">{rows.length.toLocaleString()}</span> player{rows.length === 1 ? '' : 's'}.
        Click a row for the full chart and every jump.
      </p>

      <div className="bg-slate-900 border border-slate-800 rounded-xl overflow-hidden">
        <table className="w-full text-sm">
          <thead>
            <tr className="text-[10px] uppercase tracking-wider text-slate-500 border-b border-slate-800">
              <th className="text-left px-4 py-1.5">Player</th>
              <th className="text-left px-2 py-1.5">Pos</th>
              {th('a', 'Age')}
              <th className="text-left px-2 py-1.5">Team</th>
              <th className="text-left px-2 py-1.5">Lev</th>
              {th('dPot', 'Pot')}
              {th('dOvr', 'Ovr')}
              {hasApp && th('peak', 'Exp peak')}
              {hasApp && th('mlb', 'MLB %')}
              <th className="text-left px-2 py-1.5">Career line</th>
              {th('last', 'Jumps in the window', 'left')}
            </tr>
          </thead>
          <tbody>
            {shown.length === 0 && (
              <tr><td colSpan={cols} className="px-4 py-6 text-center text-slate-500">No player passes these filters. Lower "Pot up at least" or widen the window.</td></tr>
            )}
            {shown.map(r => {
              const isOpen = open === r.id;
              const mine = myOrg && r.o === myOrg;
              return (
                <React.Fragment key={r.id}>
                  <tr onClick={() => setOpen(isOpen ? null : r.id)}
                    className={`border-b border-slate-800/50 hover:bg-slate-800/40 cursor-pointer align-top ${mine ? 'bg-blue-950/30' : ''}`}>
                    <td className="px-4 py-1.5 whitespace-nowrap">
                      <div className="flex items-center gap-1 text-slate-200 font-medium">
                        {isOpen ? <ChevronDown size={13} className="text-slate-500" /> : <ChevronRight size={13} className="text-slate-500" />}
                        {r.n}
                      </div>
                      {(r.moves.length > 0 || r.passed) && (
                        <div className="flex flex-wrap gap-1 mt-0.5 ml-4">
                          {r.moves.map((m, k) => (
                            <span key={k} className="text-[10px] px-1.5 py-0.5 rounded bg-violet-900/40 text-violet-300"
                              title={`Position change on ${file.pulls[m[0]]}. The Pot and Ovr gains leave that pull out.`}>
                              {m[1] || '?'} → {m[2] || '?'}{m[3] ? ` (Pot ${signed(m[3])})` : ''}
                            </span>
                          ))}
                          {r.passed && (
                            <span className="text-[10px] px-1.5 py-0.5 rounded bg-emerald-900/40 text-emerald-300"
                              title={`His Ovr (${r.ovr}) is above the Pot he had at the start of the window (${r.pot0}).`}>
                              past his old Pot
                            </span>
                          )}
                        </div>
                      )}
                    </td>
                    <td className="px-2 py-1.5 text-slate-400">{r.p || '—'}</td>
                    <td className="px-2 py-1.5 text-slate-400 text-right">{r.a != null ? Math.round(r.a) : '—'}</td>
                    <td className={`px-2 py-1.5 whitespace-nowrap max-w-[170px] overflow-hidden text-ellipsis ${mine ? 'text-blue-300' : 'text-slate-400'}`}>{orgLabel(r.o) || '—'}</td>
                    <td className="px-2 py-1.5 text-slate-500">{r.l && r.l !== 'FA' ? r.l : '—'}</td>
                    <td className="px-2 py-1.5 text-right"><Grade from={r.pot0} to={r.pot} gain={r.dPot} /></td>
                    <td className="px-2 py-1.5 text-right"><Grade from={r.ovr0} to={r.ovr} gain={r.dOvr} /></td>
                    {hasApp && <td className="px-2 py-1.5 text-right font-mono text-slate-300">{fmtWaa(r.peak) || '—'}</td>}
                    {hasApp && <td className="px-2 py-1.5 text-right font-mono text-slate-300">{fmtOdds(r.mlb) || '—'}</td>}
                    <td className="px-2 py-1"><Spark row={r} times={times} /></td>
                    <td className="px-2 py-1.5">
                      {r.events.length === 0 && <span className="text-xs text-slate-600">no dated jump</span>}
                      {r.events.slice(0, 3).map((e, k) => (
                        <div key={k} title={`${file.pulls[e[0]]}: ${e[1]}`}
                          className={`text-xs truncate max-w-[440px] ${e[2] ? 'text-emerald-300' : 'text-slate-400'}`}>
                          <span className="font-mono text-slate-500 mr-1.5">{shortDate(file.pulls[e[0]], win === 'career' || win === 'y1')}</span>{e[1]}
                        </div>
                      ))}
                      {r.events.length > 3 && <div className="text-[10px] text-slate-600">{r.events.length - 3} more</div>}
                    </td>
                  </tr>
                  {isOpen && (
                    <tr><td colSpan={cols} className="p-0"><Detail row={r} pulls={file.pulls} times={times} /></td></tr>
                  )}
                </React.Fragment>
              );
            })}
          </tbody>
        </table>
        {rows.length > shown.length && (
          <button onClick={() => setShowAll(true)}
            className="w-full py-2 text-xs text-blue-400 hover:bg-slate-800/50 border-t border-slate-800">
            Show all {rows.length.toLocaleString()} players
          </button>
        )}
      </div>

      <div className="text-[11px] text-slate-500 space-y-1 max-w-5xl">
        <p>
          <span style={{ color: POT_COLOR }}>Pot</span> and <span style={{ color: OVR_COLOR }}>Ovr</span> are OOTP's own grades. The gains leave out any pull
          where his listed position changed; that change shows as a purple tag with its own Pot change. The dashed line in a career line marks the start of the window.
        </p>
        <p>
          <span className="text-emerald-300">Green</span> = a big jump: core ratings up 10 points or more in one pull, Pot or Ovr up 3 or more, or a new pitch.
          Jumps have dates only where two pulls are 45 days or less apart; older seasons show in the line only.
        </p>
        <p>
          Lab or normal development: a lab result raises a current rating, and an excellent result raises the potential too.
          An excellent result can lift Pot a lot in one pull (owners in this league have seen up to 25), so one big Pot jump on one date points to the lab.
          Many small steps over many pulls point to normal development.
        </p>
        {file.skipped_pot?.length > 0 && (
          <p>Pot of the {file.skipped_pot.join(', ')} pull is left out: the next pull took its changes back league-wide.</p>
        )}
      </div>
    </div>
  );
}
