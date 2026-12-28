import { useEffect, useEffectEvent, useRef, useState } from 'react';
import { useOutletContext } from 'react-router-dom';
import { message } from '../Services/api';
import { accounts, checks } from '../Services/accounts';
import { categories } from '../Services/categories';
import { today } from '../Services/values';

// The key contains all inputs that should invalidate a read.
export function useRead<T>(key: string | null, read: (signal: AbortSignal) => Promise<T>, delay = 0) {
  const [version, bump] = useState(0);
  const [state, set] = useState<{ key: string; data?: T; error?: string; }>();
  const token = JSON.stringify([key, version]);
  const run = useEffectEvent(read);
  useEffect(() => {
    if (key === null) return;
    const controller = new AbortController();
    const { signal } = controller;
    const timer = setTimeout(() => {
      run(signal).then(data => {
        if (!signal.aborted) set({ key: token, data });
      }).catch(e => {
        if (!signal.aborted) set({ key: token, error: message(e) });
      });
    }, delay);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [key, token, delay]);
  const current = state?.key === token ? state : undefined;
  return { data: current?.data, error: current?.error, loading: key !== null && !current, retry: () => bump(n => n + 1) };
}
export function useAction() {
  const lock = useRef(false);
  const [busy, set] = useState(false);
  const [error, fail] = useState('');
  async function run(task: () => Promise<void>) {
    if (lock.current) return;
    lock.current = true;
    set(true);
    fail('');
    try { await task(); } catch (e) { fail(message(e)); }
    finally { lock.current = false; set(false); }
  }
  return { busy, error, run, clear: () => fail('') };
}
export function useDashboard() {
  const [day, change] = useState(() => today());
  useEffect(() => {
    const update = () => change(today());
    const timer = setInterval(update, 30000);
    window.addEventListener('focus', update);
    return () => { clearInterval(timer); window.removeEventListener('focus', update); };
  }, []);
  const ac = useRead(day, s => accounts(day, s));
  const cats = useRead('categories', categories);
  const recent = useRead(day, s => checks(s));
  return { day, ac, cats, recent };
}
export const useLedger = () => useOutletContext<ReturnType<typeof useDashboard>>();
