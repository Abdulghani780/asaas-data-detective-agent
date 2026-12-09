import { lazy, Suspense } from 'react';
import { Navigate, Route, Routes } from 'react-router-dom';
import { PageSkeleton } from './asaas-ui/ui/Skeleton';

const HomePage = lazy(() => import('./pages/HomePage'));

/** Routes only. Pages are lazy-loaded; the workspace hook owns all data state. */
export default function App() {
  return (
    <Suspense fallback={<main className="container"><PageSkeleton /></main>}>
      <Routes>
        <Route path="/" element={<HomePage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Suspense>
  );
}
