import { useLedger, useRead } from '../../Hooks/useFinance';
import { operations } from '../../Services/operations';
import { signed, title } from '../../Services/finance';
import { rub } from '../../Services/values';
import { Report } from '../../Widgets/Report';
import { Feed } from '../../Widgets/Notifications/Feed';
import { RecentOperations } from '../../Widgets/RecentOperations/RecentOperations';
import { Status } from '../../UI/Status';
import styles from './Styles.module.scss';
export function MainPage() {
  const { day, ac, recent } = useLedger();
  const last = useRead(day, s => operations({ date_to: day }, 5, 0, s));
  const active = ac.data?.filter(a => !a.is_archived);
  return <div className={styles.mainPage}>
    <Report home />
    <section className="sheet">
      <h3>Активные счета сегодня</h3>
      <Status read={ac} label="Счета" />
      {active?.length === 0 && 'Нет активных счетов'}
      {active?.map(a => <p key={a.id} className="row">{a.name} <b>{rub(a.balance)}</b></p>)}
    </section>
    <div className={styles.tablesContainer}>
      <Status read={last} label="Операции" />
      {last.data && <RecentOperations data={last.data.operations.map(e => ({ id: e.id, name: title(e), amount: signed(e) }))} />}
      <Feed recent={recent} />
    </div>
  </div>;
}
