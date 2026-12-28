import type { ChartOptions } from 'chart.js';

export const expenseColors = [
  '#8ED38E',
  '#F4797B',
  '#FFD562',
  '#60A5FA',
  '#A78BFA',
  '#FB923C',
  '#2DD4BF',
  '#9CA3AF',
];

export const doughnutOptions: ChartOptions<'doughnut'> = {
  responsive: true,
  maintainAspectRatio: false,
  cutout: '72%',

  plugins: {
    legend: {
      position: 'bottom',
      maxHeight: 65,

      labels: {
        usePointStyle: true,
        pointStyle: 'circle',
        padding: 9,
        boxWidth: 10,
        boxHeight: 10,

        generateLabels: (chart) => {
          const chartLabels = chart.data.labels ?? [];

          return chartLabels.map((label, i) => {
            const meta = chart.getDatasetMeta(0);

            // В Chart.js 4.6.3 getStyle принимает два аргумента:
            // индекс элемента и active.
            const style = meta.controller.getStyle(i, false);

            return {
              text: '  ' + String(label),
              fillStyle: style.backgroundColor,
              strokeStyle: style.borderColor,
              lineWidth: style.borderWidth,
              hidden: !chart.getDataVisibility(i),
              index: i,
              pointStyle: 'circle' as const,
            };
          });
        },

        font: {
          size: 14,
          weight: 'bold',
          family: 'Inter, system-ui, sans-serif',
        },

        color: '#374151',
      },
    },

    tooltip: {
      callbacks: {
        label: (context) => {
          const label = context.label || '';
          const value = Number(context.raw || 0);

          return `${label}: ${value.toLocaleString('ru-RU', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} ₽`;
        },
      },

      titleFont: {
        size: 13,
        weight: 'bold',
      },

      bodyFont: {
        size: 13,
      },
    },
  },
};
