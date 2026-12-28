import { api, query, remove } from './api.ts';
import * as v from './validate.ts';
import type { OperationCreate, OperationUpdate, OperationRead, OperationType } from '../Types/api.ts';
import { amount, cents } from './values.ts';

export type Filters = { date_from?: string; date_to?: string; account_id?: number; category_id?: number; operation_type?: OperationType; };
export const operations = (filters: Filters, limit: number, offset: number, s?: AbortSignal) =>
  api('operations' + query({ ...filters, limit, offset }), v.isOperationListResponse, s);
export const operation = (id: number, s: AbortSignal) => api('operations/' + id, v.isOperationRead, s);
export const createOperation = (data: OperationCreate) => api('operations', v.isOperationCreateResponse, undefined, 'POST', data);
export const editOperation = (id: number, data: OperationUpdate) => api('operations/' + id, v.isOperationRead, undefined, 'PATCH', data);
export const deleteOperation = (id: number) => remove('operations/' + id);
export async function evaluate(raw: string, s: AbortSignal) {
  const expression = raw.replaceAll('×', '*').replaceAll('÷', '/').replaceAll('−', '-').replaceAll(',', '.');
  const result = await api('operations/evaluate-amount', v.isEvaluateAmount, s, 'POST', { expression });
  return amount(result.amount);
}
export async function collect(filters: Filters, s?: AbortSignal, match = (e: OperationRead) => !!e) {
  const rows: OperationRead[] = [];
  const ids = new Set<number>();
  let total: number | undefined;
  let offset = 0;
  for (; ;) {
    const page = await operations(filters, 200, offset, s);
    if (page.offset !== offset || (!page.operations.length && offset < page.total))
      throw Error('Неполная история. Обновите данные.');
    total ??= page.total;
    for (const entry of page.operations) {
      if (page.total !== total || ids.has(entry.id))
        throw Error('Журнал изменился во время загрузки. Обновите данные.');
      ids.add(entry.id);
      if (match(entry)) rows.push(entry);
    }
    if (page.total !== total || ids.size > total) throw Error('Изменилось число операций. Повторите загрузку.');
    offset += page.operations.length;
    if (offset >= page.total) return rows;
  }
}
export function duplicateKey(row: Pick<OperationRead, 'operation_type' | 'operation_date' | 'account_id'> & { amount: string | number; }) {
  return [row.account_id, row.operation_type, row.operation_date, cents(String(row.amount))].join(':');
}
export async function matches(body: OperationCreate, id?: number, signal?: AbortSignal) {
  const { account_id, operation_date, operation_type } = body;
  return collect({ account_id, operation_type, date_from: operation_date, date_to: operation_date }, signal,
    e => e.id !== id && duplicateKey(e) === duplicateKey(body));
}
