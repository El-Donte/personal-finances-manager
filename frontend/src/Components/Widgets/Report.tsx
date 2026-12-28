import { useState } from 'react';
import { useLedger, useRead } from '../Hooks/useFinance';
import { report, startOfPeriod } from '../Services/finance';
import { rub } from '../Services/values';
import type { Metric } from '../Types/dashboard';
import { Status } from '../UI/Status';
import { Select } from '../UI/Select';
import { FinancialSummary } from './FinancialSummary/FinancialSummary';
import { ChartCard } from './Charts/ChartCard';
import { IncomeExpenseChart, ExpenseStructureChart } from './Charts';
import { MonthlyBarChart } from './Charts/MonthlyBarChart/MonthlyBarChart';
import { metricLabels } from './Charts/MonthlyBarChart/config';
import styles from '../Pages/Analitics/Styles.module.scss';

export function Report({ home = false }: { home?: boolean; }) {
  const { day, ac } = useLedger();
  const [period, choose] = useState(home ? '1' : '3');
  const [start, setStart] = useState(startOfPeriod(day, 1));
  const [end, setEnd] = useState(day);
  const [ids, setIds] = useState<number[]>([]);
  const [metric, setMetric] = useState<Metric>('expense');
  const from = period === 'custom' ? start : startOfPeriod(day, Number(period));
  const to = period === 'custom' ? end : day;
  const valid = from && to && from <= to && to.length === 10;
  const reuse = to === day && ac.data?.every(a => a.balance_as_of === to) ? ac.data : undefined;
  const read = useRead(valid && !(to === day && ac.loading) ? JSON.stringify([from, to, ids]) : null,
    s => report(from, to, ids, s, reuse), 100);
  const data = read.data;
  const metrics: Metric[] = ['income', 'expense', 'balance'];
  return <>
    <div className="controls">
      <Select aria-label="Период" value={period} onChange={e => choose(e.target.value)}
        options={[{ value: '1', label: 'Этот месяц' }, { value: '3', label: '3 месяца' }, { value: '6', label: '6 месяцев' }, { value: '12', label: '12 месяцев' }, { value: 'custom', label: 'Свои даты' }]} />
      {period === 'custom' && <>
        <label>С<input type="date" value={start} onChange={e => setStart(e.target.value)} /></label>
        <label>По<input type="date" value={end} onChange={e => setEnd(e.target.value)} /></label>
      </>}
      {!valid && <span role="alert">Укажите начало и конец периода по порядку</span>}
      {!home && <details><summary>Счета · {ids.length || 'все'}</summary>
        <Status read={ac} label="Счета" />
        {ac.data?.map(a => <label key={a.id}><input type="checkbox" checked={ids.includes(a.id)}
          onChange={e => setIds(e.target.checked ? [...ids, a.id] : ids.filter(id => id !== a.id))} />
          {a.name}{a.is_archived ? ' (архив)' : ''}</label>)}
      </details>}
    </div>
    {to === day && ac.loading && <p role="status">Загрузка показателей…</p>}
    <Status read={read} label="Показатели" />
    {data && <>
      <FinancialSummary data={data} />
      {!data.income && !data.expense && <p>Нет доходов и расходов за выбранный период</p>}
      {!home && <div className={styles.metrics}>{metrics.map(m =>
        <button key={m} className={styles.metric + ' ' + (metric === m ? styles.active : '')} aria-pressed={metric === m}
          onClick={() => setMetric(m)}>{metricLabels[m]}</button>)}</div>}
      <div className={styles.charts}>
        {home ? <ChartCard title="Доходы и расходы"><IncomeExpenseChart data={data.series} /></ChartCard> :
          <ChartCard title={'Динамика · ' + metricLabels[metric]}><MonthlyBarChart data={data.series} metric={metric} /></ChartCard>}
        <ChartCard title="Структура расходов"><ExpenseStructureChart data={data.expenses} /></ChartCard>
        {!home && <>
          <ChartCard title="Доходы и расходы"><IncomeExpenseChart data={data.series} /></ChartCard>
          <ChartCard title="Структура доходов"><ExpenseStructureChart data={data.incomes} /></ChartCard>
        </>}
      </div>
      {!home && <div className={styles.charts}>{[data.expenses, data.incomes].map((items, i) =>
        <section className="sheet" key={i}><h3>{i ? 'Доходы' : 'Расходы'} по категориям</h3>
          {!items.length && 'Нет операций'}
          {items.map(item => <p className="row" key={item.id}>{item.category} <b>{rub(item.value)} · {item.share === null ? '—' : item.share.toLocaleString('ru-RU') + '%'}</b></p>)}
        </section>)}</div>}
    </>}
  </>;
}
