import { useState, useEffect, useCallback } from 'react';
import { loadBoardWeights, saveBoardWeights, loadBoardEconomy, saveBoardEconomy } from '../lib/draftValue';
import { loadBoardDepth, saveBoardDepth } from '../lib/orgDepth';
import { loadDraftBars, saveDraftBars, DRAFT_BARS_EVENT } from '../lib/draftBars';

/**
 * The "My rating bars" switch (draftBars.js): hide draft players who miss the
 * user's rating bars. Saved and shared the same way as the weights.
 */
export function useDraftBars() {
  const [bars, setBars] = useState(loadDraftBars);
  useEffect(() => {
    const onChange = e => setBars(e.detail ? { ...e.detail } : loadDraftBars());
    const onStorage = () => setBars(loadDraftBars());
    window.addEventListener(DRAFT_BARS_EVENT, onChange);
    window.addEventListener('storage', onStorage);
    return () => {
      window.removeEventListener(DRAFT_BARS_EVENT, onChange);
      window.removeEventListener('storage', onStorage);
    };
  }, []);
  const apply = useCallback(s => setBars(saveDraftBars(s)), []);
  return [bars, apply];
}

/**
 * The Board depth setting (orgDepth.js): thin positions in our org get Board
 * wins. Saved and shared the same way as the weights.
 */
export function useBoardDepth() {
  const [depth, setDepth] = useState(loadBoardDepth);
  useEffect(() => {
    const onChange = e => setDepth(e.detail ? { ...e.detail } : loadBoardDepth());
    const onStorage = () => setDepth(loadBoardDepth());
    window.addEventListener('tgs:boardDepth', onChange);
    window.addEventListener('storage', onStorage);
    return () => {
      window.removeEventListener('tgs:boardDepth', onChange);
      window.removeEventListener('storage', onStorage);
    };
  }, []);
  const apply = useCallback(d => setDepth(saveBoardDepth(d)), []);
  return [depth, apply];
}

/**
 * The Board economy setting (draftValue.js): demand taken off the Board score.
 * Saved and shared across pages the same way as the weights.
 */
export function useBoardEconomy() {
  const [econ, setEcon] = useState(loadBoardEconomy);
  useEffect(() => {
    const onChange = e => setEcon(e.detail ? { ...e.detail } : loadBoardEconomy());
    const onStorage = () => setEcon(loadBoardEconomy());
    window.addEventListener('tgs:boardEconomy', onChange);
    window.addEventListener('storage', onStorage);
    return () => {
      window.removeEventListener('tgs:boardEconomy', onChange);
      window.removeEventListener('storage', onStorage);
    };
  }, []);
  const apply = useCallback(e => setEcon(saveBoardEconomy(e)), []);
  return [econ, apply];
}

/**
 * The Board score weights (draftValue.js): the saved set, or the defaults.
 * Every page using this hook sees a change made on any of them, and the set
 * survives a reload (browser storage).
 */
export function useBoardWeights() {
  const [weights, setWeights] = useState(loadBoardWeights);
  useEffect(() => {
    const onChange = e => setWeights(e.detail ? { ...e.detail } : loadBoardWeights());
    const onStorage = () => setWeights(loadBoardWeights());
    window.addEventListener('tgs:boardWeights', onChange);
    window.addEventListener('storage', onStorage);
    return () => {
      window.removeEventListener('tgs:boardWeights', onChange);
      window.removeEventListener('storage', onStorage);
    };
  }, []);
  const apply = useCallback(w => setWeights(saveBoardWeights(w)), []);
  return [weights, apply];
}
