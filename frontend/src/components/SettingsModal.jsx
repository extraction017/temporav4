import React from 'react';
import FormField from './FormField';

/**
 * SettingsModal Component
 * Modal for configuring user preferences (sleep hours, work hours, time rounding)
 * 
 * @param {boolean} isOpen - Whether the settings modal is open
 * @param {object} preferences - Current user preferences
 * @param {function} onPreferenceChange - Handler for preference changes
 * @param {function} onSave - Handler for saving preferences
 * @param {function} onClose - Handler for closing the modal
 */
const SettingsModal = ({
  isOpen,
  preferences,
  theme,
  onThemeChange,
  onPreferenceChange,
  onSave,
  onClose
}) => {
  if (!isOpen) return null;

  return (
    <div className="settings-overlay" onClick={onClose}>
      <section
        className="settings-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="settings-title"
        onClick={(e) => e.stopPropagation()}
      >
        <header className="settings-header">
          <div>
            <p className="settings-eyebrow">Tempora</p>
            <h2 id="settings-title">Preferences</h2>
          </div>
          <button type="button" className="settings-close" onClick={onClose} aria-label="Close preferences">×</button>
        </header>

        <section className="settings-section theme-section" aria-labelledby="theme-heading">
          <div>
            <h3 id="theme-heading">Appearance</h3>
            <p className="settings-description">Choose the look that works best for you.</p>
          </div>
          <div className="theme-choice" role="group" aria-label="Color theme">
            <button
              type="button"
              aria-pressed={theme === 'light'}
              onClick={() => onThemeChange('light')}
            >
              Light
            </button>
            <button
              type="button"
              aria-pressed={theme === 'dark'}
              onClick={() => onThemeChange('dark')}
            >
              Dark
            </button>
          </div>
        </section>
        
        <div className="settings-section">
          <h3>Sleep hours</h3>
          <p className="settings-description">Events will not be scheduled during these hours</p>
          <div className="settings-row">
            <FormField
              label="Bedtime"
              type="time"
              value={preferences.sleep_start}
              onChange={(e) => onPreferenceChange('sleep_start', e.target.value)}
            />
            <FormField
              label="Wake Time"
              type="time"
              value={preferences.sleep_end}
              onChange={(e) => onPreferenceChange('sleep_end', e.target.value)}
            />
          </div>
        </div>

        <div className="settings-section">
          <h3>Work hours</h3>
          <p className="settings-description">Preferred hours for scheduling events</p>
          <div className="settings-row">
            <FormField
              label="Work Start"
              type="time"
              value={preferences.work_start}
              onChange={(e) => onPreferenceChange('work_start', e.target.value)}
            />
            <FormField
              label="Work End"
              type="time"
              value={preferences.work_end}
              onChange={(e) => onPreferenceChange('work_end', e.target.value)}
            />
          </div>
        </div>

        <div className="settings-section">
          <h3>Time rounding</h3>
          <p className="settings-description">Round event times to nearest interval</p>
          <div className="settings-row">
            <label className="form-label">
              Round To
              <select 
                className="form-input"
                value={preferences.round_to_minutes}
                onChange={(e) => onPreferenceChange('round_to_minutes', parseInt(e.target.value))}
              >
                <option value={5}>5 minutes (:00, :05, :10, :15...)</option>
                <option value={10}>10 minutes (:00, :10, :20, :30...)</option>
                <option value={15}>15 minutes (:00, :15, :30, :45)</option>
                <option value={30}>30 minutes (:00, :30)</option>
              </select>
            </label>
          </div>
        </div>

        <div className="settings-buttons">
          <button type="button" className="btn-primary" onClick={onSave}>Save preferences</button>
          <button type="button" className="btn-secondary" onClick={onClose}>Cancel</button>
        </div>
      </section>
    </div>
  );
};

export default SettingsModal;
