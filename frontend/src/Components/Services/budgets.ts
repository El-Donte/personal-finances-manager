import { api, list, remove } from './api.ts';
import * as v from './validate.ts';
import { today, cents, validDate } from './values.ts';
import type { PeriodType, BudgetPeriodCreate, BudgetPlanUpsert } from '../Types/api.ts';
const base = 'budgets/periods';
const limits = (id: number) => base + '/' + id + '/plans';
export const periods = (s: AbortSignal) => api(base, list(v.isBudgetPeriodRead), s);
export const createPeriod = (body: BudgetPeriodCreate) => api(base, v.isBudgetPeriodRead, undefined, 'POST', body);
export const plans = (id: number, s: AbortSignal) => api(limits(id), list(v.isBudgetPlanRead), s);
export const savePlan = (id: number, body: BudgetPlanUpsert) => api(limits(id), v.isBudgetPlanRead, undefined, 'PUT', body);
export const deletePlan = (id: number, category: number) => remove(limits(id) + '?category_id=' + category);
export const fact = (id: number, s: AbortSignal) => api(base + '/' + id + '/plan-fact', v.isBudgetPlanFactResponse, s);

export function bounds(type: PeriodType, day: string) {
  const d = new Date(day + 'T12:00');
  if (type === 'week') d.setDate(d.getDate() - (d.getDay() + 6) % 7);
  else if (type === 'year') d.setMonth(0, 1);
  else d.setDate(1);
  const from = today(d);
  if (type === 'week') d.setDate(d.getDate() + 6);
  else d.setMonth(type === 'year' ? 12 : d.getMonth() + 1, 0);
  return { from, to: today(d) };
}

export function validatePeriod(body: BudgetPeriodCreate, existing: BudgetPeriodCreate[]) {
  const { date_from, date_to, period_type } = body;
  if (!validDate(date_from) || !validDate(date_to) || date_from > date_to)
    throw Error('Проверьте даты. Конец периода не может быть раньше начала.');
  if (existing.some(p => p.period_type === period_type && p.date_from === date_from && p.date_to === date_to))
    throw Error('Такой период уже существует. Выберите его в списке.');
}
export const remaining = (plan: string, actual: string) => cents(plan) - cents(actual);
