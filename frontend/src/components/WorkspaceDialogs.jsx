import { useEffect, useState } from 'react';
import axios from 'axios';
import Dialog from './Dialog';
import FormField from './FormField';
import { API_BASE_URL, SCHEDULE_TIME_ZONE } from '../utils/constants';
import { handleAPIError } from '../utils/eventHelpers';

const clock = new Intl.DateTimeFormat(undefined, { timeStyle: 'short', timeZone: SCHEDULE_TIME_ZONE });
const berlinDate = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short', timeZone: SCHEDULE_TIME_ZONE });

export function SetupDialog({ onClose, onConfigure, onSkip, busy }) {
  return <Dialog title="Set up Tempora" onClose={onClose}>
    <div className="dialog-body work-form">
      <p>Add events at fixed times. Give flexible tasks an estimate and update their remaining effort as you go.</p>
      <p>Review proposed work blocks before applying them. Lock blocks to keep their times and report actual effort after working.</p>
      <p>Set weekly availability, sleep and planning preferences. Work limits and local learning are optional.</p>
      <p>Tempora uses Europe/Berlin time.</p>
      <footer className="dialog-actions">
        <button type="button" className="quiet-button" disabled={busy} onClick={onSkip}>Skip for now</button>
        <button type="button" className="primary-button" disabled={busy} onClick={onConfigure}>Configure preferences</button>
      </footer>
    </div>
  </Dialog>;
}

export function ReminderDialog({ settings, saveSettings, onClose }) {
  const [values, setValues] = useState(() => ({
    reminders: settings?.reminders ?? false, lead_minutes: settings?.lead_minutes ?? 15,
    quiet_start: settings?.quiet_start ?? '', quiet_end: settings?.quiet_end ?? '',
    show_titles: settings?.show_titles ?? false,
  }));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const put = (field, value) => setValues(old => ({ ...old, [field]: value }));
  return <Dialog title="Reminders" onClose={() => !busy && onClose()}>
    <form className="dialog-body work-form" onSubmit={async event => {
      event.preventDefault();
      setBusy(true);
      setError('');
      try {
        await saveSettings({ ...values, lead_minutes: Number(values.lead_minutes),
          quiet_start: values.quiet_start || null, quiet_end: values.quiet_end || null });
        onClose();
      } catch (failure) {
        setError(handleAPIError(failure, 'save reminders'));
      } finally {
        setBusy(false);
      }
    }}>
      <p>Get in-app reminders for upcoming commitments and work, deadlines, unconfirmed blocks, and planning disruptions while the Tempora tab is visible.</p>
      <label className="check-label"><input type="checkbox" checked={values.reminders}
        onChange={event => put('reminders', event.target.checked)} /> Enable reminders</label>
      <FormField label="Lead time in minutes" type="number" value={values.lead_minutes} min={5} max={120} required
        onChange={event => put('lead_minutes', event.target.value)} />
      <fieldset className="work-form-grid">
        <legend>Quiet hours (Europe/Berlin)</legend>
        <FormField label="Quiet hours start" type="time" value={values.quiet_start}
          onChange={event => put('quiet_start', event.target.value)} />
        <FormField label="Quiet hours end" type="time" value={values.quiet_end}
          onChange={event => put('quiet_end', event.target.value)} />
      </fieldset>
      <label className="check-label"><input type="checkbox" checked={values.show_titles}
        onChange={event => put('show_titles', event.target.checked)} /> Show task and event titles in reminders</label>
      {error && <p className="work-error" role="alert">{error}</p>}
      <footer className="dialog-actions">
        <button type="button" className="quiet-button" disabled={busy} onClick={onClose}>Cancel</button>
        <button className="primary-button" disabled={busy}>Save reminders</button>
      </footer>
    </form>
  </Dialog>;
}

export function ReviewAttention({ entries, onTask }) {
  if (!entries.length) return null;
  return <section className="review-section">
    <h3>Deadlines and disruptions</h3>
    <ul className="task-rows review-list">
      {entries.map(task => <li key={task.id}>
        <button type="button" className="task-title" onClick={() => onTask(task.id)}>{task.title}</button>
        <span className="task-meta">
          {task.milestone && 'Milestone · '}{task.remaining_minutes} min remaining
          {task.deadline && ` · Due ${/(?:Z|[+-]\d\d:\d\d)$/.test(task.deadline)
            ? berlinDate.format(new Date(task.deadline)) : task.deadline.slice(0, 16).replace('T', ' ')}`}
          {task.disrupted && ' · Planning needs review'}
        </span>
      </li>)}
    </ul>
  </section>;
}

