import React from 'react';
import './GuideModal.css';

const sections = [
  {
    heading: 'Plan your week',
    content: 'Use the date controls to move between weeks and switch between day, week, and month views. Events already in the calendar remain visible while you plan.',
  },
  {
    heading: 'Keep commitments fixed',
    content: 'Create an event for something that happens at a set time. Use the event menu to edit, lock, or remove it. Locked events cannot be moved.',
  },
  {
    heading: 'Make room for flexible work',
    content: 'Add a task from the Tasks panel with its duration and deadline. Preview suggestions before applying any schedule changes; fixed and locked events stay in place.',
  },
  {
    heading: 'Useful shortcuts',
    content: 'Press F to add an event, R for a repeating event, T for a task, S for preferences, Ctrl+K to search, Ctrl+Z to undo, and Escape to close an open panel.',
  },
];

export default function GuideModal({ isOpen, onClose }) {
  if (!isOpen) return null;

  return (
    <div className="guide-modal-overlay" onClick={onClose}>
      <section
        className="guide-modal-content"
        role="dialog"
        aria-modal="true"
        aria-labelledby="guide-title"
        onClick={event => event.stopPropagation()}
      >
        <header className="guide-modal-header">
          <div>
            <p className="guide-eyebrow">Tempora</p>
            <h2 id="guide-title">Planning guide</h2>
          </div>
          <button type="button" className="guide-close-btn" onClick={onClose} aria-label="Close guide">×</button>
        </header>

        <div className="guide-modal-body">
          {sections.map(section => (
            <section key={section.heading} className="guide-section">
              <h3>{section.heading}</h3>
              <p>{section.content}</p>
            </section>
          ))}
        </div>

        <footer className="guide-modal-footer">
          <button type="button" className="guide-btn" onClick={onClose}>Done</button>
        </footer>
      </section>
    </div>
  );
}
