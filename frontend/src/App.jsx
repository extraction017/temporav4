import React from "react";
import "./App.css";
import Calendar from "./Calendar.jsx";
import logo from "/tempora_logo.jpg";

function App() {
  return (
    <div className="App" data-color-scheme="dark">
      <header className="App-header">
        <div className="brand">
          <img src={logo} alt="" className="app-logo" />
          <h1>tempora<span>.</span></h1>
        </div>
        <div className="workspace-context">Make room for what matters</div>
      </header>
      <Calendar />
    </div>
  );
}

export default App;
