import React, { useState, useEffect, useRef } from 'react';
import { DRAFT_BARS, DRAFT_BAR_FIELDS, draftBarsWords, isDefaultBars } from '../lib/draftBars';

/**
 * The "My rating bars" switch (draftBars.js): when on, the page hides every
 * draft player who misses the user's rating bars. `hidden` is how many this
 * page is hiding right now (shown beside the switch when it is on).
 *
 * "Edit" opens the numbers. A change applies at once and is saved in the
 * browser. An empty box means "any" (that rating is not checked).
 */
export default function DraftBars({ setting, onApply, hidden = null }) {
  const [open, setOpen] = useState(false);
  const box = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    const away = e => { if (box.current && !box.current.contains(e.target)) setOpen(false); };
    const esc = e => { if (e.key === 'Escape') setOpen(false); };
    document.addEventListener('mousedown', away);
    document.addEventListener('keydown', esc);
    return () => {
      document.removeEventListener('mousedown', away);
      document.removeEventListener('keydown', esc);
    };
  }, [open]);

  const bars = setting.bars;
  const setBar = (g, k, v) => onApply({ ...setting, bars: { ...bars, [g]: { ...bars[g], [k]: v === '' ? 0 : v } } });
  const changed = !isDefaultBars(bars);

  return (
    <div ref={box} className="relative flex items-center gap-1">
      <label
        className={`flex items-center gap-1.5 rounded-lg px-2 py-1 text-xs cursor-pointer ${setting.on ? 'bg-violet-900/40 ring-1 ring-violet-700 text-violet-100' : 'bg-slate-800 text-slate-300'}`}
        title={`When on, only players who clear your rating bars are shown. ${draftBarsWords(bars)}`}>
        <input type="checkbox" checked={setting.on} onChange={e => onApply({ ...setting, on: e.target.checked })}
          className="rounded border-slate-600" />
        My rating bars
        {setting.on && hidden !== null && <span className="text-violet-300/80">({hidden} hidden)</span>}
      </label>
      <button onClick={() => setOpen(o => !o)} title="Change the numbers"
        className={`px-2 py-1 text-xs rounded-md ${open ? 'bg-violet-700 text-white' : 'bg-slate-800 text-slate-400 hover:text-white'}`}>
        Edit{changed ? ' *' : ''}
      </button>
      {open && (
        <div className="absolute left-0 top-full mt-1 z-50 w-max bg-slate-800 border border-slate-600 rounded-lg shadow-xl p-3">
          <table className="text-xs text-slate-300">
            <tbody>
              {DRAFT_BAR_FIELDS.map(([g, name, fields]) => (
                <tr key={g}>
                  <td className="pr-3 py-1 font-semibold text-slate-200">{name}</td>
                  {fields.map(([k, label]) => (
                    <td key={k} className="pr-3 py-1">
                      <label className="flex items-center gap-1 whitespace-nowrap">
                        {label}
                        <input type="number" min="0" max="80" step="5" placeholder="any"
                          value={bars[g][k] > 0 ? bars[g][k] : ''}
                          onChange={e => setBar(g, k, e.target.value)}
                          className="w-14 py-0.5 px-1 bg-slate-900 border border-slate-600 rounded text-sm text-slate-200 text-right" />
                      </label>
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
          <div className="mt-2 flex items-center gap-3 text-xs text-slate-500">
            <span>At least this rating. Empty = any. An arm stays if he clears the SP row or the RP row.</span>
            {changed && (
              <button onClick={() => onApply({ ...setting, bars: DRAFT_BARS })} className="text-slate-300 hover:text-white underline">
                Reset
              </button>
            )}
            <button onClick={() => setOpen(false)} className="ml-auto px-2 py-1 rounded-md bg-slate-700 text-slate-200 hover:bg-slate-600">
              Done
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
