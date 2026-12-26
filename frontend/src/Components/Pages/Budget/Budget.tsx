import { useState, useEffect } from 'react';
import { useLedger } from '../../Hooks/useFinance';
import { api, message, today } from '../../Services/api';
type Period = {
  id: number;
  date_from: string;
  date_to: string;
  period_type: string;
};
type Fact = {
  total_actual: string;
  total_planned: string;
  items: {
    category_id: number;
    category_name: string;
    planned_amount: string | null;
    actual_amount: string;
    is_exceeded: boolean;
  }[];
};
const base = 'budgets/periods';
export function BudgetPage() {
  const { ledger } = useLedger();
  const [list, assign] = useState<Period[]>([]);
  const [id, pick] = useState(0);
  const [fact, display] = useState<Fact>();
  const [error, fail] = useState('');
  const [busy, set] = useState(false);
  const [version, bump] = useState(0);
  useEffect(() => {
    let active = true;
    api<Period[]>(base)
      .then(async (rows) => {
        if (!active) return;
        assign(rows);
        const key = id || rows[0]?.id;
        if (key) {
          const data = await api<Fact>(base + '/' + key + '/plan-fact');
          if (active) display(data);
        }
      })
      .catch((e) => {
        if (active) fail(message(e));
      });
    return () => {
      active = false;
    };
  }, [id, version]);
  const key = id || list[0]?.id;
  async function save(values: object, create = false) {
    set(true);
    fail('');
    try {
      if (create) {
        const period = await api<Period>(base, 'POST', values);
        pick(period.id);
        display(undefined);
      } else await api(base + '/' + key + '/plans', 'PUT', values);
      bump((n) => n + 1);
    } catch (e) {
      fail(message(e));
    } finally {
      set(false);
    }
  }
  return (
    <section className="actions">
      <h2>Периоды бюджета</h2>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void save(Object.fromEntries(new FormData(e.currentTarget)), true);
        }}
      >
        <label>
          Период
          <select name="period_type" defaultValue="month">
            <option value="week">Неделя</option>
            <option value="month">Месяц</option>
            <option value="year">Год</option>
          </select>
        </label>
        <label>
          Начало
          <input
            name="date_from"
            type="date"
            required
            defaultValue={today().slice(0, 8) + '01'}
          />
        </label>
        <label>
          Конец
          <input
            name="date_to"
            type="date"
            required
            defaultValue={today(
              new Date(new Date().getFullYear(), new Date().getMonth() + 1, 0),
            )}
          />
        </label>
        <button disabled={busy}>Создать период</button>
      </form>
      {error && <p role="alert">{error}</p>}
      {key && (
        <>
          <label>
            Выбранный период
            <select
              value={key}
              onChange={(e) => {
                display(undefined);
                pick(Number(e.target.value));
                fail('');
              }}
            >
              {list.map((p) => (
                <option value={p.id} key={p.id}>
                  {p.date_from} — {p.date_to} (№{p.id})
                </option>
              ))}
            </select>
          </label>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void save(Object.fromEntries(new FormData(e.currentTarget)));
            }}
          >
            <label>
              Расходы
              <select name="category_id" required>
                <option value="">Выберите категорию</option>
                {ledger?.categories
                  .filter((c) => c.category_type === 'expense')
                  .map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
              </select>
            </label>
            <label>
              Лимит, ₽
              <input
                type="number"
                name="planned_amount"
                min=".01"
                step=".01"
                required
              />
            </label>
            <button disabled={busy}>Сохранить лимит</button>
          </form>
          {fact && (
            <div>
              <h3>
                План {fact.total_planned} ₽ · Факт {fact.total_actual} ₽
              </h3>
              {fact.items.map((i) => (
                <p key={i.category_id}>
                  {i.category_name} · {i.actual_amount} ₽ /{' '}
                  {i.planned_amount ?? 'без лимита'}{' '}
                  {i.is_exceeded ? ' · Превышение' : ''}
                </p>
              ))}
            </div>
          )}
        </>
      )}
    </section>
  );
}
