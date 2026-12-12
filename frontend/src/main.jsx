import React from 'react';
import ReactDOM from 'react-dom/client';
import { BrowserRouter } from 'react-router-dom';
import App from './App';
import { AppDataProvider } from './appdata';
import { PeriodProvider } from './period';
import { initTheme } from './theme';
import './styles.css';

initTheme();

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <BrowserRouter>
      <AppDataProvider>
        <PeriodProvider>
          <App />
        </PeriodProvider>
      </AppDataProvider>
    </BrowserRouter>
  </React.StrictMode>,
);
