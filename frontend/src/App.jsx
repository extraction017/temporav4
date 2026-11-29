import React from "react";
import "./App.css";
import Calendar from "./Calendar.jsx";
import logo from "/tempora_logo.jpg";

function App() {
  return (
    <div className="App">
      <header className="App-header">
        <div className="brand">
          <img src={logo} alt="" className="app-logo" />
          <h1>Tempora</h1>
        </div>
        <div className="workspace-context">Calendar</div>
      </header>
      <Calendar />
    </div>
  );
}

export default App;
