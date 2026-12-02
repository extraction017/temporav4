import Dialog from './Dialog';
import FormField from './FormField';

export default function SettingsModal({ isOpen, preferences, theme, onThemeChange, onPreferenceChange, onSave, onClose, busy }) {
  if (!isOpen) return null;
  return (
    <Dialog title="Preferences" onClose={() => !busy && onClose()}>
      <form className="work-form settings-form" onSubmit={event => { event.preventDefault(); onSave(); }}>
        <section className="settings-section">
          <h3>Appearance</h3>
          <div className="theme-choice" role="group" aria-label="Color theme">
            {['light', 'dark'].map(mode => <button key={mode} type="button" aria-pressed={theme === mode}
              onClick={() => onThemeChange(mode)}>{mode === 'light' ? 'Light' : 'Dark'}</button>)}
          </div>
        </section>
        {[
          ['Work hours', 'Work starts', 'work_start', 'Work ends', 'work_end'],
          ['Protected sleep hours', 'Bedtime', 'sleep_start', 'Wake time', 'sleep_end'],
        ].map(([label, start, startKey, end, endKey]) => <section key={label} className="settings-section">
          <h3>{label}</h3>
          <div className="work-form-grid">
            <FormField label={start} type="time" value={preferences[startKey]} onChange={event => onPreferenceChange(startKey, event.target.value)} required />
            <FormField label={end} type="time" value={preferences[endKey]} onChange={event => onPreferenceChange(endKey, event.target.value)} required />
          </div>
        </section>)}
        <FormField label="Scheduling interval" type="select" value={preferences.round_to_minutes}
          onChange={event => onPreferenceChange('round_to_minutes', Number(event.target.value))}
          options={[5, 10, 15, 30].map(value => ({ value, label: `${value} minutes` }))} />
        <footer className="dialog-actions">
          <button type="button" className="quiet-button" onClick={onClose}>Cancel</button>
          <button type="submit" className="primary-button" disabled={busy}>{busy ? 'Saving?' : 'Save preferences'}</button>
        </footer>
      </form>
    </Dialog>
  );
}
