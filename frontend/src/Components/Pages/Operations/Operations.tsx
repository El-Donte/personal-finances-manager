import { Actions } from './Actions';
import { useLedger } from '../../Hooks/useFinance';
import { Fragment, useState } from 'react';
import { Select } from '../../UI/Select';
import { transaction } from '../../Services/operations';
import { filterRows, pageNumbers, type Filters } from './model';
import { OperationsTable } from './OperationsTable';
import s from './Styles.module.scss';

const initial = { account: '', category: '', search: '' };
const sizes = [8, 16, 32].map((n) => ({
  value: String(n),
  label: n + ' на странице',
}));

function options(values: string[], label: string) {
  return [
    { value: '', label },
    ...Array.from(new Set(values), (value) => ({ value, label: value })),
  ];
}

export function OperationsPage() {
  const { ledger } = useLedger();
  const [filters, setFilters] = useState<Filters>(initial);
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(8);
  const [selected, setSelected] = useState(new Set<string>());

  function update(change: Partial<Filters>) {
    setFilters((previous) => ({ ...previous, ...change }));
    setPage(1);
  }

  function toggle(id: string) {
    setSelected((previous) => {
      const next = new Set(previous);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  if (!ledger) return null;
  const rows = ledger.entries.map(transaction);
  const id = selected.size === 1 ? [...selected][0] : undefined;
  const filtered = filterRows(rows, filters);
  const count = Math.ceil(filtered.length / size);
  const pages = pageNumbers(page, count);
  const visible = filtered.slice((page - 1) * size, page * size);

  return (
    <section className={s.page}>
      <Actions
        key={id ?? 'new'}
        id={id}
        reset={() => {
          setPage(1);
          setSelected(new Set());
          setFilters(initial);
        }}
      />
      <div className={s.filters}>
        <Select
          aria-label="Счёт"
          value={filters.account}
          options={options(
            rows.map((row) => row.account),
            'Все счета',
          )}
          onChange={(e) => update({ account: e.target.value })}
        />
        <Select
          aria-label="Категория"
          value={filters.category}
          options={options(
            rows.map((row) => row.category),
            'Все категории',
          )}
          onChange={(e) => update({ category: e.target.value })}
        />
        <input
          type="search"
          placeholder="Поиск..."
          aria-label="Поиск операций"
          value={filters.search}
          onChange={(e) => update({ search: e.target.value })}
        />
      </div>
      <h2>Последние операции</h2>
      <div className={s.panel}>
        <OperationsTable rows={visible} selected={selected} toggle={toggle} />
        <footer className={s.footer}>
          <span aria-live="polite">Всего записей: {filtered.length}</span>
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
                setPage(1);
              }}
            />
            {page > 1 && (
              <button aria-label="Назад" onClick={() => setPage(page - 1)}>
                ‹
              </button>
            )}
            {pages.map((n, i) => (
              <Fragment key={n}>
                {i > 0 && n - pages[i - 1] > 1 && <span>…</span>}
                <button
                  aria-current={page === n ? 'page' : undefined}
                  onClick={() => setPage(n)}
                >
                  {n}
                </button>
              </Fragment>
            ))}
            {page < count && (
              <button aria-label="Вперёд" onClick={() => setPage(page + 1)}>
                ›
              </button>
            )}
          </nav>
        </footer>
      </div>
    </section>
  );
}
