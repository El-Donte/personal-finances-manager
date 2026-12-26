import { useDashboard } from '../../Hooks/useFinance';
import { Notifications } from '../../Widgets/Notifications/Notifications';
import { Suspense } from 'react';
import type { JSX } from 'react';
import styles from './Styles.module.scss';
import { Header } from '../../Widgets/Header';
import { LeftLinks } from '../../Widgets/LeftLinks';
import { Outlet, useLocation } from 'react-router-dom';

import MainIcon from '../../../assets/Main.svg';
import OperationsIcon from '../../../assets/Operations.svg';
import AccountsIcon from '../../../assets/Accounts.svg';
import BudgetIcon from '../../../assets/Budget.svg';
import ImportIcon from '../../../assets/Import.svg';
import NotificationIcon from '../../../assets/Notifications.svg';
import AnaliticsIcon from '../../../assets/Analitics.svg';
import Avatar from '../../../assets/Avatar.png';

const links = [
  { name: 'Главная', link: '/', logo: MainIcon },
  { name: 'Операции', link: '/operations', logo: OperationsIcon },
  { name: 'Мои счета', link: '/accounts', logo: AccountsIcon },
  { name: 'Бюджет', link: '/budget', logo: BudgetIcon },
  { name: 'Аналитика', link: '/analitics', logo: AnaliticsIcon },
  { name: 'Импорт', link: '/import', logo: ImportIcon },
];

function MainLayoutComponent(): JSX.Element {
  const location = useLocation();
  const dashboard = useDashboard();
  const path = location.pathname.replace(/\/$/, '') || '/';
  const title =
    path === '/import'
      ? 'Импорт Excel/CSV'
      : links.find((item) => item.link === path)?.name;

  return (
    <div className={styles.container}>
      <aside className={styles.leftLinks}>
        <Header />
        <LeftLinks links={links} />
        <div className={styles.userInfo}>
          <img src={Avatar} alt="Аватар" className={styles.avatar} />
          <h2 className={styles.userName}>Смирнов Д.С.</h2>
        </div>
      </aside>

      <main className={styles.mainContent}>
        <div className={styles.pageHeader}>
          <h1 className={styles.pageTitle}>{title}</h1>

          <button popoverTarget="alerts" className={styles.notificationButton}>
            <img
              src={NotificationIcon}
              alt="Уведомления"
              className={styles.notificationIcon}
            />
          </button>
          <section
            id="alerts"
            popover="auto"
            className={styles.popup}
            aria-label="Уведомления"
          >
            <button
              aria-label="Закрыть"
              popoverTarget="alerts"
              popoverTargetAction="hide"
            >
              ×
            </button>
            {dashboard.data ? (
              <Notifications data={dashboard.data.notifications} />
            ) : (
              <p>{dashboard.error ?? 'Загрузка…'}</p>
            )}
          </section>
        </div>
        {dashboard.error && (
          <p role="alert">
            {dashboard.error}{' '}
            <button onClick={dashboard.refresh}>Обновить</button>
          </p>
        )}
        <Suspense fallback={<p role="status">Загрузка…</p>}>
          <Outlet context={dashboard} />
        </Suspense>
      </main>
    </div>
  );
}

export const MainLayout = MainLayoutComponent;
