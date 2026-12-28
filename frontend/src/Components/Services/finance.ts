import { collect } from './operations.ts';
import { accounts } from './accounts.ts';
import { cents, today } from './values.ts';
import type { OperationRead, CategoryType, AccountRead } from '../Types/api.ts';

export function signed(e: OperationRead) {
  return cents(e.amount) * (['expense', 'transfer_out'].includes(e.operation_type) ? -1n : 1n);
}
export const title = (e: OperationRead) => e.comment || e.category_name || (e.transfer_id ? 'Перевод' : 'Начальный остаток');
export function startOfPeriod(day: string, months: number) {
  const date = new Date(day + 'T12:00');
  date.setMonth(date.getMonth() - months + 1, 1);
  return today(date);
}
const chart = (n: bigint) => Number(n) / 100;
export function aggregate(rows: OperationRead[], from: string, to: string, endBalance: bigint) {
  const groups = { income: new Map<number, { category: string; value: bigint; }>(), expense: new Map<number, { category: string; value: bigint; }>() };
  const totals = { income: 0n, expense: 0n };
  const daily = from.slice(0, 7) === to.slice(0, 7);
  const points = new Map<string, { income: bigint; expense: bigint; change: bigint; }>();
  const cursor = new Date(from + 'T00:00Z');
  if (!daily) cursor.setUTCDate(1);
  while (cursor.toISOString().slice(0, 10) <= to) {
    points.set(cursor.toISOString().slice(0, daily ? 10 : 7), { income: 0n, expense: 0n, change: 0n });
    if (daily) cursor.setUTCDate(cursor.getUTCDate() + 1);
    else cursor.setUTCMonth(cursor.getUTCMonth() + 1);
    if (cursor.getUTCFullYear() > 9999) break;
  }
  for (const e of rows) {
    if (e.operation_date < from || e.operation_date > to) continue;
    const point = points.get(e.operation_date.slice(0, daily ? 10 : 7))!;
    point.change += signed(e);
    const type = e.operation_type;
    if (type !== 'income' && type !== 'expense') continue;
    const value = cents(e.amount);
    point[type] += value;
    totals[type] += value;
    const id = e.category_id ?? 0;
    const item = groups[type].get(id) ?? { category: e.category_name || 'Без категории', value: 0n };
    item.value += value;
    groups[type].set(id, item);
  }
  function structure(type: CategoryType) {
    const total = totals[type];
    return [...groups[type]].map(([id, item]) => ({
      ...item, id, amount: chart(item.value),
      share: total ? Number((item.value * 10000n + total / 2n) / total) / 100 : null
    }));
  }
  let balance = endBalance;
  const series = [...points].reverse().map(([key, p]) => {
    const point = { label: key.split('-').reverse().join('.'), income: chart(p.income), expense: chart(p.expense), balance: chart(balance) };
    balance -= p.change;
    return point;
  }).reverse();
  return { ...totals, net: totals.income - totals.expense, balance: endBalance, series, incomes: structure('income'), expenses: structure('expense') };
}
// Adapter for reports until the server supplies aggregates.
export async function report(from: string, to: string, ids: number[], signal: AbortSignal, known?: AccountRead[]) {
  const [entries, balances] = await Promise.all([
    collect({ date_from: from, date_to: to, account_id: ids.length === 1 ? ids[0] : undefined }, signal, e => !ids.length || ids.includes(e.account_id)),
    known ?? accounts(to, signal)
  ]);
  const selected = balances.filter(a => !ids.length || ids.includes(a.id));
  return aggregate(entries, from, to, selected.reduce((sum, a) => sum + cents(a.balance), 0n));
}
