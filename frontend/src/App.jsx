import React, { useLayoutEffect, useState } from 'react';
import './App.css';
import Calendar from './Calendar.jsx';

function App() {
  const [theme, setTheme] = useState(() => (
    localStorage.getItem('tempora-theme') === 'light' ? 'light' : 'dark'
  ));

  useLayoutEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem('tempora-theme', theme);
    document.querySelector('meta[name="theme-color"]')?.setAttribute(
      'content',
      theme === 'light' ? '#f7f6f2' : '#0f1327',
    );
  }, [theme]);

  return (
    <div className="App" data-theme={theme}>
      <Calendar theme={theme} onThemeChange={setTheme} />
    </div>
  );
}

export default App;
