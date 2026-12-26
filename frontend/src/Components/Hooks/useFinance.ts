import { useEffect, useState, useMemo } from 'react';
import { useOutletContext } from 'react-router-dom';
import { load, message, type Ledger } from '../Services/api';
import { summary, analytics } from '../Services/finance';
import type { Period } from '../Types/dashboard';
export function useDashboard() {
  const [ledger, set] = useState<Ledger | null>(null);
  const [error, fail] = useState('');
  const [version, bump] = useState(0);
  useEffect(() => {
    const c = new AbortController();
    load(c.signal)
      .then((data) => {
        if (!c.signal.aborted) {
          set(data);
          fail('');
        }
      })
      .catch((e) => {
        if (!c.signal.aborted) fail(message(e));
      });
    return () => c.abort();
  }, [version]);
  const data = useMemo(() => (ledger ? summary(ledger) : null), [ledger]);
  return {
    ledger,
    data,
    error,
    loading: !ledger && !error,
    refresh: () => bump((n) => n + 1),
  };
}
export function useLedger() {
  return useOutletContext<ReturnType<typeof useDashboard>>();
}
export function useAnalytics(period: Period) {
  const { ledger, error, loading } = useLedger();
  return { error, loading, data: ledger ? analytics(ledger, period) : null };
}
