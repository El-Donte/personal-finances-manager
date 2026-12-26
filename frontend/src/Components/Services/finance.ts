import { today, signed, title, type Ledger, type Entry } from './api';
import type { Period, DashboardData, AnalyticsData } from '../Types/dashboard';
const cents = (e: Entry) => Math.round(signed(e) * 100);
function structure(rows: Entry[]) {
  const sums = new Map<string, number>();
  for (const e of rows)
    if (e.operation_type === 'expense') {
      const key = e.category_name || 'Без категории';
      sums.set(key, (sums.get(key) || 0) - cents(e));
    }
  return Array.from(sums, ([category, total]) => ({
    category,
    amount: total / 100,
  }));
}
function balance(store: Ledger) {
  return store.accounts.reduce(
    (s, a) => s + Math.round(Number(a.balance) * 100),
    0,
  );
}
export function summary(store: Ledger): DashboardData {
  const end = today(),
    rows = store.entries.filter((e) => e.operation_date <= end);
  const month = rows.filter((e) =>
    e.operation_date.startsWith(end.slice(0, 7)),
  );
  const days = Array.from({ length: Number(end.slice(-2)) }, (_, i) => ({
    label: String(i + 1),
    income: 0,
    expense: 0,
  }));
  for (const e of month) {
    const d = days[Number(e.operation_date.slice(-2)) - 1];
    if (e.operation_type === 'income') d.income += cents(e);
    if (e.operation_type === 'expense') d.expense -= cents(e);
  }
  let income = 0,
    expense = 0;
  const incomeExpense = days.map((d) => ({
    label: d.label,
    income: (income += d.income) / 100,
    expense: (expense += d.expense) / 100,
  }));
  return {
    summary: {
      balance: balance(store) / 100,
      income: income / 100,
      expense: expense / 100,
    },
    incomeExpense,
    expenseStructure: structure(month),
    operations: rows
      .slice(0, 5)
      .map((e) => ({ id: e.id, name: title(e), amount: signed(e) })),
    notifications: store.checks.map((c) => ({
      id: c.id,
      type: c.status === 'matched' ? 'success' : 'info',
      title: c.account_name + ' · ' + c.reconciliation_date,
      description:
        c.status === 'matched'
          ? 'Остатки совпадают'
          : 'Расхождение: ' + c.difference + ' ₽',
    })),
  };
}
export function analytics(store: Ledger, period: Period): AnalyticsData {
  const now = new Date(),
    end = today(now);
  let current = balance(store);
  const rows = store.entries.filter((e) => e.operation_date <= end);
  let key = '';
  const monthly = Array.from({ length: Number(period) }, (_, i) => {
    const date = new Date(now.getFullYear(), now.getMonth() - i, 1);
    key = today(date).slice(0, 7);
    let income = 0,
      expense = 0;
    const balance = current / 100;
    for (const e of rows)
      if (e.operation_date.startsWith(key)) {
        current -= cents(e);
        if (e.operation_type === 'income') income += cents(e);
        if (e.operation_type === 'expense') expense -= cents(e);
      }
    return {
      label: date.toLocaleString('ru-RU', { month: 'short' }),
      income: income / 100,
      expense: expense / 100,
      balance,
    };
  }).reverse();
  return {
    monthly,
    expenseStructure: structure(rows.filter((e) => e.operation_date >= key)),
  };
}
