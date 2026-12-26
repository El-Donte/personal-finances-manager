import {
  api,
  history,
  message,
  signed,
  title,
  type Ledger,
  type Entry,
} from './api';
import type { Transaction } from '../Types/transaction';
export function transaction(e: Entry): Transaction {
  return {
    id: String(e.id),
    date: e.operation_date,
    account: e.account_name,
    category:
      e.category_name || (e.transfer_id ? 'Перевод' : 'Начальный остаток'),
    amount: signed(e),
    description: title(e),
  };
}
export async function commitImport(rows: Transaction[], ledger: Ledger) {
  const batch = rows.map((r, i) => {
    const accounts = ledger.accounts.filter(
      (a) => !a.is_archived && a.name === r.account,
    );
    const operation_type = r.amount > 0 ? 'income' : 'expense';
    const cats = ledger.categories.filter(
      (c) => c.name === r.category && c.category_type === operation_type,
    );
    if (accounts.length !== 1 || cats.length !== 1 || !r.amount)
      throw Error(
        'Строка ' +
          (i + 2) +
          '. Проверьте ненулевую сумму, счёт «' +
          r.account +
          '» и категорию «' +
          r.category +
          '» для выбранного знака. Счёт и категорию нужно создать заранее.',
      );
    return {
      operation_type,
      account_id: accounts[0].id,
      category_id: cats[0].id,
      amount: Math.abs(r.amount).toFixed(2),
      comment: r.description,
      operation_date: r.date,
    };
  });
  const key = (r: (typeof batch)[number]) =>
    JSON.stringify([
      r.account_id,
      r.category_id,
      r.operation_date,
      r.amount,
      r.comment.trim(),
      r.operation_type,
    ]);
  const seen = new Set(
    (await history()).map((e) =>
      key({
        ...e,
        category_id: e.category_id ?? 0,
        amount: Number(e.amount).toFixed(2),
        comment: e.comment ?? '',
      }),
    ),
  );
  let added = 0;
  for (const row of batch) {
    if (seen.has(key(row))) continue;
    try {
      await api('operations', 'POST', row);
    } catch (e) {
      throw Error(
        'Подтверждено записей: ' +
          added +
          '. Проверьте операции перед повтором. ' +
          message(e),
        {cause:e},
      );
    }
    added++;
    seen.add(key(row));
  }
  return added;
}
