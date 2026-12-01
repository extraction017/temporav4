import React from 'react';
import { createRoot } from 'react-dom/client';
import { Toaster } from 'react-hot-toast';
import './index.css';
import App from './App.jsx';  // Updated to .jsx and named import style (optional, but matches Vite default)

createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <App />
    <Toaster 
      position="bottom-right"
      toastOptions={{
        duration: 3000,
        style: {
          background: 'var(--paper)',
          color: 'var(--ink)',
          border: '1px solid var(--line)',
          borderRadius: '12px',
          boxShadow: 'var(--shadow-soft)',
        },
        success: {
          duration: 3000,
          iconTheme: {
            primary: '#78c9a7',
            secondary: '#fff',
          },
        },
        error: {
          duration: 4000,
          iconTheme: {
            primary: '#f09579',
            secondary: '#fff',
          },
        },
      }}
    />
  </React.StrictMode>
);
