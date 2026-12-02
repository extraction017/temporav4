import React, { useLayoutEffect, useState } from 'react';
import './App.css';
import Calendar from './Calendar.jsx';

function App() {
  const [theme, setTheme] = useState(() => {
    const saved = localStorage.getItem('tempora-theme');
    return saved === 'light' || saved === 'dark'
      ? saved
      : window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  });

  useLayoutEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem('tempora-theme', theme);
    document.querySelector('meta[name="theme-color"]')?.setAttribute(
      'content',
      getComputedStyle(document.documentElement).getPropertyValue('--paper').trim(),
    );
  }, [theme]);

  return (
    <div className="App" data-theme={theme}>
      <Calendar theme={theme} onThemeChange={setTheme} />
    </div>
  );
}

export default App;
