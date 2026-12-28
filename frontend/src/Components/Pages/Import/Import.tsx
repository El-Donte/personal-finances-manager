import { useEffect, useRef, useState } from 'react';
import { useLedger, useAction, useRead } from '../../Hooks/useFinance';
import { Status } from '../../UI/Status';
import { fields, parseFile, preview, commitImport, type Csv, type Result } from '../../Services/parseFile';
import { rub, dateLabel } from '../../Services/values';
import s from './Styles.module.scss';

export function ImportPage() {
  const input = useRef<HTMLInputElement>(null);
  const [drag, setDrag] = useState(false);
  const [file, change] = useState<Csv>();
  const { busy, run, error } = useAction();
  async function select(files: FileList | null) {
    if (!files?.length || file) return;
    const source = files[0];
    const count = files.length;
    await run(async () => {
      if (count !== 1) throw Error('Выберите один файл');
      change(await parseFile(source));
    });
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
        accept=".csv"
        ref={input}
        onChange={(e) => {
          void select(e.target.files);
          e.target.value = '';
        }}
      />
      {!file && (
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
              выберите <strong>файл CSV</strong>
            </span>
          )}
        </button>
      )}
      {error && <p role="alert">{error}</p>}
      {file ? <Mapping file={file} reset={() => change(undefined)} /> : <>
        <p>CSV в UTF-8 · До 5 МБ · До 10 000 строк<br />Положительная сумма и тип «Доход» или «Расход»</p>
        <a download href="/operations-template.csv">Скачать шаблон CSV</a>
      </>}
    </section>
  );
}
function Mapping({ file, reset }: { file: Csv; reset: () => void; }) {
  const { ac, cats } = useLedger();
  const [map, assign] = useState(file.mapping);
  const [checked, check] = useState(false);
  const [page, go] = useState(0);
  const [results, set] = useState<Result[]>();
  const action = useAction();
  const controller = useRef<AbortController | null>(null);
  useEffect(() => () => controller.current?.abort(), []);
  const read = useRead(checked && ac.data && cats.data && !results ? JSON.stringify(map) : null,
    s => preview(file, map, ac.data!, cats.data!, s));
  const rows = results ?? read.data;
  const count = (state: Result['state']) => rows?.filter(r => r.state === state).length ?? 0;
  const ready = count('Готово'), added = count('Добавлено'), errors = count('Ошибка'), duplicates = count('Дубль'), unknown = count('Не подтверждено');
  const size = 40;
  return <section className={s.preview}>
    <h2>{file.name}</h2>
    <div className="controls">
      {fields.map((f, i) => <label key={f}>{f}{i < 5 ? ' *' : ''}
        <select value={map[i]} disabled={!!results || action.busy} onChange={e => {
          assign(map.map((n, j) => j === i ? Number(e.target.value) : n));
          check(false);
          go(0);
        }}>
          <option value="-1">Не выбран</option>
          {file.header.map((name, j) => <option key={j} value={j}>{j + 1} · {name}</option>)}
        </select>
      </label>)}
      {!results && <button className={s.confirm} disabled={!ac.data || !cats.data || read.loading || action.busy} onClick={() => { check(true); read.retry(); }}>Проверить строки</button>}
      <button disabled={action.busy} onClick={reset}>Другой файл</button>
    </div>
    {!results && <><Status read={ac} label="Счета" /><Status read={cats} label="Категории" /></>}
    <Status read={read} label="Поиск дублей" />
    {action.error && <p role="alert">{action.error}</p>}
    {rows && <>
      <p role="status">Всего {rows.length} · Добавлено {added} · Пропущено {errors + duplicates} (дубли {duplicates}, ошибки {errors}) · Не подтверждено {unknown} · Осталось {ready}</p>
      {action.busy && <progress max={rows.length} value={rows.length - ready} />}
      {unknown > 0 && <p role="alert">Импорт остановлен. Сверьте неподтверждённую строку с журналом перед новым импортом.</p>}
      <p>Запись по одной операции. При уходе со страницы импорт остановится после текущего запроса. Итоги доступны только здесь.</p>
      <div><table>
        <thead><tr><th>Строка</th><th>Статус</th>{fields.map(f => <th key={f}>{f}</th>)}</tr></thead>
        <tbody>{rows.slice(page * size, (page + 1) * size).map(r => <tr key={r.index}>
          <td>{r.index + 2}</td><td>{r.state} {r.reason}</td>
          {map.map((column, i) => <td key={i}>{r.body && i === 2 ? rub(String(r.body.amount)) : r.body && i === 0 ? dateLabel(r.body.operation_date) : file.rows[r.index][column]}</td>)}
        </tr>)}</tbody>
      </table></div>
      {page > 0 && <button onClick={() => go(page - 1)}>Назад</button>}
      {(page + 1) * size < rows.length && <button onClick={() => go(page + 1)}>Далее</button>}
      {!results && ready > 0 && <button className={s.confirm} disabled={action.busy || !ac.data || !cats.data} onClick={() => void action.run(async () => {
        controller.current = new AbortController();
        const signal = controller.current.signal;
        const fresh = await preview(file, map, ac.data!, cats.data!, signal);
        if (signal.aborted) return;
        if (fresh.some((r, i) => r.state !== rows[i].state || r.reason !== rows[i].reason)) {
          read.retry();
          throw Error('Совпадения изменились. Проверьте обновлённый список перед записью.');
        }
        set(fresh);
        try {
          await commitImport(fresh, row => set(prev => {
            const next = prev!.slice();
            next[row.index] = row;
            return next;
          }), signal);
        } finally { ac.retry(); }
      })}>Импортировать · {ready}</button>}
    </>}
  </section>;
}
