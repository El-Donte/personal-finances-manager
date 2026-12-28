import { health } from '../Services/api';
import { useRead } from '../Hooks/useFinance';
import { useState } from 'react';
type Read = { loading: boolean; error?: string; retry: () => void; };
export function Status({ read, label = 'Данные' }: { read: Read; label?: string; }) {
  const [test, start] = useState(false);
  const check = useRead(test && read.error ? 'health' : null, health);
  if (read.loading) return <p role="status">{label} · Загрузка…</p>;
  if (!read.error) return null;
  return <div role="alert">{label} · {read.error}{' '}
    <button type="button" onClick={() => { start(false); read.retry(); }}>Повторить</button>
    <button type="button" onClick={() => { start(true); check.retry(); }}>Проверить связь</button>
    {check.loading ? ' Проверка…' : check.error ? ' Нет связи с API' : check.data ? ' API отвечает' : null}
  </div>;
}
