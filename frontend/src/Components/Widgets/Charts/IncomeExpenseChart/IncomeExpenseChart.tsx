import { Line } from 'react-chartjs-2';
import type { ChartData } from 'chart.js';

import type { IncomeExpensePoint } from '../../../Types/dashboard';

import { lineChartOptions } from './config';

import '../registerCharts';

interface IncomeExpenseChartProps {
  data: IncomeExpensePoint[];
}

export function IncomeExpenseChart({ data }: IncomeExpenseChartProps) {
  const chartData: ChartData<'line'> = {
    labels: data.map((item) => item.label),

    datasets: [
      {
        label: 'Доходы',
        data: data.map((item) => item.income),

        borderColor: 'rgba(217, 217, 217, 1)',
        backgroundColor: 'rgba(217, 217, 217, 0.15)',

        tension: 0.35,
        fill: true,
        pointRadius: 4,
        pointHoverRadius: 6,
      },
      {
        label: 'Расходы',
        data: data.map((item) => item.expense),

        borderColor: 'rgba(101, 177, 138, 1)',
        backgroundColor: 'rgba(101, 177, 138, 0.15)',

        tension: 0.35,
        fill: true,
        pointRadius: 4,
        pointHoverRadius: 6,
      },
    ],
  };

  if (!data.length) return <p>Нет данных за выбранный период</p>;

  return <Line data={chartData} options={lineChartOptions} />;
}
