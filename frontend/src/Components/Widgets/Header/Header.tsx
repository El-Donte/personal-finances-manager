import type { JSX } from 'react/jsx-runtime';
import styles from './Styles.module.scss';
import { memo } from 'react';
import logo from '../../../assets/Logo.svg';

function HeaderComponent(): JSX.Element {
  return (
    <header className={styles.header}>
      <h1 className={styles.head}>Учёт финансов</h1>
      <div className={styles.logoContainer}>
        <img src={logo} alt="Логотип" className={styles.logo} />
      </div>
    </header>
  );
}

export const Header = memo(HeaderComponent);
