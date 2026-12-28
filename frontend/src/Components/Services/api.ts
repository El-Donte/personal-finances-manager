import { isErrorResponse } from './validate.ts';

type Guard<T> = (data: unknown) => data is T;
export const list = <T>(guard: Guard<T>) => (value: unknown): value is T[] =>
  Array.isArray(value) && value.every(guard);
export function query(params: Record<string, string | number | boolean | undefined>) {
  const result = new URLSearchParams();
  for (const [key, value] of Object.entries(params))
    if (value !== undefined && value !== '') result.set(key, String(value));
  return result.size ? '?' + result : '';
}
export const message = (e: unknown) => e instanceof Error ? e.message : 'Не удалось выполнить запрос';
export class Unconfirmed extends Error { }
export async function api<T>(path: string, guard: Guard<T>, signal?: AbortSignal, method = 'GET', body?: unknown): Promise<T> {
  const timeout = AbortSignal.timeout(20000);
  const write = method !== 'GET' && path !== 'operations/evaluate-amount';
  let rejected = false;
  try {
    const response = await fetch(path === '/health' ? path : '/api/v1/' + path, {
      method, signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
      headers: body === undefined ? {} : { 'Content-Type': 'application/json' },
      body: JSON.stringify(body)
    });
    rejected = response.status >= 400 && response.status < 500 && response.status !== 408;
    const data: unknown = response.status === 204 ? undefined : await response.json().catch(() => null);
    if (!response.ok) {
      if (isErrorResponse(data) && response.status < 500)
        throw Error(data.error.details?.map(d => d.message).join(' · ') || data.error.message);
      throw Error('Сервис недоступен (' + response.status + '). Проверьте подключение.');
    }
    if (!guard(data)) throw Error('Неожиданный формат ответа сервера. Проверьте версию API.');
    return data;
  } catch (e) {
    if (write && !rejected) throw new Unconfirmed('Результат не подтверждён. Проверьте данные перед повтором.', { cause: e });
    if (timeout.aborted || e instanceof TypeError) throw Error('Нет ответа сервера. Проверьте подключение.', { cause: e });
    throw e;
  }
}
export const remove = (path: string) => api(path, (x): x is undefined => x === undefined, undefined, 'DELETE');
export const health = (signal: AbortSignal) => api('/health', (x): x is Record<string, string> =>
  !!x && typeof x === 'object' && !Array.isArray(x) && Object.values(x).every(v => typeof v === 'string'), signal);
