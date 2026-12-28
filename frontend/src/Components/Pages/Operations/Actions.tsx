import { useState, useEffect, useRef } from 'react';
import { useAction, useLedger, useRead } from '../../Hooks/useFinance';
import { Status } from '../../UI/Status';
import * as ops from '../../Services/operations';
import * as tr from '../../Services/transfers';
import { pathLabel } from '../../Services/categories';
import { dateLabel, amount, rub } from '../../Services/values';
import type { OperationRead, TransferRead, CategoryType } from '../../Types/api';
import { Categories } from './Categories';

type Mode = 'income' | 'expense' | 'transfer' | 'categories' | 'transfers';
type Done = (notice: string) => void;
export function Actions({ id, done }: { id?: number; done: Done; }) {
  const [mode, show] = useState<Mode>();
  const [transferId, pick] = useState<number>();
  const [filter, search] = useState('');
  const detail = useRead(id ? String(id) : null, s => ops.operation(id!, s));
  const row = detail.data;
  const list = useRead(mode === 'transfers' ? 'list' : null, tr.transfers);
  const tid = transferId ?? (!mode ? row?.transfer_id : null);
  const linked = useRead(tid ? String(tid) : null, s => tr.transfer(tid!, s));
  const existing = !mode && row && (row.operation_type === 'income' || row.operation_type === 'expense') ? row : undefined;
  return <>
    <div className="controls">
      {(['income', 'expense', 'transfer', 'categories', 'transfers'] as const).map((m, i) =>
        <button key={m} aria-pressed={mode === m} onClick={() => { show(m === mode ? undefined : m); pick(undefined); }}>
          {['＋ Доход', '＋ Расход', 'Перевод', 'Категории', 'Все переводы'][i]}
        </button>)}
    </div>
    <Status read={detail} label="Операция" />
    {row && !mode && <p>№{row.id} · {row.account_name} · {dateLabel(row.operation_date)} · {rub(row.amount)} · {row.comment || row.category_name}
      {row.operation_type === 'opening_balance' && 'Начальный остаток'}</p>}
    {mode === 'categories' && <Categories />}
    {mode === 'transfers' && <section className="sheet controls">
      <Status read={list} label="Переводы" />
      <input type="search" placeholder="Поиск перевода" value={filter} onChange={e => { search(e.target.value); pick(undefined); }} />
      <select aria-label="Перевод" value={transferId ?? ''} onChange={e => pick(Number(e.target.value) || undefined)}>
        <option value="">{list.data?.length === 0 ? 'Нет переводов' : 'Выберите перевод'}</option>
        {list.data?.filter(t => [t.comment, t.source_account_name, t.target_account_name, t.amount, dateLabel(t.operation_date)].join(' ').toLowerCase().includes(filter.toLowerCase()))
          .map(t => <option value={t.id} key={t.id}>№{t.id} · {dateLabel(t.operation_date)} · {t.source_account_name} → {t.target_account_name} · {rub(t.amount)}</option>)}
      </select>
    </section>}
    <Status read={linked} label="Перевод" />
    {(existing || linked.data || mode === 'income' || mode === 'expense' || mode === 'transfer') &&
      <Editor key={mode + ':' + tid + ':' + id} row={existing} transfer={linked.data} isTransfer={mode === 'transfer' || !!linked.data}
        type={mode === 'income' || existing?.operation_type === 'income' ? 'income' : 'expense'} done={done} />}
  </>;
}
function Editor({ row, transfer, isTransfer, type, done }: { row?: OperationRead; transfer?: TransferRead; isTransfer: boolean; type: CategoryType; done: Done; }) {
  const { ac, cats, day } = useLedger();
  const action = useAction();
  const checking = useRef<AbortController | null>(null);
  useEffect(() => () => checking.current?.abort(), []);
  const old = transfer ?? row;
  const [raw, set] = useState(old?.amount ?? '');
  const calculation = useRead(!isTransfer && raw.trim() ? raw : null, s => ops.evaluate(raw, s), 350);
  const options = ac.data?.filter(a => !a.is_archived).map(a => <option key={a.id} value={a.id}>{a.name}</option>);
  const label = isTransfer ? 'Перевод' : type === 'income' ? 'Доход' : 'Расход';
  return <form className="sheet controls" onSubmit={e => {
    e.preventDefault();
    const fields = new FormData(e.currentTarget);
    void action.run(async () => {
      const common = { operation_date: String(fields.get('date')), comment: String(fields.get('comment')).trim() || null };
      const account_id = Number(fields.get('source'));
      if (isTransfer) {
        await tr.saveTransfer({ ...common, amount: amount(raw), source_account_id: account_id, target_account_id: Number(fields.get('target')) }, transfer?.id);
      } else {
        const body = { ...common, account_id, category_id: Number(fields.get('category')), amount: amount(calculation.data ?? '') };
        const create = { ...body, operation_type: type };
        checking.current = new AbortController();
        const matches = await ops.matches(create, row?.id, checking.current.signal);
        if (checking.current.signal.aborted) return;
        if (matches.length && !confirm('Возможный дубль №' + matches.map(x => x.id).join(', ') + '. Сохранить всё равно?')) return;
        if (row) await ops.editOperation(row.id, body);
        else {
          const result = await ops.createOperation(create);
          if (result.duplicate_warning) return done('Сохранено. ' + result.duplicate_warning.message);
        }
      }
      done('Изменения сохранены');
    });
  }}>
    {ac.data && !options?.length && <span role="alert">Сначала добавьте активный счёт в разделе «Мои счета».</span>}
    {!isTransfer && cats.data && !cats.data.some(c => c.is_effectively_active && c.category_type === type) &&
      <span role="alert">Создайте категорию подходящего типа в разделе «Категории».</span>}
    <strong>{label}{old ? ' №' + old.id : ''}</strong>
    <label>{isTransfer ? 'Откуда' : 'Счёт'}<select name="source" key={String(!!ac.data)} required defaultValue={transfer?.source_account_id ?? row?.account_id ?? ''}>
      <option value="">Выберите счёт</option>{options}
    </select></label>
    {isTransfer ? <label>Куда<select name="target" key={String(!!ac.data)} required defaultValue={transfer?.target_account_id ?? ''}>
      <option value="">Выберите счёт</option>{options}
    </select></label> : <label>Категория<select name="category" key={String(!!cats.data)} required defaultValue={row?.category_id ?? ''}>
      <option value="">Выберите категорию</option>
      {cats.data?.filter(c => c.is_effectively_active && c.category_type === type).map(c =>
        <option key={c.id} value={c.id}>{pathLabel(c, cats.data!)}</option>)}
    </select></label>}
    <label>Дата<input type="date" name="date" defaultValue={old?.operation_date ?? day} required /></label>
    <label>Сумма, ₽<input required maxLength={200} value={raw} onChange={e => set(e.target.value)} placeholder={isTransfer ? '0,00' : '350+120+90'} />
      {calculation.data && <output>{rub(calculation.data)}</output>}
    </label>
    <Status read={calculation} label="Сумма" />
    <label>Комментарий<input name="comment" maxLength={2000} defaultValue={old?.comment ?? ''} /></label>
    <button disabled={action.busy || !ac.data || (!isTransfer && (!cats.data || !calculation.data))}>Сохранить</button>
    {old && <button type="button" disabled={action.busy} onClick={() => void action.run(async () => {
      if (!confirm('Удалить ' + label.toLowerCase() + ' №' + old.id + ' на ' + rub(old.amount) + (transfer ? ' вместе с обеими операциями' : '') + '?')) return;
      if (transfer) await tr.deleteTransfer(transfer.id);
      else await ops.deleteOperation(old.id);
      done('Удалено');
    })}>Удалить</button>}
    {action.error && <p role="alert">{action.error}</p>}
  </form>;
}
