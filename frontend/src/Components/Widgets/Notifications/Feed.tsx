import type { useDashboard } from '../../Hooks/useFinance';
import { Status } from '../../UI/Status';
import { rub, dateLabel } from '../../Services/values';
import { Notifications } from './Notifications';
export function Feed({ recent }: { recent: ReturnType<typeof useDashboard>['recent']; }) {
  return <><Status read={recent} label="Сверки" />
    {recent.data && <Notifications data={recent.data.reconciliations.map(c => ({
      id: c.id, type: c.status === 'matched' ? 'success' : 'info',
      title: c.account_name + ' · ' + dateLabel(c.reconciliation_date),
      description: c.status === 'matched' ? 'Остатки совпадают' : 'Расхождение ' + rub(c.difference)
    }))} />}</>;
}