export function DayReview({ date, onClose, onEvent, onTask, onPlan, onRemaining }) {
  const [result, setResult] = useState(null);
  const [error, setError] = useState('');
  const [day, setDay] = useState(date);
  useEffect(() => {
    const request = new AbortController();
    axios.get(`${API_BASE_URL}/day-review`, { params: { date: day }, signal: request.signal })
      .then(({ data }) => { setResult(data); setError(''); })
      .catch(failure => { if (!axios.isCancel(failure)) setError(handleAPIError(failure, 'load the day')); });
    return () => request.abort();
  }, [day]);
  const info = result?.date === day ? result : null;
  const work = info?.work;
  return <Dialog title="Daily review" onClose={onClose}>
    <div className="dialog-body work-form">
      <FormField label="Review date" type="date" value={day} onChange={event => {
        if (event.target.value) { setDay(event.target.value); setError(''); }
      }} />
      {!info && !error && <p role="status">Loading the day…</p>}
      {error && <p className="work-error" role="alert">{error}</p>}
      {info && <>
        <p>{Math.round(work.planned_minutes)} min planned · {work.actual_minutes == null ? 'No dated effort reported' : `${work.actual_minutes} min actual`}</p>
        <p>{work.completed_tasks} tasks complete · {work.missed_blocks} blocks missed · {work.unconfirmed_blocks} unconfirmed</p>
        {work.unattributed_minutes > 0 && <p>{work.unattributed_minutes} min from task totals without a work date</p>}
        <ul className="task-rows review-list" aria-label="Calendar entries">
          {info.events.map(event => <li key={event.id}>
            <button type="button" className="task-title" onClick={() => onEvent(event)}>{event.title}</button>
            <span className="task-meta">{event.all_day ? 'All day' : event.start.slice(11, 16)}
              {event.type === 'floating' ? ` · ${({
                completed: 'Work reported', missed: 'Missed', planned: 'Planned',
                in_progress: 'In progress', unconfirmed: 'Awaiting a report',
              })[event.review_state]}` : ' · Commitment'}
            </span>
          </li>)}
        </ul>
        {info.events.length === 0 && <p>No calendar entries for this day.</p>}
        <ReviewAttention entries={info.attention} onTask={onTask} />
        <p>{info.capacity.minutes} min available for planning
          {info.capacity.minutes > 0 && info.capacity.windows.length > 0 &&
            ` · Next opening ${clock.format(new Date(info.capacity.windows[0][0]))}`}
        </p>
        <footer className="dialog-actions">
          <button type="button" className="quiet-button" onClick={onRemaining}>View {info.remaining_tasks} open tasks</button>
          <button type="button" className="primary-button" onClick={onPlan}>Review a plan</button>
        </footer>
      </>}
    </div>
  </Dialog>;
}

export function RuntimeDialog({ onClose }) {
  const [runtime, setRuntime] = useState(null);
  const [error, setError] = useState('');
  const [exiting, setExiting] = useState(false);
  const [exited, setExited] = useState(false);
  useEffect(() => {
    const request = new AbortController();
    axios.get(`${API_BASE_URL}/runtime`, { signal: request.signal })
      .then(({ data }) => setRuntime(data))
      .catch(failure => { if (!axios.isCancel(failure)) setError(handleAPIError(failure, 'load application details')); });
    return () => request.abort();
  }, []);
  const exit = async () => {
    setExiting(true);
    setError('');
    try {
      await axios.post(`${API_BASE_URL}/runtime/exit`, null, { headers: { 'X-Tempora-Action': 'exit' } });
      setExited(true);
    } catch (failure) {
      setError(handleAPIError(failure, 'exit Tempora'));
    } finally {
      setExiting(false);
    }
  };
  return <Dialog title="Tempora application" onClose={() => !exiting && onClose()}>
    <div className="dialog-body work-form">
      {exited ? <p role="status">Tempora is shutting down. Close this tab and launch Tempora.exe to open it again.</p> : <>
        {runtime && <>
          <p>Version {runtime.version} · Europe/Berlin</p>
          <dl className="runtime-locations">
            <dt>Data and logs</dt><dd>{runtime.data_directory}</dd>
            <dt>Calendar and recovery copies</dt><dd>{runtime.database_directory}</dd>
          </dl>
        </>}
        <p>Closing this tab leaves Tempora running. Choose Exit Tempora to stop the local application.</p>
        <button type="button" className="danger-button" disabled={exiting || !runtime} onClick={exit}>Exit Tempora</button>
      </>}
      {error && <p className="work-error" role="alert">{error}</p>}
    </div>
  </Dialog>;
}
