import { rub } from '../../../Services/values';
import { Doughnut } from 'react-chartjs-2';
import type { ChartData } from 'chart.js';

import type { ExpenseCategory } from '../../../Types/dashboard';

import { doughnutOptions, expenseColors } from './config';

import { centerTextPlugin } from './centerTextPlugin';

import '../registerCharts';

interface ExpenseStructureChartProps {
  data: ExpenseCategory[];
}

export function ExpenseStructureChart({ data }: ExpenseStructureChartProps) {
  const chartData: ChartData<'doughnut'> = {
    labels: data.map((item) => item.category),

    datasets: [
      {
        label: rub(data.reduce((sum, d) => sum + d.value, 0n)),
        data: data.map((item) => item.amount),

        backgroundColor: data.map(
          (_, index) => expenseColors[index % expenseColors.length],
        ),

        borderWidth: 0,
        hoverOffset: 6,
      },
    ],
  };

  if (!data.length) return <p>Нет данных за выбранный период</p>;

  return (
    <Doughnut
      data={chartData}
      options={doughnutOptions}
      plugins={[centerTextPlugin]}
    />
  );
}
