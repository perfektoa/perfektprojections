import React, { useState, useEffect } from 'react';
import { economyRate } from '../lib/draftValue';

/**
 * The Board economy switch: a checkbox and two boxes in $M. The price of a
 * win is the user's; left empty it is the league's free-agent price
 * (winPrice, shown as the placeholder). The slot value is the bonus his pick
 * comes with; 0 counts every dollar of a demand. A change applies at once.
 */
export default function BoardEconomy({ econ, onApply, winPrice }) {
  const [rate, setRate] = useState(econ.rateM ?? '');
  const [slot, setSlot] = useState(econ.slotM || '');
  // Follow a change made on another page, but keep the text being typed here
  // ("2." on the way to "2.5") while it still means the saved number.
  useEffect(() => {
    setRate(r => ((parseFloat(r) || null) === (econ.rateM ?? null) ? r : (econ.rateM ?? '')));
    setSlot(s => ((parseFloat(s) || 0) === (econ.slotM || 0) ? s : (econ.slotM || '')));
  }, [econ.rateM, econ.slotM]);

  const send = (patch) => onApply({ ...econ, ...patch });
  const league = economyRate({ rateM: null }, winPrice);
  const box = 'w-14 py-0.5 px-1 bg-slate-900 border border-slate-600 rounded text-sm text-slate-200 text-right';

  return (
    <div className={`flex flex-wrap items-center gap-2 rounded-lg px-2 py-1 ${econ.on ? 'bg-emerald-900/40 ring-1 ring-emerald-700' : 'bg-slate-800'}`}
      title="When on, each player's dollar demand comes off his Board score: (demand - slot value) / price of a win. Slot demands do not change. A lower price of a win makes money matter more.">
      <label className="flex items-center gap-1.5 text-xs text-slate-300 cursor-pointer">
        <input type="checkbox" checked={econ.on} onChange={e => send({ on: e.target.checked })}
          className="rounded border-slate-600" />
        Economy
      </label>
      <label className="flex items-center gap-1 text-xs text-slate-400" title="What you will pay for one win. Empty = the league's free-agent price per win.">
        $
        <input type="number" min="0" step="0.5" value={rate}
          placeholder={league ? (league / 1e6).toFixed(1) : ''}
          onChange={e => { setRate(e.target.value); send({ rateM: e.target.value === '' ? null : parseFloat(e.target.value) }); }}
          className={box} />
        M a win
      </label>
      <label className="flex items-center gap-1 text-xs text-slate-400" title="The slot value of your pick. Only the demand above it counts; a demand under it is a saving. 0 = count the whole demand.">
        slot $
        <input type="number" min="0" step="0.5" value={slot} placeholder="0"
          onChange={e => { setSlot(e.target.value); send({ slotM: parseFloat(e.target.value) || 0 }); }}
          className={box} />
        M
      </label>
    </div>
  );
}
