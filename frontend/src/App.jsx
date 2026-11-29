import React from "react";
import "./App.css";
import Calendar from "./Calendar.jsx";
import logo from "/tempora_logo.jpg";

function App() {
  return (
    <div className="App">
      <header className="App-header">
        <img src={logo} alt="Tempora Logo" className="app-logo" />
        <div>
          <h1>Tempora</h1>
          <p>Plan the week</p>
        </div>
      </header>
      <Calendar />
    </div>
  );
}

export default App;
