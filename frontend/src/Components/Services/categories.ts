import { api, list } from './api.ts';
import * as v from './validate.ts';
import type { CategoryCreate, CategoryRead } from '../Types/api.ts';
export const categories = (s: AbortSignal) => api('categories', list(v.isCategoryRead), s);
export const tree = (s: AbortSignal) => api('categories/tree', list(v.isCategoryTreeNode), s);
export const category = (id: number, s: AbortSignal) => api('categories/' + id, v.isCategoryRead, s);
export const createCategory = (body: CategoryCreate) => api('categories', v.isCategoryRead, undefined, 'POST', body);
export const rename = (id: number, name: string) => api('categories/' + id, v.isCategoryRead, undefined, 'PATCH', { name });
export const deactivate = (id: number) => api('categories/' + id + '/deactivate', v.isCategoryRead, undefined, 'POST');
export function pathLabel(c: CategoryRead, all: CategoryRead[]) {
  const parts = [c.name];
  let parent = c.parent_id;
  while (parent && parts.length <= all.length) {
    const row = all.find(x => x.id === parent);
    if (!row) break;
    parts.unshift(row.name);
    parent = row.parent_id;
  }
  return parts.join(' / ');
}
