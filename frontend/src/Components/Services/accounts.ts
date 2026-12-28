import { api, list, query } from './api.ts';
import * as v from './validate.ts';
import type { AccountCreate, AccountUpdate, ReconciliationCreate } from '../Types/api.ts';

export const accounts = (as_of_date: string, s: AbortSignal, is_archived?: boolean) =>
  api('accounts' + query({ as_of_date, is_archived }), list(v.isAccountRead), s);
export const account = (id: number, s: AbortSignal) => api('accounts/' + id, v.isAccountRead, s);
export const balance = (id: number, as_of_date: string, s: AbortSignal) =>
  api('accounts/' + id + '/balance' + query({ as_of_date }), v.isAccountBalanceRead, s);
export const createAccount = (body: AccountCreate) => api('accounts', v.isAccountRead, undefined, 'POST', body);
export const editAccount = (id: number, body: AccountUpdate) => api('accounts/' + id, v.isAccountRead, undefined, 'PATCH', body);
export const archive = (id: number) => api('accounts/' + id + '/archive', v.isAccountRead, undefined, 'POST');
export const checks = (s: AbortSignal, id?: number, offset = 0) =>
  api((id ? 'accounts/' + id + '/' : '') + 'reconciliations' + query({ limit: 10, offset }), v.isReconciliationListResponse, s);
export const reconcile = (body: ReconciliationCreate) => api('reconciliations', v.isReconciliationRead, undefined, 'POST', body);
