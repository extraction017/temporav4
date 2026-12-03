import React from 'react';
import { createRoot } from 'react-dom/client';
import { Toaster } from 'react-hot-toast';
import axios from 'axios';
import './index.css';
import App from './App.jsx';

axios.defaults.timeout = 15000;

createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <App />
    <Toaster
      position="top-center"
      toastOptions={{
        duration: 3000,
        style: {
          background: 'var(--paper)',
          color: 'var(--ink)',
          border: '1px solid var(--line)',
          borderRadius: '8px',
          boxShadow: 'var(--shadow)',
          pointerEvents: 'none',
          fontSize: '13px',
        },
        success: {
          duration: 3000,
          iconTheme: {
            primary: 'var(--jade)',
            secondary: 'var(--paper)',
          },
        },
        error: {
          duration: 4000,
          iconTheme: {
            primary: 'var(--danger-ink)',
            secondary: 'var(--paper)',
          },
        },
      }}
    />
  </React.StrictMode>
);
