import React, { useState, useEffect } from 'react';
import { DEPTH_WINS_DEFAULT, DEPTH_PER_TEAM, DEPTH_TEAMS_DEFAULT } from '../lib/orgDepth';

/**
 * The Board depth switch: a checkbox and two boxes. "Teams" is how many minor
 * league teams we fill (left empty: the levels seen in our org's rows,
 * `teams`); a position is full at its per-team number (DEPTH_PER_TEAM) times
 * that. "Wins" is the most the Board moves (nobody at the position). A change
 * applies at once.
 */
export default function BoardDepth({ setting, onApply, teams }) {
  const [wins, setWins] = useState(setting.wins ?? '');
  const [nTeams, setNTeams] = useState(setting.teams ?? '');
  // Follow a change made on another page, but keep the text being typed here
  // ("1." on the way to "1.5") while it still means the saved number.
  useEffect(() => {
    setWins(w => ((parseFloat(w) || null) === (setting.wins ?? null) ? w : (setting.wins ?? '')));
    setNTeams(t => ((parseFloat(t) || null) === (setting.teams ?? null) ? t : (setting.teams ?? '')));
  }, [setting.wins, setting.teams]);

  const send = (patch) => onApply({ ...setting, ...patch });
  const val = t => (t === '' ? null : parseFloat(t));
  const box = 'w-12 py-0.5 px-1 bg-slate-900 border border-slate-600 rounded text-sm text-slate-200 text-right';
  const per = Object.entries(DEPTH_PER_TEAM).map(([spot, k]) => `${k} ${spot === 'COF' ? 'corner OF' : spot}`).join(', ');

  return (
    <div className={`flex flex-wrap items-center gap-2 rounded-lg px-2 py-1 ${setting.on ? 'bg-sky-900/40 ring-1 ring-sky-700' : 'bg-slate-800'}`}
      title={`When on, the Board favors positions where your org has few bodies (the first number in the Our depth column). A minor league team needs ${per}; a position is full at that number times your teams. Under full adds wins, over it takes wins off. A player who also covers another short spot gets a little more. 1B and DH do not change. Draft Board only.`}>
      <label className="flex items-center gap-1.5 text-xs text-slate-300 cursor-pointer">
        <input type="checkbox" checked={setting.on} onChange={e => send({ on: e.target.checked })}
          className="rounded border-slate-600" />
        Depth
      </label>
      <label className="flex items-center gap-1 text-xs text-slate-400" title="How many minor league teams you fill. Empty = the levels your org has players at.">
        teams
        <input type="number" min="1" step="1" value={nTeams} placeholder={String(teams > 0 ? teams : DEPTH_TEAMS_DEFAULT)}
          onChange={e => { setNTeams(e.target.value); send({ teams: val(e.target.value) }); }}
          className={box} />
      </label>
      <label className="flex items-center gap-1 text-xs text-slate-400" title="How strong. The Board wins a player gets at a position where you have nobody. Higher = depth matters more.">
        <input type="number" min="0" step="0.5" value={wins} placeholder={String(DEPTH_WINS_DEFAULT)}
          onChange={e => { setWins(e.target.value); send({ wins: val(e.target.value) }); }}
          className={box} />
        wins
      </label>
    </div>
  );
}
