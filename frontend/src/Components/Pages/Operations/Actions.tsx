import { useState } from 'react';
import { useLedger } from '../../Hooks/useFinance';
import { api, message, today } from '../../Services/api';
export function Actions({ id, reset }: { id?: string; reset: () => void }) {
  const { ledger, refresh } = useLedger();
  const [mode, show] = useState('');
  const [error, fail] = useState('');
  const [busy, set] = useState(false);
  const [type, change] = useState('expense');
  if (!ledger) return null;
  const item = ledger.entries.find((e) => String(e.id) === id);
  const manual =
    item?.operation_type === 'expense' || item?.operation_type === 'income';
  const accounts = ledger.accounts
    .filter((a) => !a.is_archived)
    .map((a) => (
      <option key={a.id} value={a.id}>
        {a.name}
      </option>
    ));
  const category = mode === 'Категория',
    transfer = mode === 'Перевод',
    edit = mode === 'Изменить',
    remove = mode === 'Удалить';
  const old = edit ? item : undefined;
  return (
    <div className="actions">
      {[
        'Новая операция',
        'Категория',
        'Перевод',
        ...(manual ? ['Изменить', 'Удалить'] : []),
      ].map((label) => (
        <button
          key={label}
          disabled={busy}
          onClick={() => {
            fail('');
            show(label);
            change(label === 'Изменить' ? item!.operation_type : 'expense');
          }}
        >
          {label}
        </button>
      ))}
      {mode && (
        <form
          key={mode}
          onSubmit={async (e) => {
            e.preventDefault();
            const values = Object.fromEntries(new FormData(e.currentTarget));
            set(true);
            fail('');
            try {
              if (remove) await api('operations/' + id, 'DELETE');
              else if (category)
                await api('categories', 'POST', {
                  name: values.name,
                  category_type: type,
                });
              else if (transfer) await api('transfers', 'POST', values);
              else
                await api(
                  edit ? 'operations/' + id : 'operations',
                  edit ? 'PATCH' : 'POST',
                  edit ? values : { ...values, operation_type: type },
                );
              show('');
              reset();
              refresh();
            } catch (e) {
              fail(message(e));
            } finally {
              set(false);
            }
          }}
        >
          {remove ? (
            <strong>
              Удалить операцию «{item?.comment || item?.category_name}» на{' '}
              {item?.amount} ₽?
            </strong>
          ) : (
            <>
              {!transfer && (
                <label>
                  Тип
                  <select
                    disabled={edit}
                    value={type}
                    onChange={(e) => change(e.target.value)}
                  >
                    <option value="expense">Расход</option>
                    <option value="income">Доход</option>
                  </select>
                </label>
              )}
              {category ? (
                <label>
                  Название категории
                  <input name="name" required maxLength={100} />
                </label>
              ) : (
                <>
                  <label>
                    {transfer ? 'Откуда' : 'Счёт'}
                    <select
                      name={transfer ? 'source_account_id' : 'account_id'}
                      defaultValue={old?.account_id}
                      required
                    >
                      {accounts}
                    </select>
                  </label>
                  {transfer ? (
                    <label>
                      Куда
                      <select name="target_account_id" required>
                        {accounts}
                      </select>
                    </label>
                  ) : (
                    <label>
                      Категория
                      <select
                        key={type}
                        name="category_id"
                        defaultValue={old?.category_id ?? ''}
                        required
                      >
                        <option value="">Выберите категорию</option>
                        {ledger.categories
                          .filter((c) => c.category_type === type)
                          .map((c) => (
                            <option key={c.id} value={c.id}>
                              {c.name}
                            </option>
                          ))}
                      </select>
                    </label>
                  )}
                  <label>
                    Дата
                    <input
                      name="operation_date"
                      type="date"
                      required
                      defaultValue={old?.operation_date ?? today()}
                    />
                  </label>
                  <label>
                    Сумма, ₽
                    <input
                      name="amount"
                      type="number"
                      step=".01"
                      min=".01"
                      required
                      defaultValue={old?.amount}
                    />
                  </label>
                  <label>
                    Описание
                    <input
                      name="comment"
                      maxLength={2000}
                      defaultValue={old?.comment ?? ''}
                    />
                  </label>
                </>
              )}
            </>
          )}
          <button disabled={busy}>
            {remove ? 'Подтвердить удаление' : 'Сохранить'}
          </button>
          <button disabled={busy} type="button" onClick={() => show('')}>
            Отмена
          </button>
          {error && <p role="alert">{error}</p>}
        </form>
      )}
    </div>
  );
}
