import { useState } from 'react';
import { useAction, useLedger, useRead } from '../../Hooks/useFinance';
import * as service from '../../Services/budgets';
import { amount, dateLabel, rub } from '../../Services/values';
import { pathLabel } from '../../Services/categories';
import { Status } from '../../UI/Status';
import type { PeriodType } from '../../Types/api';

const names = { week: 'Неделя', month: 'Месяц', year: 'Год' };
export function BudgetPage() {
  const { day } = useLedger();
  const [type, change] = useState<PeriodType>('month');
  const [id, pick] = useState(0);
  const list = useRead('periods', service.periods);
  const action = useAction();
  const { from, to } = service.bounds(type, day);
  const key = id || list.data?.[0]?.id;
  return <section className="stack">
    <h2>Периоды бюджета</h2>
    <form className="sheet controls" onSubmit={e => {
      e.preventDefault();
      const fields = new FormData(e.currentTarget);
      void action.run(async () => {
        const date_from = String(fields.get('from')), date_to = String(fields.get('to'));
        const body = { period_type: type, date_from, date_to };
        service.validatePeriod(body, list.data ?? []);
        const row = await service.createPeriod(body);
        pick(row.id);
        list.retry();
      });
    }}>
      <label>Период<select value={type} onChange={e => change(e.target.value as PeriodType)}>
        {Object.entries(names).map(([v, label]) => <option key={v} value={v}>{label}</option>)}
      </select></label>
      <label>С<input key={type + day} type="date" name="from" defaultValue={from} required /></label>
      <label>По<input key={type + day} type="date" name="to" defaultValue={to} required /></label>
      <button disabled={action.busy || !list.data}>Создать период</button>
      {action.error && <p role="alert">{action.error}</p>}
    </form>
    <Status read={list} label="Периоды" />
    {list.data?.length === 0 && 'Создайте первый бюджет'}
    {key && list.data && <>
      <div className="controls"><label>Выбранный бюджет<select value={key} onChange={e => pick(Number(e.target.value))}>
        {list.data.map(p => <option key={p.id} value={p.id}>{names[p.period_type]} · {dateLabel(p.date_from)} — {dateLabel(p.date_to)}</option>)}
      </select></label></div>
      <Limits key={key} id={key} />
    </>}
  </section>;
}
function Limits({ id }: { id: number; }) {
  const { cats } = useLedger();
  const plans = useRead(String(id), s => service.plans(id, s));
  const report = useRead(String(id), s => service.fact(id, s));
  const action = useAction();
  const fact = report.data;
  const [chosen, select] = useState('');
  const existing = plans.data?.find(p => p.category_id === Number(chosen));
  function refresh() { plans.retry(); report.retry(); }
  return <>
    <Status read={cats} label="Категории" />
    <Status read={plans} label="Лимиты" />
    {cats.data && !cats.data.some(c => c.category_type === 'expense' && c.is_effectively_active) &&
      <p>Для нового лимита создайте расходную категорию в разделе «Операции».</p>}
    <form className="controls sheet" onSubmit={e => {
      e.preventDefault();
      const raw = String(new FormData(e.currentTarget).get('limit'));
      void action.run(async () => {
        await service.savePlan(id, { category_id: Number(chosen), planned_amount: amount(raw) });
        refresh();
      });
    }}>
      <label>Расходы<select required value={chosen} onChange={e => select(e.target.value)}>
        <option value="">Выберите категорию</option>
        {cats.data?.filter(c => c.is_effectively_active && c.category_type === 'expense').map(c =>
          <option value={c.id} key={c.id}>{pathLabel(c, cats.data!)}</option>)}
      </select></label>
      <label>Лимит, ₽<input key={chosen + existing?.planned_amount} name="limit" inputMode="decimal" defaultValue={existing?.planned_amount} required /></label>
      <button disabled={action.busy || !plans.data || !cats.data}>Сохранить лимит</button>
      {action.error && <p role="alert">{action.error}</p>}
    </form>
    {plans.data?.map(p => <div key={p.id} className="controls">
      {p.category_name} · {rub(p.planned_amount)}
      <button disabled={action.busy} onClick={() => void action.run(async () => {
        if (!confirm('Удалить лимит «' + p.category_name + '»?')) return;
        await service.deletePlan(id, p.category_id);
        refresh();
      })}>Удалить лимит</button>
    </div>)}
    <Status read={report} label="План и факт" />
    {fact && <section className="sheet">
      <h3>План {rub(fact.total_planned)} · Факт {rub(fact.total_actual)}</h3>
      {!fact.items.length && 'Нет расходов и лимитов'}
      {fact.items.map(i => <div className="row" key={i.category_id}>
        <strong>{i.category_name}</strong>
        {i.planned_amount === null ? 'Без лимита' : 'Лимит ' + rub(i.planned_amount)}
        <span>Факт {rub(i.actual_amount)}</span>
        {i.planned_amount !== null && <span>Остаток {rub(service.remaining(i.planned_amount, i.actual_amount))}</span>}
        {i.is_exceeded && <b className="excess">Превышение {rub(i.exceeded_amount)}</b>}
      </div>)}
    </section>}
  </>;
}
