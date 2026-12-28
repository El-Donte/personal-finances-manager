import { useState } from 'react';
import { useAction, useLedger, useRead } from '../../Hooks/useFinance';
import * as service from '../../Services/categories';
import { requiredName } from '../../Services/values';
import type { CategoryTreeNode, CategoryType } from '../../Types/api';
import { Status } from '../../UI/Status';

function Branch({ rows, pick }: { rows: CategoryTreeNode[]; pick: (id: number) => void; }) {
  return <ul>{rows.map(c => <li key={c.id}>
    <button onClick={() => pick(c.id)}>{c.name} · {c.category_type === 'income' ? 'Доход' : 'Расход'}{!c.is_effectively_active ? ' · Неактивна' : ''}</button>
    {!!c.children?.length && <Branch rows={c.children} pick={pick} />}
  </li>)}</ul>;
}
export function Categories() {
  const { cats } = useLedger();
  const tree = useRead('tree', service.tree);
  const [id, pick] = useState(0);
  const detail = useRead(id ? String(id) : null, s => service.category(id, s));
  const item = detail.data;
  const [parent, choose] = useState(0);
  const action = useAction();
  const parentRow = cats.data?.find(c => c.id === parent);
  function select(id: number) { pick(id); choose(0); action.clear(); }
  function refresh() { select(0); cats.retry(); tree.retry(); }
  return <section className="sheet">
    <h3>Категории</h3>
    <Status read={tree} label="Дерево" />
    <Status read={detail} label="Категория" />
    <div className="controls">
      {id !== 0 && <button onClick={() => select(0)}>Новая категория</button>}
      {(!id || item) && <form className="controls" key={id} onSubmit={e => {
        e.preventDefault();
        const form = e.currentTarget;
        const fields = new FormData(form);
        void action.run(async () => {
          const name = requiredName(String(fields.get('name')));
          const parent_id = item ? item.parent_id : parent || null;
          const category_type = item?.category_type ?? parentRow?.category_type ?? fields.get('type') as CategoryType;
          if (cats.data?.some(c => c.is_effectively_active && c.id !== id && c.parent_id === parent_id &&
            c.name.toLowerCase() === name.toLowerCase())) throw Error('Название уже занято на этом уровне. Введите другое.');
          if (id) await service.rename(id, name);
          else await service.createCategory({ name, parent_id, category_type });
          form.reset();
          refresh();
        });
      }}>
        {!item && <>
          <label>Родитель<select value={parent} onChange={e => choose(Number(e.target.value))}>
            <option value="0">Без родителя</option>
            {cats.data?.filter(c => c.is_effectively_active).map(c => <option key={c.id} value={c.id}>{service.pathLabel(c, cats.data!)}</option>)}
          </select></label>
          <label>Тип<select key={parent} name="type" disabled={!!parent} defaultValue={parentRow?.category_type ?? 'expense'}>
            <option value="expense">Расход</option><option value="income">Доход</option>
          </select></label>
        </>}
        <label>Название<input name="name" required maxLength={100} defaultValue={item?.name} /></label>
        <button disabled={action.busy || !cats.data || item?.is_effectively_active === false}>{id ? 'Переименовать' : 'Создать'}</button>
        {item?.is_effectively_active && <button type="button" disabled={action.busy} onClick={() => void action.run(async () => {
          if (!confirm('Сделать категорию и её подкатегории недоступными для новых операций?')) return;
          await service.deactivate(id);
          refresh();
        })}>Деактивировать</button>}
      </form>}
      {action.error && <p role="alert">{action.error}</p>}
      {tree.data && <div className="tree">{tree.data.length ? <Branch rows={tree.data} pick={select} /> : 'Категорий пока нет'}</div>}
    </div>
  </section>;
}
