import { Card } from '../../UI/Card';
import type { Notification } from '../../Types/dashboard';
import CircleCheck from '../../../assets/CircleCheck.svg';
import InformationCircleIcon from '../../../assets/InformationCircleIcon.svg';
import styles from './Styles.module.scss';
const icons = { success: CircleCheck, info: InformationCircleIcon };
export function Notifications({ data }: { data: Notification[] }) {
  return (
    <Card className={styles.notificationCard}>
      <h3 className={styles.tableTitle}>Уведомления</h3>
      {!data.length && <p>Нет уведомлений</p>}
      {data.map((item) => (
        <div className={styles.notificationsElement} key={item.id}>
          <img
            className={styles.notificationIcon}
            src={icons[item.type]}
            alt=""
          />
          <h4 className={styles.notificationTitle}>{item.title}</h4>
          <p className={styles.notificationDescription}>{item.description}</p>
        </div>
      ))}
    </Card>
  );
}
