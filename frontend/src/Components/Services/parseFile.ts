import type { AccountRead, CategoryRead, OperationCreate } from '../Types/api.ts';
import { amount, validDate } from './values.ts';
import { collect, createOperation, duplicateKey } from './operations.ts';
import { message, Unconfirmed } from './api.ts';

export const fields = ['Дата', 'Тип', 'Сумма', 'Счёт', 'Категория', 'Комментарий'];
const normalize = (s: string) => s.trim().toLowerCase().replaceAll('ё', 'е');
export async function parseFile(file: File) {
  if (!/\.csv$/i.test(file.name)) throw Error('Выберите файл CSV');
  if (file.size > 5000000) throw Error('Размер файла превышает 5 МБ');
  const { default: csv } = await import('papaparse');
  let text: string;
  try { text = new TextDecoder('utf-8', { fatal: true }).decode(await file.arrayBuffer()); }
  catch (e) { throw Error('Не удалось прочитать файл. Сохраните CSV в кодировке UTF-8.', { cause: e }); }
  const parsed = csv.parse<string[]>(text, { skipEmptyLines: 'greedy', delimitersToGuess: [';', ','] });
  const [header, ...rows] = parsed.data;
  if (!header || !rows.length || rows.length > 10000) throw Error('Нужны заголовки и от 1 до 10 000 строк');
  if (parsed.errors.some(e => e.row === undefined || e.row === 0)) throw Error('Проверьте разделители и заголовки CSV');
  const bad = new Set(parsed.errors.map(e => e.row));
  const mapping = fields.map(f => header.findIndex(h => normalize(h) === normalize(f) || (f === 'Комментарий' && normalize(h) === 'описание')));
  return { header, rows, mapping, bad, name: file.name };
}
export type Csv = Awaited<ReturnType<typeof parseFile>>;
type State = 'Готово' | 'Ошибка' | 'Дубль' | 'Добавлено' | 'Не подтверждено';
export type Result = { index: number; body?: OperationCreate; state: State; reason: string; };
export function validateRows(file: Csv, map: number[], accounts: AccountRead[], categories: CategoryRead[]): Result[] {
  const selected = map.filter(i => i >= 0);
  if (map.slice(0, 5).includes(-1) || new Set(selected).size !== selected.length)
    throw Error('Сопоставьте обязательные поля с разными столбцами');
  return file.rows.map((row, index) => {
    try {
      if (file.bad.has(index + 1) || row.length !== file.header.length) throw Error('Проверьте кавычки и количество полей');
      const [date, type, raw, account, category, comment] = map.map(i => row[i]?.trim() ?? '');
      const operation_date = date.replace(/^(\d\d)\.(\d\d)\.(\d{4})$/, '$3-$2-$1');
      if (!validDate(operation_date)) throw Error('Неверная дата');
      const operation_type = ['income', 'доход'].includes(normalize(type)) ? 'income' : ['expense', 'расход'].includes(normalize(type)) ? 'expense' : null;
      if (!operation_type) throw Error('Укажите доход или расход');
      const a = accounts.filter(x => !x.is_archived && normalize(x.name) === normalize(account));
      const c = categories.filter(x => x.is_effectively_active && x.category_type === operation_type && normalize(x.name) === normalize(category));
      if (a.length !== 1) throw Error('Счёт не найден, архивный или неоднозначный');
      if (c.length !== 1) throw Error('Проверьте название, доступность и тип категории');
      if (comment.length > 2000) throw Error('Комментарий длиннее 2000 символов');
      const body: OperationCreate = { operation_type, operation_date, amount: amount(raw), account_id: a[0].id, category_id: c[0].id, comment: comment || null };
      return { index, body, state: 'Готово', reason: '' };
    } catch (e) { return { index, state: 'Ошибка', reason: message(e) }; }
  });
}
export function markDuplicates(rows: Result[], seen: Map<string, string>) {
  for (const row of rows) {
    if (!row.body) continue;
    const key = duplicateKey(row.body);
    const source = seen.get(key);
    if (source) {
      row.state = 'Дубль';
      row.reason = 'Совпадают счёт, тип, дата и сумма · ' + source;
    } else seen.set(key, 'строка ' + (row.index + 2));
  }
  return rows;
}
export async function preview(file: Csv, map: number[], accounts: AccountRead[], categories: CategoryRead[], signal: AbortSignal) {
  const rows = validateRows(file, map, accounts, categories);
  const dates = rows.flatMap(r => r.body ? [r.body.operation_date] : []).sort();
  if (!dates.length) return rows;
  const keys = new Set(rows.flatMap(r => r.body ? [duplicateKey(r.body)] : []));
  const found = await collect({ date_from: dates[0], date_to: dates.at(-1) }, signal, e => keys.has(duplicateKey(e)));
  return markDuplicates(rows, new Map(found.map(e => [duplicateKey(e), 'операция №' + e.id])));
}
export async function commitImport(rows: Result[], progress: (row: Result) => void, signal: AbortSignal) {
  for (const row of rows) {
    if (signal.aborted) break;
    if (!row.body || row.state !== 'Готово') continue;
    try {
      const data = await createOperation(row.body);
      progress({ ...row, state: 'Добавлено', reason: '№' + data.operation.id + ' ' + (data.duplicate_warning?.message ?? '') });
    } catch (e) {
      const uncertain = e instanceof Unconfirmed;
      progress({ ...row, state: uncertain ? 'Не подтверждено' : 'Ошибка', reason: message(e) });
      if (uncertain) break;
    }
  }
}
