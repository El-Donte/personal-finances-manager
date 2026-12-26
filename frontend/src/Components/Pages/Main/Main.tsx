import { useOutletContext } from 'react-router-dom';
import styles from './Styles.module.scss';
import { ChartCard } from '../../Widgets/Charts/ChartCard';
import {
  IncomeExpenseChart,
  ExpenseStructureChart,
} from '../../Widgets/Charts';
import { FinancialSummary } from '../../Widgets/FinancialSummary/FinancialSummary';
import { RecentOperations } from '../../Widgets/RecentOperations/RecentOperations';
import { Notifications } from '../../Widgets/Notifications/Notifications';
import type { useDashboard } from '../../Hooks/useFinance';
function MainPageComponent() {
  const { data, loading, error } =
    useOutletContext<ReturnType<typeof useDashboard>>();
  if (loading) return <p role="status">Загрузка...</p>;
  if (error || !data) return <p role="alert">{error ?? 'Нет данных'}</p>;
  return (
    <div className={styles.mainPage}>
      <FinancialSummary data={data.summary} />
      <div className={styles.chartContainer}>
        <ChartCard title="Доходы и расходы за месяц">
          <IncomeExpenseChart data={data.incomeExpense} />
        </ChartCard>
        <ChartCard title="Структура расходов">
          <ExpenseStructureChart data={data.expenseStructure} />
        </ChartCard>
      </div>
      <div className={styles.tablesContainer}>
        <RecentOperations data={data.operations} />
        <Notifications data={data.notifications} />
      </div>
    </div>
  );
}
export const MainPage = MainPageComponent;
