import { Bar } from 'react-chartjs-2';
import type { ChartData, ChartOptions, Plugin, BarElement } from 'chart.js';
import type { Metric, MonthlyPoint } from '../../../Types/dashboard';
import '../registerCharts';
import { metricLabels } from './config';
const options: ChartOptions<'bar'> = {
  responsive: true,
  maintainAspectRatio: false,
  plugins: {
    legend: { display: false },
    tooltip: {
      callbacks: {
        label: (c) =>
          `${c.dataset.label}: ${Number(c.raw).toLocaleString('ru-RU', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} ₽`,
      },
    },
  },
  scales: {
    x: { grid: { display: false }, ticks: { color: '#374151' } },
    y: {
      beginAtZero: true,

      grid: { color: 'rgba(0,0,0,0.08)' },
      ticks: {
        callback: (v) => (Number(v) === 0 ? '0' : `${Number(v) / 1000} тыс.`),
      },
    },
  },
};
const tracks: Plugin<'bar'> = {
  id: 'monthlyTracks',
  beforeDatasetsDraw(chart) {
    const { ctx, chartArea } = chart;
    ctx.save();
    ctx.fillStyle = 'rgba(101, 177, 138, 0.10)';
    for (const element of chart.getDatasetMeta(0).data) {
      const { x, width } = (element as BarElement).getProps(
        ['x', 'width'],
        true,
      );
      if (x == null) continue;
      ctx.fillRect(
        x - width / 2,
        chartArea.top,
        width,
        chartArea.bottom - chartArea.top,
      );
    }
    ctx.restore();
  },
};
export function MonthlyBarChart({
  data,
  metric,
}: {
  data: MonthlyPoint[];
  metric: Metric;
}) {
  const chartData: ChartData<'bar'> = {
    labels: data.map((item) => item.label),
    datasets: [
      {
        label: metricLabels[metric],
        data: data.map((item) => item[metric]),
        backgroundColor: '#429D59',
        borderRadius: 7,
        borderSkipped: 'bottom',
        maxBarThickness: 65,
        grouped: true,
      },
    ],
  };
  if (!data.length) return <p>Нет данных за выбранный период</p>;
  return <Bar data={chartData} options={options} plugins={[tracks]} />;
}
