import styles from './Styles.module.scss';

type CardProps = {
  children: React.ReactNode;
  className?: string;
};

function CardComponent({ children, className }: CardProps) {
  return <div className={`${styles.card} ${className || ''}`}>{children}</div>;
}

export const Card = CardComponent;
