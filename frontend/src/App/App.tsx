import { lazy } from 'react';
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
const AnaliticsPage = lazy(() =>
  import('../Components/Pages/Analitics').then((module) => ({
    default: module.AnaliticsPage,
  })),
);
const MainPage = lazy(() =>
  import('../Components/Pages/Main').then((module) => ({
    default: module.MainPage,
  })),
);
const AccountsPage = lazy(() =>
  import('../Components/Pages/Accounts').then((module) => ({
    default: module.AccountsPage,
  })),
);
const BudgetPage = lazy(() =>
  import('../Components/Pages/Budget').then((module) => ({
    default: module.BudgetPage,
  })),
);
const OperationsPage = lazy(() =>
  import('../Components/Pages/Operations').then((module) => ({
    default: module.OperationsPage,
  })),
);
const ImportPage = lazy(() =>
  import('../Components/Pages/Import').then((module) => ({
    default: module.ImportPage,
  })),
);
import '../Styles/index.scss';
import { MainLayout } from '../Components/Layouts/MainLayout';

function AppComponent() {
  return (
    <BrowserRouter>
      <Routes>
        <Route element={<MainLayout />}>
          <Route path="/" element={<MainPage />} />
          <Route path="/operations" element={<OperationsPage />} />
          <Route path="/accounts" element={<AccountsPage />} />
          <Route path="/budget" element={<BudgetPage />} />
          <Route path="/import" element={<ImportPage />} />
          <Route path="/analytics" element={<AnaliticsPage />} />
          <Route path="/analitics" element={<Navigate to="/analytics" replace />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </Routes>
    </BrowserRouter>
  );
}

export const App = AppComponent;
