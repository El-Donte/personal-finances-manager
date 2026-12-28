import { api, list, remove } from './api.ts';
import * as v from './validate.ts';
import type { TransferCreate } from '../Types/api.ts';
export const transfers = (s: AbortSignal) => api('transfers', list(v.isTransferRead), s);
export const transfer = (id: number, s: AbortSignal) => api('transfers/' + id, v.isTransferRead, s);
export function saveTransfer(body: TransferCreate, id?: number) {
  if (body.source_account_id === body.target_account_id) throw Error('Выберите два разных счёта');
  return api(id ? 'transfers/' + id : 'transfers', v.isTransferRead, undefined, id ? 'PATCH' : 'POST', body);
}
export const deleteTransfer = (id: number) => remove('transfers/' + id);
