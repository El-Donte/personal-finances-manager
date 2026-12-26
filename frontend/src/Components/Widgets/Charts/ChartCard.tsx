import type { ReactNode } from 'react';
import { Card } from '../../UI/Card';
import styles from './Styles.module.scss';
export function ChartCard({
  title,
  children,
}: {
  title: string;
  children: ReactNode;
}) {
  return (
    <Card className={styles.chartCard}>
      <h3 className={styles.chartTitle}>{title}</h3>
      <div className={styles.chartWrapper}>{children}</div>
    </Card>
  );
}
