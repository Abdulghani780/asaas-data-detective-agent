import './asaas-ui/styles/index.css';
import './styles/app.css';
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter } from 'react-router-dom';
import { Ambient, ToastProvider, startIconPress } from './asaas-ui';
import App from './App.tsx';
import WorkspaceBoundary from './components/WorkspaceBoundary';

startIconPress();

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BrowserRouter>
      <ToastProvider>
        <Ambient />
        <WorkspaceBoundary>
          <App />
        </WorkspaceBoundary>
      </ToastProvider>
    </BrowserRouter>
  </StrictMode>,
);
