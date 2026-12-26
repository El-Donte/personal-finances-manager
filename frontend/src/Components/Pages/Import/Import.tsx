import { useLedger } from '../../Hooks/useFinance';
import { message as explain } from '../../Services/api';
import { useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { parseFile } from '../../Services/parseFile';
import { commitImport } from '../../Services/operations';
import type { Transaction } from '../../Types/transaction';
import s from './Styles.module.scss';

export function ImportPage() {
  const { ledger, refresh } = useLedger();
  const input = useRef<HTMLInputElement>(null);
  const [preview, setPreview] = useState<{
    name: string;
    rows: Transaction[];
  } | null>(null);
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const [drag, setDrag] = useState(false);
  const [saved, setSaved] = useState<number | null>(null);

  async function select(files: FileList | null) {
    if (!files?.length || busy) return;
    const file = files[0];
    setSaved(null);
    setPreview(null);
    setMessage('');
    if (files.length > 1) return setMessage('Выберите один файл');
    setBusy(true);
    try {
      setPreview({ name: file.name, rows: await parseFile(file) });
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'Ошибка чтения');
    } finally {
      setBusy(false);
    }
  }

  return (
    <section
      className={s.page}
      data-drag={drag}
      onDragOver={(e) => {
        e.preventDefault();
        setDrag(true);
      }}
      onDragLeave={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget as Node | null))
          setDrag(false);
      }}
      onDrop={(e) => {
        e.preventDefault();
        setDrag(false);
        void select(e.dataTransfer.files);
      }}
    >
      <input
        hidden
        type="file"
        accept=".csv,.xlsx"
        ref={input}
        onChange={(e) => {
          void select(e.target.files);
          e.target.value = '';
        }}
      />
      {!preview && saved === null && (
        <button
          className={s.drop}
          disabled={busy}
          onClick={() => input.current?.click()}
        >
          <svg
            viewBox="0 0 72 64"
            aria-hidden="true"
            fill="none"
            stroke="currentColor"
            strokeWidth="3"
            strokeLinecap="round"
            strokeLinejoin="round"
          >
            <path d="M10 43A24 24 0 1 1 50 21A15 15 0 0 1 61 50M36 58V30M24 42L36 30L48 42" />
          </svg>
          {busy ? (
            'Чтение файла…'
          ) : (
            <span>
              Перетащите файл сюда или
              <br />
              выберите <strong>другие файлы</strong>
            </span>
          )}
        </button>
      )}
      {preview && (
        <div className={s.preview}>
          <h2>{preview.name}</h2>
          <p>Найдено операций — {preview.rows.length}</p>
          <div>
            <table>
              <thead>
                <tr>
                  {['Дата', 'Описание', 'Категория', 'Счёт', 'Сумма'].map(
                    (h) => (
                      <th key={h}>{h}</th>
                    ),
                  )}
                </tr>
              </thead>
              <tbody>
                {preview.rows.slice(0, 5).map((r) => (
                  <tr key={r.id}>
                    <td>{r.date}</td>
                    <td>{r.description}</td>
                    <td>{r.category}</td>
                    <td>{r.account}</td>
                    <td>{r.amount.toLocaleString('ru-RU')}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p>
            Записи будут добавлены в базу по одной. Точные совпадения будут
            пропущены.
          </p>
          <button
            disabled={busy}
            onClick={() => {
              setPreview(null);
              setMessage('');
            }}
          >
            Отмена
          </button>
          <button
            className={s.confirm}
            disabled={busy || !ledger}
            onClick={async () => {
              if (!ledger) return;
              setBusy(true);
              try {
                setSaved(await commitImport(preview.rows, ledger));
                setPreview(null);
                setMessage('');
              } catch (e) {
                setMessage(explain(e));
              } finally {
                setBusy(false);
                refresh();
              }
            }}
          >
            Импортировать
          </button>
        </div>
      )}
      {saved !== null && (
        <>
          <h2 role="status">Добавлено операций — {saved}</h2>
          <Link to="/operations">Перейти к операциям</Link>
          <button onClick={() => setSaved(null)}>Загрузить ещё</button>
        </>
      )}
      {message && <p role="alert">{message}</p>}
      {!preview && saved === null && (
        <a download href="/operations-template.csv">
          Скачать шаблон CSV
        </a>
      )}
    </section>
  );
}
