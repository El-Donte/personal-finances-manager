import { Card } from '../../UI/Card';
import type { FinancialSummary as Summary } from '../../Types/dashboard';
import DollarSign from '../../../assets/DollarSign.svg';
import TrendingUp from '../../../assets/TrendingUp.svg';
import TrendingDown from '../../../assets/TrendingDown.svg';
import styles from './Styles.module.scss';
export function FinancialSummary({ data }: { data: Summary }) {
  const cards = [
    { title: 'Общий баланс', value: data.balance, icon: DollarSign },
    { title: 'Доходы', value: data.income, icon: TrendingUp },
    { title: 'Расходы', value: data.expense, icon: TrendingDown },
  ];
  return (
    <div className={styles.cardContainer}>
      {cards.map((card) => (
        <Card key={card.title} className={styles.card}>
          <img src={card.icon} alt="" className={styles.cardIcon} />
          <h3 className={styles.cardTitle}>{card.title}</h3>
          <p className={styles.cardBalance}>
            {card.value.toLocaleString('ru-RU')}
          </p>
        </Card>
      ))}
    </div>
  );
}
