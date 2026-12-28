import { useEffect, useRef, useState } from 'react';
import { useAction, useLedger, useRead } from '../../Hooks/useFinance';
import * as service from '../../Services/accounts';
import { amount, dateLabel, requiredName, rub } from '../../Services/values';
import { Status } from '../../UI/Status';
import type { AccountRead as Account, AccountType, ReconciliationRead } from '../../Types/api';
import { Select } from '../../UI/Select';
import s from './Styles.module.scss';

const kinds = [
  { value: 'bank_card', label: 'Карта' },
  { value: 'cash', label: 'Наличные' },
  { value: 'savings', label: 'Накопительный счёт' },
] as const;

function AccountIcon({ kind }: { kind: Account['account_type']; }) {
  return (
    <svg viewBox="0 0 80 80" aria-hidden="true" fill="currentColor">
      {kind === 'bank_card' ? (
        <path
          fillRule="evenodd"
          d="M5 27V16Q5 10 11 10H69Q75 10 75 16V27ZM5 36H75V68Q75 74 69 74H11Q5 74 5 68ZM17 49V56H37V49ZM51 49V56H63V49Z"
        />
      ) : kind === 'cash' ? (
        <path
          fillRule="evenodd"
          d="M2 24L40 1L78 24V38H2ZM40 15a7 7 0 1 0 .01 0ZM8 44H15V72H28V44H35V72H47V44H54V72H66V44H73V72H78V79H2V72H8Z"
        />
      ) : (
        <path
          fillRule="evenodd"
          d="M13 2H66V12H60V8H13Q6 11 13 15H75Q79 15 79 19V77H13Q1 77 1 65V13Q1 2 13 2ZM59 40a7 7 0 1 0 .01 0Z"
        />
      )}
    </svg>
  );
}

export function AccountsPage() {
  const { ac } = useLedger();
  const [archived, show] = useState(false);
  const [selected, open] = useState<number>();
  const rows = ac.data?.filter(a => a.is_archived === archived);
  return <section className={s.page}>
    <div className="controls">
      <button aria-pressed={!archived} onClick={() => show(false)}>Активные</button>
      <button aria-pressed={archived} onClick={() => show(true)}>Архив</button>
      <button className={s.primary} onClick={() => open(0)}>＋ Добавить счёт</button>
    </div>
    <Status read={ac} label="Счета" />
    <div className={s.grid}>
      {rows?.length === 0 && <p>{archived ? 'Архив пуст' : 'Добавьте первый счёт'}</p>}
      {rows?.map(a => <article key={a.id} className={s[a.account_type]}>
        <AccountIcon kind={a.account_type} />
        <div><h2>{a.name}</h2><p>{rub(a.balance)}</p>
          <button onClick={() => open(a.id)}>{archived ? 'История' : 'Детали и сверка'}</button>
        </div>
      </article>)}
    </div>
    {selected !== undefined && <Details id={selected} close={() => open(undefined)} created={() => show(false)} />}
  </section>;
}
function Snapshot({ row }: { row: ReconciliationRead; }) {
  return <article className="sheet">
    <strong>{dateLabel(row.reconciliation_date)} · {row.status === 'matched' ? 'Совпадает' : 'Есть расхождение'}</strong>
    <p>Расчётный {rub(row.calculated_balance)}</p>
    <p>Фактический {rub(row.actual_balance)}</p>
    <p>Разница {rub(row.difference)}</p>{row.note}
  </article>;
}
function Details({ id, close, created }: { id: number; close: () => void; created: () => void; }) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => { dialog.current?.showModal(); }, []);
  const { ac, recent, day } = useLedger();
  const [date, change] = useState(day);
  const [offset, page] = useState(0);
  const [result, display] = useState<ReconciliationRead>();
  const info = useRead(id ? String(id) : null, s => service.account(id, s));
  const history = useRead(id ? String(offset) : null, s => service.checks(s, id, offset));
  const value = useRead(id && date ? date : null, s => service.balance(id, date, s));
  const { busy, run, error } = useAction();
  const a = info.data;
  return <dialog ref={dialog} onCancel={e => { if (busy) e.preventDefault(); }} onClose={close}>
    <button disabled={busy} onClick={close}>Закрыть</button>
    <Status read={info} label="Счёт" />
    {(!id || a) && <>
      <h2>{a?.name || 'Новый счёт'}{a?.is_archived ? ' · Архив' : ''}</h2>
      {!a?.is_archived && <form onSubmit={e => {
        e.preventDefault();
        const data = new FormData(e.currentTarget);
        void run(async () => {
          const body = { name: requiredName(String(data.get('name'))), account_type: data.get('account_type') as AccountType };
          if (id) await service.editAccount(id, body);
          else {
            const raw = String(data.get('opening_balance'));
            await service.createAccount({ ...body, opening_balance: raw ? amount(raw, 0n) : null, opening_balance_date: String(data.get('opening_balance_date')) });
            created();
          }
          ac.retry();
          recent.retry();
          close();
        });
      }}>
        <label>Название<input name="name" required maxLength={100} defaultValue={a?.name} /></label>
        <label>Тип счёта<Select name="account_type" defaultValue={a?.account_type} options={[...kinds]} /></label>
        {!id && <>
          <label>Начальный остаток, ₽<input inputMode="decimal" name="opening_balance" placeholder="Необязательно" /></label>
          <label>Начало учёта<input type="date" name="opening_balance_date" defaultValue={day} required /></label>
        </>}
        <button className={s.primary} disabled={busy}>Сохранить</button>
        {a && <button type="button" disabled={busy} onClick={() => void run(async () => {
          if (!confirm('Перенести счёт «' + a.name + '» в архив? История сохранится.')) return;
          await service.archive(id);
          ac.retry();
          close();
        })}>В архив</button>}
      </form>}
      {a && <>
        <h3>Остаток на дату</h3>
        <input aria-label="Дата остатка и сверки" type="date" value={date} disabled={busy} onChange={e => { change(e.target.value); display(undefined); }} />
        <Status read={value} label="Остаток" />
        {value.data && <p>Расчётный {rub(value.data.balance)}</p>}
        {!a.is_archived && <form onSubmit={e => {
          e.preventDefault();
          const form = e.currentTarget;
          const data = new FormData(form);
          void run(async () => {
            display(await service.reconcile({ account_id: id, reconciliation_date: date, actual_balance: amount(String(data.get('actual')), null), note: String(data.get('note')).trim() || null }));
            form.reset();
            page(0);
            history.retry();
            recent.retry();
          });
        }}>
          <label>Фактический остаток, ₽<input name="actual" required /></label>
          <label>Заметка<input name="note" maxLength={2000} /></label>
          <button disabled={busy || !value.data}>Сверить</button>
        </form>}
        {result && <Snapshot row={result} />}
      </>}
      {error && <p role="alert">{error}</p>}
      {a && <>
        <h3>История сверок</h3>
        <Status read={history} label="История" />
        {history.data?.total === 0 && 'Сверок нет'}
        {history.data?.reconciliations.map(row => <Snapshot key={row.id} row={row} />)}
        {offset > 0 && <button onClick={() => page(offset - 10)}>Назад</button>}
        {history.data && offset + 10 < history.data.total && <button onClick={() => page(offset + 10)}>Вперёд</button>}
      </>}
    </>}
  </dialog>;
}
