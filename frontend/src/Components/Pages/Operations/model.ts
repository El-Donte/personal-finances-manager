import type { OperationRead } from '../../Types/api';
import { title, signed } from '../../Services/finance';
import { dateLabel } from '../../Services/values';
import { collect, type Filters } from '../../Services/operations';

export const types = { income: 'Доход', expense: 'Расход', opening_balance: 'Начальный остаток', transfer_in: 'Входящий перевод', transfer_out: 'Исходящий перевод' };
export function transaction(e: OperationRead) {
  return {
    id: String(e.id), date: e.operation_date, account: e.account_name, amount: signed(e),
    category: e.category_name || types[e.operation_type], description: title(e)
  };
}
export async function journal(filters: Filters, search: string, s: AbortSignal) {
  const query = search.toLowerCase();
  const rows = await collect(filters, s, e => [
    title(e), types[e.operation_type], e.account_name, e.category_name,
    dateLabel(e.operation_date), e.amount, e.amount.replace('.', ','),
    signed(e) < 0n ? '-' + e.amount : e.amount,
  ].join(' ').toLowerCase().includes(query));
  return { total: rows.length, operations: rows };
}
export function pageNumbers(current: number, count: number) {
  const start = Math.max(1, Math.min(current - 1, count - 2));
  return [...new Set([1, start, start + 1, start + 2, count])].filter(
    (page) => page > 0 && page <= count,
  );
}
