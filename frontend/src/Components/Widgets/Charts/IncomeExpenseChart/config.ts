import type { ChartOptions } from 'chart.js';

export const lineChartOptions: ChartOptions<'line'> = {
  responsive: true,
  maintainAspectRatio: false,

  plugins: {
    legend: {
      position: 'top',

      labels: {
        usePointStyle: true,
        padding: 16,

        font: {
          size: 14,
          weight: 'bold',
          family: 'Inter, system-ui, sans-serif',
        },

        color: '#374151',
      },
    },

    tooltip: {
      callbacks: { label: c => c.dataset.label + ' · ' + Number(c.raw).toLocaleString('ru-RU', { style: 'currency', currency: 'RUB' }) },
      mode: 'index',
      intersect: false,

      titleFont: {
        size: 13,
        weight: 'bold',
      },

      bodyFont: {
        size: 13,
      },
    },
  },

  scales: {
    x: {
      grid: {
        display: false,
      },

      ticks: {
        color: '#6B7280',

        font: {
          size: 13,
          family: 'Inter, system-ui, sans-serif',
        },
      },
    },

    y: {
      min: 0,

      ticks: {
        callback: (value) => {
          const num = Number(value);

          if (num === 0) return '0';

          return `${num / 1000} тыс`;
        },

        color: '#6B7280',

        font: {
          size: 13,
          family: 'Inter, system-ui, sans-serif',
        },
      },

      grid: {
        color: 'rgba(0, 0, 0, 0.06)',
      },
    },
  },

  interaction: {
    mode: 'nearest',
    axis: 'x',
    intersect: false,
  },
};
