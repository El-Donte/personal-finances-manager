import { rub } from '../../Services/values';
import { Card } from '../../UI/Card';
import type { Operation } from '../../Types/dashboard';
import styles from './Styles.module.scss';
export function RecentOperations({ data }: { data: Operation[]; }) {
  return (
    <Card className={styles.lastOperationsCard}>
      <h3 className={styles.tableTitle}>Последние операции</h3>
      {!data.length && <p>Нет операций</p>}
      {data.map((item) => (
        <div className={styles.operationElement} key={item.id}>
          <p className={styles.operationName}>{item.name}</p>
          <p
            className={`${styles.operationAmount} ${item.amount < 0 ? styles.expense : item.amount > 0 ? styles.income : ''}`}
          >
            {item.amount > 0 ? '+' : ''}
            {rub(item.amount)}
          </p>
        </div>
      ))}
    </Card>
  );
}
