import { useState } from 'react';
import styles from './Styles.module.scss';
import { Select } from '../../UI/Select';
import { ChartCard } from '../../Widgets/Charts/ChartCard';
import { ExpenseStructureChart } from '../../Widgets/Charts';
import { MonthlyBarChart } from '../../Widgets/Charts/MonthlyBarChart/MonthlyBarChart';
import { metricLabels } from '../../Widgets/Charts/MonthlyBarChart/config';
import type { Metric, Period } from '../../Types/dashboard';
import { useAnalytics } from '../../Hooks/useFinance';
const periods: { value: Period; label: string }[] = [
  { value: '1', label: 'За месяц' },
  { value: '3', label: 'За 3 месяца' },
  { value: '6', label: 'За 6 месяцев' },
  { value: '12', label: 'За год' },
];
const metrics: Metric[] = ['income', 'expense', 'balance'];
const titles: Record<Metric, string> = {
  income: 'Динамика доходов по месяцам',
  expense: 'Динамика расходов по месяцам',
  balance: 'Динамика общего баланса',
};
function AnaliticsPageComponent() {
  const [metric, setMetric] = useState<Metric>('expense');
  const [period, setPeriod] = useState<Period>('3');
  const { data, loading, error } = useAnalytics(period);
  return (
    <div className={styles.analyticsPage}>
      <div className={styles.toolbar}>
        <div
          className={styles.metrics}
          role="group"
          aria-label="Финансовый показатель"
        >
          {metrics.map((item) => (
            <button
              type="button"
              key={item}
              aria-pressed={metric === item}
              className={`${styles.metric} ${metric === item ? styles.active : ''}`}
              onClick={() => setMetric(item)}
            >
              {metricLabels[item]}
            </button>
          ))}
        </div>
        <Select
          options={periods}
          value={period}
          aria-label="Период аналитики"
          onChange={(event) => {
            const next = periods.find(
              (item) => item.value === event.target.value,
            );
            if (next) setPeriod(next.value);
          }}
        />
      </div>
      {loading && <p role="status">Загрузка...</p>}
      {error && <p role="alert">{error}</p>}
      {data && (
        <div className={styles.charts}>
          <ChartCard title={titles[metric]}>
            <MonthlyBarChart data={data.monthly} metric={metric} />
          </ChartCard>
          <ChartCard title="Структура расходов">
            <ExpenseStructureChart data={data.expenseStructure} />
          </ChartCard>
        </div>
      )}
    </div>
  );
}
export const AnaliticsPage = AnaliticsPageComponent;
