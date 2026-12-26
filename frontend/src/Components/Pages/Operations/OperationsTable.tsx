import { formatDate, type Transaction } from './model';
import s from './Styles.module.scss';

const amountFormat = new Intl.NumberFormat('ru-RU', {
  signDisplay: 'exceptZero',
  maximumFractionDigits: 2,
});

interface Props {
  rows: Transaction[];
  selected: Set<string>;
  toggle: (id: string) => void;
}

export function OperationsTable({ rows, selected, toggle }: Props) {
  return (
    <div className={s.scroll}>
      <table aria-label="Последние операции">
        <thead>
          <tr>
            <th aria-label="Выбор" />
            {['Дата', 'Описание', 'Категория', 'Счет', 'Сумма'].map((title) => (
              <th scope="col" key={title}>
                {title}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr
              key={row.id}
              className={selected.has(row.id) ? s.selected : undefined}
            >
              <td>
                <input
                  type="checkbox"
                  checked={selected.has(row.id)}
                  aria-label={`Выбрать: ${row.description}, ${formatDate(row.date)}, ${row.amount}`}
                  onChange={() => toggle(row.id)}
                />
              </td>
              <td>{formatDate(row.date)}</td>
              <td>{row.description}</td>
              <td>{row.category}</td>
              <td>{row.account}</td>
              <td
                className={
                  row.amount < 0
                    ? s.expense
                    : row.amount > 0
                      ? s.income
                      : undefined
                }
              >
                {amountFormat.format(row.amount)}
              </td>
            </tr>
          ))}
          {!rows.length && (
            <tr>
              <td colSpan={6}>Операций не найдено</td>
            </tr>
          )}
        </tbody>
      </table>
    </div>
  );
}
