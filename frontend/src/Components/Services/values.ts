export function today(d = new Date()) {
  return [String(d.getFullYear()).padStart(4, '0'), String(d.getMonth() + 1).padStart(2, '0'), String(d.getDate()).padStart(2, '0')].join('-');
}
export function validDate(value: unknown): value is string {
  return typeof value === 'string' && /^\d{4}-\d\d-\d\d$/.test(value) && !value.startsWith('0000') &&
    Number.isFinite(Date.parse(value)) && new Date(value).toISOString().slice(0, 10) === value;
}
export const dateLabel = (iso: string) => iso.split('-').reverse().join('.');
export function decimal(value: unknown): value is string {
  return typeof value === 'string' && /^-?\d+(?:\.\d{1,2})?$/.test(value);
}
export function cents(raw: string) {
  const value = raw.trim().replace(',', '.');
  if (!decimal(value)) throw Error('Введите сумму с точностью до двух знаков после запятой');
  const [whole, fraction = ''] = value.split('.');
  return BigInt(whole + fraction.padEnd(2, '0'));
}
export function amount(value: string, minimum: bigint | null = 1n) {
  const n = cents(value);
  if (minimum !== null && n < minimum) throw Error(minimum === 0n ? 'Остаток не может быть отрицательным' : 'Введите положительную сумму');
  const abs = n < 0n ? -n : n;
  return (n < 0n ? '-' : '') + String(abs / 100n) + '.' + String(abs % 100n).padStart(2, '0');
}
const groups = new Intl.NumberFormat('ru-RU');
export function rub(value: bigint | string) {
  const n = typeof value === 'string' ? cents(value) : value;
  const abs = n < 0n ? -n : n;
  return (n < 0n ? '−' : '') + groups.format(abs / 100n) + ',' + String(abs % 100n).padStart(2, '0') + ' ₽';
}
export function requiredName(value: string) {
  if (!value.trim()) throw Error('Введите название');
  return value.trim();
}
