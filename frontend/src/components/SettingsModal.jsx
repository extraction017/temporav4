import { useEffect, useState } from 'react';
import axios from 'axios';
import { API_BASE_URL } from '../utils/constants';
import Dialog from './Dialog';
import FormField from './FormField';

const weekdays = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];

function PersonalizationSettings() {
  const [profile, setProfile] = useState(null);
  const [pending, setPending] = useState(false);
  const [confirmReset, setConfirmReset] = useState(false);
  const [error, setError] = useState('');
  const url = `${API_BASE_URL}/personalization`;
  useEffect(() => {
    const request = new AbortController();
    axios.get(url, { signal: request.signal }).then(({ data }) => setProfile(data)).catch(failure => {
      if (!axios.isCancel(failure)) setError('Could not load personalization.');
    });
    return () => request.abort();
  }, [url]);

  const update = async change => {
    setPending(true);
    setError('');
    if ('enabled' in change) setProfile({ ...profile, enabled: change.enabled });
    try {
      const { data } = await axios.put(url, change);
      setProfile(data);
      setConfirmReset(false);
    } catch (failure) {
      setProfile(profile);
      setError(failure.response?.data?.error || 'Could not save personalization.');
    } finally {
      setPending(false);
    }
  };

  return <section className="settings-section">
    <h3>Personalization</h3>
    <label className="check-label">
      <input type="checkbox" checked={Boolean(profile?.enabled)} disabled={pending || !profile}
        onChange={event => void update({ enabled: event.target.checked })} />
      Learn from effort reports and time choices
    </label>
    <p className="task-meta">Learns from new reports and choices while enabled. Turning it off pauses learning and suggestions.</p>
    {profile?.enabled && <>
      <p className="task-meta">{profile.duration_reports} effort reports · {profile.time_choices} time choices</p>
      {profile.block_reports > 0 && <p className="task-meta">{profile.block_reports} manually sized work blocks reported</p>}
      {Object.entries(profile.preferred_periods).map(([category, { period, count }]) => (
        <p className="task-meta" key={category}>{category} · {period} · {count} choices</p>
      ))}
      {Object.entries(profile.preferred_weekdays).map(([category, { weekday, count }]) => (
        <p className="task-meta" key={`weekday-${category}`}>{category} · {weekdays[weekday]} · {count} choices</p>
      ))}
      {Object.entries(profile.typical_blocks).map(([category, { minutes, count }]) => (
        <p className="task-meta" key={`block-${category}`}>{category} · {minutes} min blocks · {count} reports</p>
      ))}
      {confirmReset ? <>
        <p>Start learning from future reports and choices? Your work history is kept.</p>
        <button type="button" className="quiet-button" disabled={pending}
          onClick={() => void update({ reset: true })}>Reset personalization</button>
        <button type="button" className="quiet-button" disabled={pending} onClick={() => setConfirmReset(false)}>Keep learning history</button>
      </> : <button type="button" className="quiet-button" disabled={pending}
        onClick={() => setConfirmReset(true)}>Reset learning</button>}
    </>}
    {error && <p className="work-error" role="alert">{error}</p>}
  </section>;
}

export default function SettingsModal({ isOpen, preferences, theme, onThemeChange, onPreferenceChange, onSave, onClose, busy, onSetup }) {
  if (!isOpen || !preferences) return null;
  const week = preferences.availability;
  const updateDay = (day, windows) => {
    onPreferenceChange('availability', week.map((value, index) => index === day ? windows : value));
  };
  return (
    <Dialog title="Preferences" className="settings-dialog" onClose={() => !busy && onClose()}>
      <form className="work-form settings-form" onSubmit={event => { event.preventDefault(); onSave(); }}>
        <section className="settings-section">
          <h3>Appearance</h3>
          <div className="theme-choice" role="group" aria-label="Color theme">
            {['light', 'dark'].map(mode => <button key={mode} type="button" aria-pressed={theme === mode}
              onClick={() => onThemeChange(mode)}>{mode === 'light' ? 'Light' : 'Dark'}</button>)}
          </div>
        </section>
        <p>Calendar and planning time zone is Europe/Berlin.</p>
        <button type="button" className="quiet-button" disabled={busy} onClick={onSetup}>Set up Tempora</button>
        <section className="settings-section availability-settings">
          <h3>Weekly availability</h3>
          <button type="button" className="quiet-button copy-availability"
            onClick={() => onPreferenceChange('availability', week.map((day, index) => index < 5 ? week[0] : day))}>
            Copy Monday to weekdays
          </button>
          {week.map((windows, day) => <fieldset className="availability-day" key={weekdays[day]}>
            <legend>{weekdays[day]}</legend>
            {!windows.length && <span className="availability-empty">Unavailable</span>}
            {windows.map(([start, end], index) => <div className="availability-window" key={index}>
              {[start, end].map((time, field) => <input key={field} type="time" required value={time}
                aria-label={`${weekdays[day]} ${field === 0 ? 'start' : 'end'} ${index + 1}`}
                onChange={event => updateDay(day, windows.map((value, row) =>
                  row === index ? value.map((part, column) => column === field ? event.target.value : part) : value
                ))} />)}
              <button type="button" className="quiet-button" aria-label={`Remove ${weekdays[day]} window ${index + 1}`}
                onClick={() => updateDay(day, windows.filter((_, row) => row !== index))}>×</button>
            </div>)}
            <button type="button" className="quiet-button availability-add"
              onClick={() => updateDay(day, [...windows, windows.length ? ['', ''] : ['09:00', '17:00']])}>Add window</button>
          </fieldset>)}
        </section>
        <section className="settings-section">
          <h3>Protected sleep hours</h3>
          <div className="work-form-grid">
            <FormField label="Bedtime" type="time" value={preferences.sleep_start} onChange={event => onPreferenceChange('sleep_start', event.target.value)} required />
            <FormField label="Wake time" type="time" value={preferences.sleep_end} onChange={event => onPreferenceChange('sleep_end', event.target.value)} required />
          </div>
        </section>
        <FormField label="Scheduling interval" type="select" value={preferences.round_to_minutes}
          onChange={event => onPreferenceChange('round_to_minutes', Number(event.target.value))}
          options={[5, 10, 15, 30].map(value => ({ value, label: `${value} minutes` }))} />
        <section className="settings-section">
          <h3>Workload</h3>
          <div className="work-form-grid">
            <FormField label="Daily work limit (minutes)" type="number" min={1}
              placeholder="No limit" value={preferences.daily_work_minutes ?? ''}
              onChange={event => onPreferenceChange('daily_work_minutes', event.target.value === '' ? null : Number(event.target.value))} />
            <FormField label="Transition buffer (minutes)" type="number" min={0} value={preferences.transition_minutes}
              onChange={event => onPreferenceChange('transition_minutes', Number(event.target.value))} />
          </div>
          <label className="check-label"><input type="checkbox" checked={preferences.group_context}
            onChange={event => onPreferenceChange('group_context', event.target.checked)} />Group similar tasks</label>
          <label className="check-label"><input type="checkbox" checked={preferences.balance_workload}
            onChange={event => onPreferenceChange('balance_workload', event.target.checked)} />Spread work across days</label>
        </section>
        <PersonalizationSettings />
        <footer className="dialog-actions">
          <button type="button" className="quiet-button" onClick={onClose}>Cancel</button>
          <button type="submit" className="primary-button" disabled={busy}>{busy ? 'Saving…' : 'Save preferences'}</button>
        </footer>
      </form>
    </Dialog>
  );
}
