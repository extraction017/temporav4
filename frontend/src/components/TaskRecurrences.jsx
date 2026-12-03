import { useState } from 'react';
import Dialog from './Dialog';
import FormField from './FormField';
import { CATEGORY_OPTIONS, PRIORITY_OPTIONS } from '../utils/constants';
import { getCurrentDateTime } from '../utils/eventHelpers';

const days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];
const initial = () => ({ title: '', enabled: true, start_date: getCurrentDateTime().slice(0, 10),
  frequency: 'weekly', interval: 1, sessions: 1, weekdays: [], duration: 60,
  category: 'Work', priority: 'medium', max_blocks: 1, min_block_minutes: 30 });

function RecurrenceEditor({ rule, onSave, onClose, busy }) {
  const [draft, setDraft] = useState(rule);
  const [error, setError] = useState('');
  const field = event => setDraft({ ...draft, [event.target.name]: event.target.value });
  const save = async event => {
    event.preventDefault();
    setError('');
    try {
      const { id, ...values } = draft;
      for (const key of ['duration', 'interval', 'sessions', 'max_blocks', 'min_block_minutes']) values[key] = Number(values[key]);
      await onSave(id, values);
      onClose();
    } catch (failure) {
      setError(failure.response?.data?.error || 'Could not save this recurrence.');
    }
  };
  return <Dialog title={rule.id ? 'Edit repeating task' : 'New repeating task'} onClose={() => !busy && onClose()}>
    <form className="work-form" onSubmit={save}>
      <FormField label="Title" name="title" value={draft.title} onChange={field} required />
      <div className="work-form-grid">
        <FormField label="First date" name="start_date" type="date" value={draft.start_date} onChange={field} required />
        <FormField label="Duration (minutes)" name="duration" type="number" min={1} value={draft.duration} onChange={field} required />
        <FormField label="Repeat" type="select" value={draft.frequency} options={[
          { value: 'daily', label: 'Daily' }, { value: 'weekly', label: 'Weekly' }, { value: 'monthly', label: 'Monthly' },
        ]} onChange={event => setDraft({ ...draft, frequency: event.target.value, weekdays: [], sessions: 1 })} />
        <FormField label={`Every ${draft.frequency === 'daily' ? 'days' : draft.frequency === 'weekly' ? 'weeks' : 'months'}`}
          name="interval" type="number" value={draft.interval} min={1} onChange={field} required />
      </div>
      {draft.frequency === 'weekly' && <fieldset className="details-fields">
        <legend>Weekly schedule</legend>
        {draft.weekdays.length === 0 && <FormField label="Sessions per week" name="sessions" type="number" min={1}
          value={draft.sessions} onChange={field} required />}
        {days.map((day, index) => <label key={day} className="check-label">
          <input type="checkbox" checked={draft.weekdays.includes(index)} onChange={event => setDraft({ ...draft, sessions: 1,
            weekdays: event.target.checked ? [...draft.weekdays, index] : draft.weekdays.filter(value => value !== index),
          })} />{day}
        </label>)}
      </fieldset>}
      <details className="details-fields">
        <summary>Scheduling options</summary>
        <div className="work-form-grid">
          <FormField label="Category" type="select" name="category" value={draft.category} onChange={field} options={CATEGORY_OPTIONS} />
          <FormField label="Priority" type="select" name="priority" value={draft.priority} onChange={field} options={PRIORITY_OPTIONS} />
        </div>
        <label className="check-label"><input type="checkbox" checked={Number(draft.max_blocks) > 1}
          onChange={event => setDraft({ ...draft, max_blocks: event.target.checked ? 4 : 1 })} />Allow splitting</label>
        {Number(draft.max_blocks) > 1 && <div className="work-form-grid">
          <FormField label="Minimum block (minutes)" name="min_block_minutes" type="number" min={1} value={draft.min_block_minutes} onChange={field} required />
          <FormField label="Maximum blocks" name="max_blocks" type="number" min={2} value={draft.max_blocks} onChange={field} required />
        </div>}
      </details>
      {rule.id && <label className="check-label"><input type="checkbox" checked={draft.enabled}
        onChange={event => setDraft({ ...draft, enabled: event.target.checked })} />Generate future occurrences</label>}
      {error && <p className="work-error" role="alert">{error}</p>}
      <footer className="dialog-actions">
        <button type="button" className="quiet-button" onClick={onClose}>Cancel</button>
        <button type="submit" className="primary-button" disabled={busy || !draft.title.trim()}>Save repeating task</button>
      </footer>
    </form>
  </Dialog>;
}

export default function TaskRecurrences({ rules, tasks, onEditTask, onSave, busy, error }) {
  const [editing, setEditing] = useState(null);
  return <>
    <details className="task-group completed-group">
      <summary>Repeating tasks <span>{rules.length}</span></summary>
      <button type="button" className="quiet-button" onClick={() => setEditing(initial())}>New repeating task</button>
      {error && <p className="work-error" role="alert">{error}</p>}
      {rules.map(rule => <details className="details-fields" key={rule.id}>
        <summary>{rule.title}</summary>
        <p className="task-meta">{rule.enabled ? rule.frequency : 'Paused'} · {rule.duration} min</p>
        <ul className="task-rows">{tasks.filter(task => task.recurrence_id === rule.id).map(task => <li key={task.id}>
          <button type="button" className="task-title" onClick={() => onEditTask(task.id)}>{task.occurrence_start.slice(0, 10)}</button>
          <span className="task-meta">{task.expired ? 'Expired' : task.status === 'cancelled' ? 'Skipped' : task.status}</span>
        </li>)}</ul>
        <button type="button" className="quiet-button" onClick={() => setEditing(rule)}>Edit repeating task</button>
      </details>)}
    </details>
    {editing && <RecurrenceEditor rule={editing} onSave={onSave} onClose={() => setEditing(null)} busy={busy} />}
  </>;
}
