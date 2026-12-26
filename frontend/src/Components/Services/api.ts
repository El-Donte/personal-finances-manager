export async function api<T = unknown>(
  path: string,
  method = 'GET',
  body?: unknown,
  signal?: AbortSignal,
): Promise<T> {
  const response = await fetch('/api/v1/' + path, {
    method,
    signal,
    headers: body ? { 'Content-Type': 'application/json' } : {},
    body: JSON.stringify(body),
  });
  if (response.status === 204) return undefined as T;
  const data = await response.json().catch(() => null);
  if (!response.ok || !data)
    throw Error(
      data?.error?.details
        ?.map((d: { message: string }) => d.message)
        .join(', ') ||
        data?.error?.message ||
        'API недоступен. Проверьте Docker и миграции (' + response.status + ')',
    );
  return data;
}
export function message(e: unknown) {
  return e instanceof Error ? e.message : 'Не удалось выполнить запрос';
}
export function today(d = new Date()) {
  return [
    d.getFullYear(),
    String(d.getMonth() + 1).padStart(2, '0'),
    String(d.getDate()).padStart(2, '0'),
  ].join('-');
}
export type Account = {
  id: number;
  name: string;
  account_type: 'bank_card' | 'cash' | 'savings';
  balance: string;
  is_archived: boolean;
};
export type Category = {
  id: number;
  name: string;
  category_type: 'income' | 'expense';
  is_effectively_active: boolean;
};
export type Entry = {
  id: number;
  amount: string;
  operation_type:
    'income' | 'expense' | 'opening_balance' | 'transfer_in' | 'transfer_out';
  operation_date: string;
  account_id: number;
  account_name: string;
  category_id: number | null;
  category_name: string | null;
  comment: string | null;
  transfer_id: number | null;
};
export type Check = {
  id: number;
  account_name: string;
  status: string;
  difference: string;
  reconciliation_date: string;
};
export async function load(signal?: AbortSignal) {
  const [accounts, categories, checks, entries] = await Promise.all([
    api<Account[]>('accounts?as_of_date=' + today(), 'GET', undefined, signal),
    api<Category[]>('categories?only_active=true', 'GET', undefined, signal),
    api<{ reconciliations: Check[] }>(
      'reconciliations?limit=10',
      'GET',
      undefined,
      signal,
    ),
    history(signal),
  ]);
  return {
    accounts,
    categories: categories.filter((c) => c.is_effectively_active),
    checks: checks.reconciliations,
    entries,
  };
}
export async function history(signal?: AbortSignal) {
  const rows: Entry[] = [];
  for (;;) {
    const page = await api<{ total: number; operations: Entry[] }>(
      'operations?limit=200&offset=' + rows.length,
      'GET',
      undefined,
      signal,
    );
    rows.push(...page.operations);
    if (!page.operations.length || rows.length >= page.total)
      return rows.sort(
        (a, b) =>
          b.operation_date.localeCompare(a.operation_date) || b.id - a.id,
      );
  }
}
export type Ledger = Awaited<ReturnType<typeof load>>;
export const signed = (e: Entry) =>
  Number(e.amount) *
  (['expense', 'transfer_out'].includes(e.operation_type) ? -1 : 1);
export const title = (e: Entry) =>
  e.comment ||
  e.category_name ||
  (e.transfer_id ? 'Перевод' : 'Начальный остаток');
