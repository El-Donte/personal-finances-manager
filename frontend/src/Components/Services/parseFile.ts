import type { Transaction } from '../Types/transaction';

function parseDate(value: unknown) {
  const raw =
    value instanceof Date
      ? value.toISOString().slice(0, 10)
      : String(value).trim();
  const iso = raw.replace(/^(\d{2})\.(\d{2})\.(\d{4})$/, '$3-$2-$1');
  if (
    !/^\d{4}-\d{2}-\d{2}$/.test(iso) ||
    !Number.isFinite(Date.parse(iso)) ||
    new Date(iso).toISOString().slice(0, 10) !== iso
  )
    return '';
  return iso;
}

async function read(file: File): Promise<unknown[][]> {
  if (file.size > 5000000) throw Error('Максимальный размер файла — 5 МБ');
  if (/\.xlsx$/i.test(file.name)) {
    const { readSheet } = await import('read-excel-file/browser');
    try {
      return await readSheet(file);
    } catch {
      throw Error('Не удалось прочитать первый лист Excel');
    }
  }
  if (!/\.csv$/i.test(file.name)) throw Error('Выберите CSV или XLSX');
  const { default: csv } = await import('papaparse');
  const parsed = csv.parse<string[]>(await file.text(), {
    skipEmptyLines: 'greedy',
    delimitersToGuess: [';', ',', '\t'],
  });
  if (parsed.errors.length)
    throw Error('Проверьте разделители и кавычки в CSV');
  return parsed.data;
}

export async function parseFile(file: File): Promise<Transaction[]> {
  const [header, ...rows] = await read(file);
  const columns =
    header?.map((cell) =>
      String(cell).trim().toLowerCase().replaceAll('ё', 'е'),
    ) ?? [];
  const fields = ['дата', 'описание', 'категория', 'счет', 'сумма'];
  const indices = fields.map((field) => columns.indexOf(field));
  if (indices.includes(-1))
    throw Error('Нужны столбцы Дата, Описание, Категория, Счет, Сумма');
  if (!rows.length || rows.length > 10000)
    throw Error('Допустимо от 1 до 10 000 операций');
  const counts = new Map<string, number>();
  return rows.map((row, i) => {
    const [dateCell, ...cells] = indices.map((index) => row[index]);
    const date = parseDate(dateCell);
    const [description, category, account, raw] = cells.map((cell) =>
      String(cell ?? '').trim(),
    );
    const money = raw.replace(/[\s₽]/g, '').replace(',', '.').replace('−', '-');
    if (!date) throw Error('Некорректная дата в строке ' + (i + 2));
    if (!description || !category || !account)
      throw Error('Пустое поле в строке ' + (i + 2));
    if (!/^[+-]?\d{1,12}(\.\d{1,2})?$/.test(money))
      throw Error('Некорректная сумма в строке ' + (i + 2));
    const amount = Number(money);
    const key = JSON.stringify([date, description, category, account, amount]);
    const ordinal = (counts.get(key) ?? 0) + 1;
    counts.set(key, ordinal);
    return { id: key + ordinal, date, description, category, account, amount };
  });
}
