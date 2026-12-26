import type { Transaction } from '../../Types/transaction';
export type { Transaction } from '../../Types/transaction';

export interface Filters {
  account: string;
  category: string;
  search: string;
}

export function filterRows(rows: Transaction[], filters: Filters) {
  const query = filters.search.trim().toLowerCase();
  return rows.filter(
    (row) =>
      (!filters.account || row.account === filters.account) &&
      (!filters.category || row.category === filters.category) &&
      [
        row.description,
        row.account,
        row.category,
        formatDate(row.date),
        String(row.amount),
      ].some((value) => value.toLowerCase().includes(query)),
  );
}

export function formatDate(date: string) {
  return date.split('-').reverse().join('.');
}

export function pageNumbers(current: number, count: number) {
  const start = Math.max(1, Math.min(current - 1, count - 2));
  return [...new Set([1, start, start + 1, start + 2, count])].filter(
    (page) => page > 0 && page <= count,
  );
}
