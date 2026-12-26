export interface IncomeExpensePoint {
  label: string;
  income: number;
  expense: number;
}

export interface ExpenseCategory {
  category: string;
  amount: number;
}
export type Metric = 'income' | 'expense' | 'balance';
export type Period = '1' | '3' | '6' | '12';
export interface MonthlyPoint extends IncomeExpensePoint {
  balance: number;
}
export interface Operation {
  id: number;
  name: string;
  amount: number;
}
export interface Notification {
  id: number;
  type: 'success' | 'info';
  title: string;
  description: string;
}
export interface FinancialSummary {
  balance: number;
  income: number;
  expense: number;
}
export interface DashboardData {
  summary: FinancialSummary;
  incomeExpense: IncomeExpensePoint[];
  expenseStructure: ExpenseCategory[];
  operations: Operation[];
  notifications: Notification[];
}
export interface AnalyticsData {
  monthly: MonthlyPoint[];
  expenseStructure: ExpenseCategory[];
}
