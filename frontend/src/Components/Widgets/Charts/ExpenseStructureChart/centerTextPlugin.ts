import type { Plugin } from 'chart.js';

export const centerTextPlugin: Plugin<'doughnut'> = {
  id: 'centerText',

  beforeDraw(chart) {
    const { ctx } = chart;
    const meta = chart.getDatasetMeta(0);

    if (!meta || !meta.data[0]) return;

    const { x, y } = meta.data[0];

    const total = (chart.data.datasets[0]?.data ?? []).reduce(
      (sum, value) => sum + Number(value),
      0,
    );

    ctx.save();

    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';

    ctx.font = '500 14px Inter, system-ui, sans-serif';
    ctx.fillStyle = '#6B7280';
    ctx.fillText('Всего', x, y - 14);

    ctx.font = '600 20px Inter, system-ui, sans-serif';
    ctx.fillStyle = '#111827';

    ctx.fillText(total.toLocaleString('ru-RU'), x, y + 12);

    ctx.restore();
  },
};
