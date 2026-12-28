import { Actions } from './Actions';
import { useLedger, useRead } from '../../Hooks/useFinance';
import { Fragment, useState } from 'react';
import { Select } from '../../UI/Select';
import { transaction, journal, types, pageNumbers } from './model';
import { operations, type Filters } from '../../Services/operations';
import { pathLabel } from '../../Services/categories';
import { Status } from '../../UI/Status';
import { OperationsTable } from './OperationsTable';
import s from './Styles.module.scss';

const sizes = [8, 16, 32].map((n) => ({
  value: String(n),
  label: n + ' на странице',
}));

export function OperationsPage() {
  const { ac, cats } = useLedger();
  const [filters, setFilters] = useState<Filters>({});
  const [search, find] = useState('');
  const [notice, notify] = useState('');
  const [version, bump] = useState(0);
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(8);
  const [selected, setSelected] = useState(new Set<string>());
  const invalid = !!(filters.date_from && filters.date_to && filters.date_from > filters.date_to);
  const term = search.trim();
  const key = JSON.stringify([filters, term, version, term ? null : [page, size]]);
  const read = useRead(invalid ? null : key, s => term ? journal(filters, term, s) : operations(filters, size, (page - 1) * size, s), term ? 450 : 80);
  const filtered = read.data;
  const offset = term ? (page - 1) * size : 0;
  const visible = (filtered?.operations.slice(offset, offset + size) ?? []).map(transaction);
  const count = Math.ceil((filtered?.total ?? 0) / size);
  const pages = pageNumbers(page, count);
  const id = selected.size === 1 ? Number([...selected][0]) : undefined;
  function go(n: number) {
    setSelected(new Set());
    setPage(n);
    notify('');
  }
  function update(change: Filters) {
    setFilters({ ...filters, ...change });
    go(1);
  }
  function toggle(id: string) {
    setSelected((previous) => {
      const next = new Set(previous);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }


  return <section className={s.page}>
    <Status read={ac} label="Счета" />
    <Status read={cats} label="Категории" />
    <Actions key={version + ':' + id} id={id} done={text => {
      go(1);
      notify(text);
      bump(n => n + 1);
      ac.retry();
    }} />
    {notice && <p role="status">{notice}</p>}
    <div className="controls">
      <label>С<input type="date" onChange={e => update({ date_from: e.target.value })} /></label>
      <label>По<input type="date" onChange={e => update({ date_to: e.target.value })} /></label>
      <label>Тип<select onChange={e => update({ operation_type: (e.target.value || undefined) as Filters['operation_type'] })}>
        <option value="">Все типы</option>
        {Object.entries(types).map(([v, label]) => <option key={v} value={v}>{label}</option>)}
      </select></label>
      {invalid && <span role="alert">Конец периода раньше начала</span>}
    </div>
    <div className={s.filters}>
      <Select aria-label="Счёт" options={[{ value: '', label: 'Все счета' }, ...(ac.data ?? []).map(a => ({ value: String(a.id), label: a.name + (a.is_archived ? ' (архив)' : '') }))]}
        onChange={e => update({ account_id: Number(e.target.value) || undefined })} />
      <Select aria-label="Категория" options={[{ value: '', label: 'Все категории' }, ...(cats.data ?? []).map(c => ({ value: String(c.id), label: pathLabel(c, cats.data!) + (c.is_effectively_active ? '' : ' (неактивна)') }))]}
        onChange={e => update({ category_id: Number(e.target.value) || undefined })} />
      <input type="search" aria-label="Поиск операций" placeholder="Поиск…" value={search} onChange={e => { find(e.target.value); go(1); }} />
    </div>
    {term && <small>Поиск по всем страницам выбранного диапазона. Для ускорения укажите даты.</small>}
    <h2>Журнал операций</h2>
    <Status read={read} label="Журнал" />
    {filtered && <div className={s.panel}>
      <OperationsTable rows={visible} selected={selected} toggle={toggle} />
      <footer className={s.footer}>
        <span aria-live="polite">Всего записей: {filtered.total}</span>
        {selected.size > 0 && (
          <button onClick={() => setSelected(new Set())}>
            Снять выделение ({selected.size})
          </button>
        )}
        <nav aria-label="Страницы операций">
          <Select
            aria-label="Записей на странице"
            options={sizes}
            value={size}
            onChange={(e) => {
              setSize(Number(e.target.value));
              go(1);
            }}
          />
          {page > 1 && (
            <button aria-label="Назад" onClick={() => go(page - 1)}>
              ‹
            </button>
          )}
          {pages.map((n, i) => (
            <Fragment key={n}>
              {i > 0 && n - pages[i - 1] > 1 && <span>…</span>}
              <button
                aria-current={page === n ? 'page' : undefined}
                onClick={() => go(n)}
              >
                {n}
              </button>
            </Fragment>
          ))}
          {page < count && (
            <button aria-label="Вперёд" onClick={() => go(page + 1)}>
              ›
            </button>
          )}
        </nav>
      </footer>
    </div>}
  </section>;
}
