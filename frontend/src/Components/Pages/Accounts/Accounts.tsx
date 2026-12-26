import { useRef, useState } from 'react';
import { api, message, today, type Account } from '../../Services/api';
import { useLedger } from '../../Hooks/useFinance';
import { Select } from '../../UI/Select';
import s from './Styles.module.scss';

const kinds = [
  { value: 'bank_card', label: 'Карта' },
  { value: 'cash', label: 'Наличные' },
  { value: 'savings', label: 'Накопительный счёт' },
] as const;

function AccountIcon({ kind }: { kind: Account['account_type'] }) {
  return (
    <svg viewBox="0 0 80 80" aria-hidden="true" fill="currentColor">
      {kind === 'bank_card' ? (
        <path
          fillRule="evenodd"
          d="M5 27V16Q5 10 11 10H69Q75 10 75 16V27ZM5 36H75V68Q75 74 69 74H11Q5 74 5 68ZM17 49V56H37V49ZM51 49V56H63V49Z"
        />
      ) : kind === 'cash' ? (
        <path
          fillRule="evenodd"
          d="M2 24L40 1L78 24V38H2ZM40 15a7 7 0 1 0 .01 0ZM8 44H15V72H28V44H35V72H47V44H54V72H66V44H73V72H78V79H2V72H8Z"
        />
      ) : (
        <path
          fillRule="evenodd"
          d="M13 2H66V12H60V8H13Q6 11 13 15H75Q79 15 79 19V77H13Q1 77 1 65V13Q1 2 13 2ZM59 40a7 7 0 1 0 .01 0Z"
        />
      )}
    </svg>
  );
}

export function AccountsPage() {
  const { ledger, refresh } = useLedger();
  const [item, choose] = useState<Account>();
  const [check, checking] = useState(false);
  const [error, fail] = useState('');
  const [busy, set] = useState(false);
  const dialog = useRef<HTMLDialogElement>(null);
  function open(a?: Account, reconcile = false) {
    choose(a);
    checking(reconcile);
    fail('');
    dialog.current?.showModal();
  }
  if (!ledger) return null;
  return (
    <section className={s.page}>
      <button className={s.primary} onClick={() => open()}>
        ＋ Добавить счет
      </button>
      <div className={s.grid}>
        {ledger.accounts.length === 0 && (
          <p>Добавьте первый счёт, чтобы записывать операции.</p>
        )}
        {ledger.accounts.map((a) => (
          <article key={a.id} className={s[a.account_type]}>
            <AccountIcon kind={a.account_type} />
            <div>
              <h2>{a.name}</h2>
              <p>{Number(a.balance).toLocaleString('ru-RU')} ₽</p>
              {a.is_archived ? (
                'В архиве'
              ) : (
                <>
                  <button onClick={() => open(a)}>Изменить</button>{' '}
                  <button onClick={() => open(a, true)}>Сверка</button>
                </>
              )}
            </div>
          </article>
        ))}
      </div>
      <dialog
        ref={dialog}
        onCancel={(e) => {
          if (busy) e.preventDefault();
        }}
      >
        <form
          key={String(item?.id) + check}
          onSubmit={async (e) => {
            e.preventDefault();
            const form = e.currentTarget;
            const values = Object.fromEntries(new FormData(form));
            if (!Number(values.opening_balance)) delete values.opening_balance;
            set(true);
            fail('');
            try {
              if (check)
                await api('reconciliations', 'POST', {
                  ...values,
                  account_id: item!.id,
                });
              else
                await api(
                  item ? 'accounts/' + item.id : 'accounts',
                  item ? 'PATCH' : 'POST',
                  values,
                );
              form.reset();
              dialog.current?.close();
              refresh();
            } catch (e) {
              fail(message(e));
            } finally {
              set(false);
            }
          }}
        >
          <h2>
            {check
              ? 'Сверка · ' + item?.name
              : item
                ? 'Изменить счёт'
                : 'Новый счёт'}
          </h2>
          {check ? (
            <>
              <label>
                Фактический остаток
                <input
                  type="number"
                  step=".01"
                  required
                  name="actual_balance"
                />
              </label>
              <label>
                Дата
                <input
                  type="date"
                  name="reconciliation_date"
                  required
                  defaultValue={today()}
                />
              </label>
            </>
          ) : (
            <>
              <label>
                Название
                <input
                  name="name"
                  required
                  defaultValue={item?.name}
                  maxLength={100}
                />
              </label>
              <label>
                Тип счёта
                <Select
                  name="account_type"
                  defaultValue={item?.account_type}
                  options={[...kinds]}
                />
              </label>
              {!item && (
                <>
                  <label>
                    Начальный остаток, ₽
                    <input
                      type="number"
                      step=".01"
                      min="0"
                      name="opening_balance"
                      defaultValue="0"
                    />
                  </label>
                  <label>
                    Дата начала учёта
                    <input
                      type="date"
                      name="opening_balance_date"
                      defaultValue={today()}
                      required
                    />
                  </label>
                </>
              )}
            </>
          )}
          {error && <p role="alert">{error}</p>}
          <div>
            <button
              type="button"
              disabled={busy}
              onClick={() => dialog.current?.close()}
            >
              Отмена
            </button>{' '}
            <button className={s.primary} disabled={busy}>
              Сохранить
            </button>
          </div>
        </form>
      </dialog>
    </section>
  );
}
