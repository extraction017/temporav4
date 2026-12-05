import { useEffect, useRef, useState } from 'react';
import axios from 'axios';
import toast from 'react-hot-toast';
import { API_BASE_URL, CATEGORY_OPTIONS, PRIORITY_OPTIONS, SCHEDULE_TIME_ZONE } from '../utils/constants';
import { getCurrentDateTime } from '../utils/eventHelpers';
import { captureSuggestion } from '../utils/quickCapture';
import Dialog from './Dialog';
import FormField from './FormField';
import ConfirmDialog from './ConfirmDialog';
import TaskRecurrences from './TaskRecurrences';
import './PlanningPanel.css';

const wallDisplay = new Intl.DateTimeFormat(undefined, {
  timeZone: 'UTC', weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
});
const berlinInput = new Intl.DateTimeFormat('sv-SE', {
  timeZone: SCHEDULE_TIME_ZONE, year: 'numeric', month: '2-digit', day: '2-digit',
  hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
});
const weekDisplay = new Intl.DateTimeFormat(undefined, { timeZone: 'UTC', day: 'numeric', month: 'short' });

function wallInput(value) {
  if (!value) return '';
  return /(?:Z|[+-]\d\d:\d\d)$/.test(value)
    ? berlinInput.format(new Date(value)).replace(' ', 'T')
    : value.slice(0, 16);
}

const formatTime = value => wallDisplay.format(new Date(`${wallInput(value)}:00Z`));
const formatWindow = (start, end) => wallInput(start).slice(0, 10) === wallInput(end).slice(0, 10)
  ? `${formatTime(start)}–${wallInput(end).slice(11)}`
  : `${formatTime(start)}–${formatTime(end)}`;
const minutesLabel = minutes => minutes < 60 ? `${minutes} min` :
  `${Math.floor(minutes / 60)}h${minutes % 60 ? ` ${minutes % 60}m` : ''}`;
const api = (path, method, data, signal) =>
  axios({ method, url: `${API_BASE_URL}${path}`, data, signal }).then(response => response.data);
const newTask = { title: '', duration: 60, category: 'Work', priority: 'medium' };
const emptyCapture = { title: '', duration: '', earliest_start: '', deadline: '', priority: 'medium', project_id: '' };
const taskScopes = [
  ['all', 'All tasks'], ['attention', 'Needs attention'], ['overdue', 'Overdue'],
  ['unresolved', 'Unresolved'], ['blocked', 'Blocked'], ['completed', 'Completed'],
  ['cancelled', 'Cancelled'],
];

function TaskWork({ task, mutate, busy, onLocate, onRecover, onFocus, recommendedBlock }) {
  const [report, setReport] = useState(null);
  const [start, setStart] = useState('');
  const [minutes, setMinutes] = useState('');
  const [totalActual, setTotalActual] = useState(task.actual_duration ?? '');
  const [error, setError] = useState('');
  const submit = async (path, method, data, reset) => {
    setError('');
    try {
      await mutate(path, method, data);
      reset?.();
    } catch (failure) {
      setError(failure.response?.data?.error || 'Could not save the work details.');
    }
  };
  const now = getCurrentDateTime();
  const suggestedMinutes = Math.min(recommendedBlock?.minutes ?? 0, task.unallocated_minutes);
  return <section className="work-form task-work" aria-label="Work blocks">
    <h3>Work blocks</h3>
    <p className="task-meta">
      {minutesLabel(task.remaining_minutes)} remaining · {minutesLabel(task.future_allocated_minutes)} allocated
      {task.recorded_actual_minutes != null && ` · ${minutesLabel(task.recorded_actual_minutes)} reported`}
    </p>
    {task.allocation_issue && <p className="work-error">{task.allocation_issue}</p>}
    {task.actual_effort_issue && <p className="work-error">{task.actual_effort_issue}</p>}
    {task.status === 'open' && <button type="button" className="quiet-button" disabled={busy}
      onClick={() => onFocus({ task_id: task.id, title: task.title })}>Focus on task</button>}
    {task.unplanned_effort?.length > 0 && <p className="task-meta">
      {minutesLabel(task.unplanned_effort.reduce((sum, report) => sum + report.minutes, 0))} confirmed outside work blocks
    </p>}
    {task.allocations.length > 0 && <ul className="task-rows">
      {task.allocations.map(block => <li key={block.id} className="work-block">
        <button type="button" className="task-title" onClick={() => onLocate(block.start)}>{formatWindow(block.start, block.end)}</button>
        <span className="task-meta">
          {block.outcome === 'completed'
            ? block.actual_minutes == null ? 'Work reported · duration unknown' : `Work reported · ${minutesLabel(block.actual_minutes)}`
            : block.outcome === 'missed' ? 'Missed' : block.active
              ? wallInput(block.start) <= now ? 'In progress' : 'Planned'
              : 'Outcome unknown'}
        </span>
        <div className="work-block-actions">
          {block.active && <>
            <button type="button" className="quiet-button" disabled={busy}
              onClick={() => submit(`/events/${block.id}/lock`, 'post', {})}>{block.locked ? 'Unlock' : 'Lock'}</button>
            {wallInput(block.start) > now && <button type="button" className="quiet-button" disabled={busy || block.locked}
              onClick={() => submit(`/events/${block.id}`, 'delete')}>Remove block</button>}
          </>}
          {wallInput(block.start) <= now && block.outcome !== 'missed' && <button type="button" className="quiet-button"
            disabled={busy} onClick={() => setReport({
              id: block.id, outcome: 'completed', actual: block.actual_minutes ?? '', remaining: '',
            })}>{block.outcome === 'completed' ? 'Correct effort' : 'Report work'}</button>}
          {task.status === 'open' && wallInput(block.start) <= now && block.outcome === 'planned' &&
            <button type="button" className="quiet-button" disabled={busy}
              onClick={() => onFocus({ task_id: task.id, title: task.title, block_id: block.id })}>Focus on block</button>}
        </div>
        {report?.id === block.id && <form onSubmit={event => {
          event.preventDefault();
          const data = { outcome: report.outcome, actual_minutes: report.outcome === 'completed' && report.actual !== '' ? Number(report.actual) : null };
          if (report.outcome === 'completed' && report.remaining !== '') data.remaining_minutes = Number(report.remaining);
          void submit(`/tasks/${task.id}/allocations/${block.id}/report`, 'put', data, () => setReport(null));
        }}>
          {block.outcome === 'planned' && <FormField label="Outcome" type="select" value={report.outcome}
            options={[{ value: 'completed', label: 'Work performed' }, { value: 'missed', label: 'Missed' }]}
            onChange={event => setReport({ ...report, outcome: event.target.value })} />}
          {report.outcome === 'completed' && <div className="work-form-grid">
            <FormField label="Actual minutes" type="number" min={1} value={report.actual}
              onChange={event => setReport({ ...report, actual: event.target.value })} />
            {task.status === 'open' && <FormField label="Updated remaining minutes" type="number" min={1} value={report.remaining}
              onChange={event => setReport({ ...report, remaining: event.target.value })} />}
          </div>}
          <button type="submit" className="primary-button" disabled={busy}>Save report</button>
          <button type="button" className="quiet-button" disabled={busy} onClick={() => setReport(null)}>Close report</button>
        </form>}
      </li>)}
    </ul>}
    {task.status === 'open' && task.unallocated_minutes > 0 &&
      task.allocations.filter(block => block.active).length < task.max_blocks && <details className="details-fields">
      <summary>Add work block</summary>
      <form onSubmit={event => {
        event.preventDefault();
        const data = { start };
        if (minutes !== '') data.planned_minutes = Number(minutes);
        void submit(`/tasks/${task.id}/schedule`, 'post', data, () => { setStart(''); setMinutes(''); });
      }}>
        <div className="work-form-grid">
          <FormField label="Block starts" type="datetime-local" value={start}
            onChange={event => setStart(event.target.value)} required />
          {task.max_blocks > 1 && <FormField label="Planned minutes" type="number" min={1}
            value={minutes} onChange={event => setMinutes(event.target.value)} />}
        </div>
        {task.max_blocks > 1 && suggestedMinutes >= Math.min(task.min_block_minutes ?? 30, task.remaining_minutes) &&
          <button type="button" className="quiet-button" onClick={() => setMinutes(String(suggestedMinutes))}>
            Use {minutesLabel(suggestedMinutes)} from {recommendedBlock.count} past work blocks
          </button>}
        <button type="submit" className="primary-button" disabled={busy}>Schedule block</button>
      </form>
    </details>}
    {task.status === 'open' && (task.unallocated_minutes > 0 || task.dependency_issue || task.allocation_issue) && task.allocations.length > 0 &&
      <button type="button" className="quiet-button" disabled={busy} onClick={() => onRecover([task.id])}>
        Plan remaining work
      </button>}
    {task.status !== 'cancelled' && <details className="details-fields">
      <summary>{task.status === 'open' ? 'Complete with effort report' : 'Edit total effort'}</summary>
      <form onSubmit={event => {
        event.preventDefault();
        const path = `/tasks/${task.id}`;
        const data = { actual_duration: totalActual === '' ? null : Number(totalActual) };
        if (task.status === 'open') void submit(`${path}/complete`, 'post', data);
        else void submit(`${path}/actual-effort`, 'put', data);
      }}>
        <FormField label="Total actual minutes" type="number" min={1} value={totalActual}
          onChange={event => setTotalActual(event.target.value)} />
        <button type="submit" className="primary-button" disabled={busy}>
          {task.status === 'open' ? 'Complete task' : 'Save total effort'}
        </button>
      </form>
    </details>}
    {error && <p className="work-error" role="alert">{error}</p>}
  </section>;
}

function TaskDetails({ task, tasks, projects, onClose, mutate, busy, onLocate, onRecover, onFocus }) {
  const creating = !task.id;
  const [draft, setDraft] = useState({
    title: task.title, duration: task.duration, deadline: wallInput(task.deadline),
    earliest_start: wallInput(task.earliest_start), priority: task.priority,
    category: task.category, notes: task.notes || '',
    max_blocks: task.max_blocks ?? 1, min_block_minutes: task.min_block_minutes ?? 30,
    remaining_minutes: task.remaining_minutes ?? '',
    prerequisite_ids: task.prerequisite_ids || [],
    project_id: task.project_id ?? '', is_milestone: Boolean(task.is_milestone),
    preferred_time: task.preferred_time || { enabled: false, start: '09:00', end: '12:00' },
  });
  const [error, setError] = useState('');
  const [recommended, setRecommended] = useState(null);
  const [recommendedBlock, setRecommendedBlock] = useState(null);
  const taskId = task.id;
  const taskStatus = task.status;
  useEffect(() => {
    if (!taskId || taskStatus !== 'open') return;
    const request = new AbortController();
    api(`/tasks/${taskId}`, 'get', undefined, request.signal).then(result => {
      setRecommended(result.recommended_duration);
      setRecommendedBlock(result.recommended_block);
    })
      .catch(failure => {
        if (!axios.isCancel(failure)) toast.error('Could not check the suggested duration.');
      });
    return () => request.abort();
  }, [taskId, taskStatus]);
  const field = event => setDraft({ ...draft, [event.target.name]: event.target.value });
  const preference = (key, value) => setDraft({
    ...draft, preferred_time: { ...draft.preferred_time, [key]: value },
  });
  const save = async event => {
    event.preventDefault();
    setError('');
    const change = {
      ...draft, duration: Number(draft.duration),
      deadline: draft.deadline || null, earliest_start: draft.earliest_start || null,
      max_blocks: Number(draft.max_blocks),
      min_block_minutes: Number(draft.max_blocks) > 1 ? Number(draft.min_block_minutes) : null,
      project_id: draft.project_id === '' ? null : Number(draft.project_id),
    };
    for (const key of ['deadline', 'earliest_start']) {
      if (draft[key] === wallInput(task[key])) delete change[key];
    }
    if (!creating && change.duration === task.duration) delete change.duration;
    if (JSON.stringify(change.prerequisite_ids) === JSON.stringify(task.prerequisite_ids || [])) delete change.prerequisite_ids;
    if (change.project_id === (task.project_id ?? null) && change.is_milestone === Boolean(task.is_milestone)) {
      delete change.project_id;
      delete change.is_milestone;
    }
    if (!creating && task.status === 'open' && draft.remaining_minutes !== '' &&
        Number(draft.remaining_minutes) !== task.remaining_minutes) {
      change.remaining_minutes = Number(draft.remaining_minutes);
    } else delete change.remaining_minutes;
    if (!creating && change.max_blocks === task.max_blocks && change.min_block_minutes === task.min_block_minutes) {
      delete change.max_blocks;
      delete change.min_block_minutes;
    }
    try {
      const saved = await mutate(creating ? '/tasks' : `/tasks/${task.id}`, creating ? 'post' : 'put', change);
      onClose();
      toast.success(creating ? 'Added to inbox' : saved?.allocation_removed ? 'Task updated and invalid work blocks released' : 'Task updated');
    } catch (failure) {
      setError(failure.response?.data?.error || 'Could not save this task.');
    }
  };
  return (
    <Dialog title={creating ? 'New task' : 'Task details'} onClose={() => !busy && onClose()}>
      <form className="work-form" onSubmit={save}>
        <FormField label="Title" name="title" value={draft.title} onChange={field} required />
        <div className="work-form-grid">
          <FormField label="Duration (minutes)" type="number" name="duration" min={1} value={draft.duration} onChange={field} required />
          <FormField label="Deadline" type="datetime-local" name="deadline" value={draft.deadline} onChange={field} />
          <FormField label="Category" type="select" name="category" value={draft.category} onChange={field} options={CATEGORY_OPTIONS} />
          <FormField label="Priority" type="select" name="priority" value={draft.priority} onChange={field} options={PRIORITY_OPTIONS} />
        </div>
        {recommended && task.status === 'open' && draft.category === task.category && Number(draft.duration) !== recommended &&
          <button type="button" className="quiet-button" onClick={() => setDraft({ ...draft, duration: recommended })}>
            Use suggested estimate of {minutesLabel(recommended)}
          </button>}
        <details className="details-fields">
          <summary>Scheduling options</summary>
          {task.dependency_issue && <p className="work-error">{task.dependency_issue}</p>}
          {projects.length > 0 && <FormField label="Project" type="select" value={draft.project_id}
            options={[{ value: '', label: 'No project' }, ...projects
              .filter(project => project.status !== 'completed' || project.id === task.project_id)
              .map(project => ({ value: project.id, label: project.title }))]}
            onChange={event => setDraft({ ...draft, project_id: event.target.value,
              is_milestone: Boolean(event.target.value) && draft.is_milestone })} />}
          {draft.project_id !== '' && <label className="check-label">
            <input type="checkbox" checked={draft.is_milestone}
              onChange={event => setDraft({ ...draft, is_milestone: event.target.checked })} />
            Project milestone
          </label>}
          {task.effective_deadline && task.effective_deadline !== task.deadline &&
            <p className="task-meta">Project deadline {formatTime(task.effective_deadline)}</p>}
          <FormField label="Earliest start" type="datetime-local" name="earliest_start" value={draft.earliest_start} onChange={field} />
          {!creating && task.status === 'open' && <FormField label="Remaining effort (minutes)" type="number"
            name="remaining_minutes" min={1} value={draft.remaining_minutes} onChange={field} />}
          <label className="check-label">
            <input type="checkbox" checked={Number(draft.max_blocks) > 1}
              onChange={event => setDraft({ ...draft, max_blocks: event.target.checked ? 4 : 1 })} />
            Allow splitting
          </label>
          {Number(draft.max_blocks) > 1 && <div className="work-form-grid">
            <FormField label="Minimum block (minutes)" type="number" name="min_block_minutes" min={1}
              value={draft.min_block_minutes} onChange={field} required />
            <FormField label="Maximum blocks" type="select" name="max_blocks" value={draft.max_blocks}
              options={Array.from({ length: 11 }, (_, i) => ({ value: i + 2, label: String(i + 2) }))} onChange={field} />
          </div>}
          <label className="check-label">
            <input type="checkbox" checked={Boolean(draft.preferred_time.enabled)}
              onChange={event => preference('enabled', event.target.checked)} />
            Prefer a time of day
          </label>
          {draft.preferred_time.enabled && <div className="work-form-grid">
            <FormField label="From" type="time" value={draft.preferred_time.start || ''} onChange={event => preference('start', event.target.value)} required />
            <FormField label="To" type="time" value={draft.preferred_time.end || ''} onChange={event => preference('end', event.target.value)} required />
          </div>}
          {(creating || task.status === 'open') && <fieldset className="details-fields">
            <legend>Prerequisites</legend>
            {draft.prerequisite_ids.map(id => <div className="work-block-actions" key={id}>
              <span>{tasks.find(item => item.id === id)?.title || `Task ${id}`}</span>
              <button type="button" className="quiet-button" onClick={() => setDraft({
                ...draft, prerequisite_ids: draft.prerequisite_ids.filter(value => value !== id),
              })}>Remove prerequisite</button>
            </div>)}
            <FormField label="Add prerequisite" type="select" value="" options={[
              { value: '', label: 'Choose a task' },
              ...tasks.filter(item => item.id !== task.id && item.status !== 'cancelled' && !draft.prerequisite_ids.includes(item.id))
                .map(item => ({ value: item.id, label: item.title })),
            ]} onChange={event => {
              if (!event.target.value) return;
              const ids = [...draft.prerequisite_ids, Number(event.target.value)].sort((a, b) => a - b);
              setDraft({ ...draft, prerequisite_ids: ids });
            }} />
          </fieldset>}
        </details>
        <label className="work-label">Notes<textarea name="notes" rows="3" maxLength={200} value={draft.notes} onChange={field} /></label>
        {error && <p className="work-error" role="alert">{error}</p>}
        <footer className="dialog-actions">
          <button type="button" className="quiet-button" onClick={onClose}>Cancel</button>
          <button type="submit" className="primary-button" disabled={busy || !draft.title.trim()}>{busy ? 'Saving…' : creating ? 'Add to inbox' : 'Save task'}</button>
        </footer>
      </form>
      {!creating && <TaskWork task={task} mutate={mutate} busy={busy} onLocate={onLocate} onRecover={onRecover} onFocus={onFocus}
        recommendedBlock={recommendedBlock} />}
    </Dialog>
  );
}

function TaskRow({ task, busy, onEdit, onAction, onLocate, selected, onSelect }) {
  const completed = task.status === 'completed';
  const cancelled = task.status === 'cancelled';
  const active = task.allocations.filter(block => block.active);
  const upcoming = active[0];
  const locked = active.some(block => block.locked);
  const now = getCurrentDateTime();
  const unconfirmed = task.allocations.some(block => wallInput(block.end) <= now && block.outcome === 'planned');
  const upcomingLock = active.some(block => block.locked && wallInput(block.start) > now);
  const closeMenu = action => event => {
    const menu = event.currentTarget.closest('details');
    menu.open = false;
    menu.querySelector('summary').focus();
    action();
  };
  return (
    <li className={`task-row category-${task.category.toLowerCase()}`}>
      {onSelect ? <input type="checkbox" className="task-select" aria-label={`Select ${task.title}`}
        disabled={task.status !== 'open' || task.expired} checked={selected} onChange={() => onSelect(task.id)} />
      : <button type="button" className="task-check"
        aria-label={`${completed ? 'Reopen' : 'Complete'} ${task.title}`}
        title={upcomingLock ? 'Unlock upcoming work blocks before completing' : undefined}
        disabled={busy || upcomingLock || cancelled} onClick={() => onAction(completed ? 'reopen' : 'complete', task)}>
        {completed ? '✓' : ''}
      </button>}
      <div className="task-row-content">
        <button type="button" className="task-title" onClick={() => onEdit(task.id)}>{task.title}</button>
        <span className="task-meta">
          {upcoming ? (active.length > 1 ? `${active.length} work blocks` : formatTime(upcoming.start))
            : task.effective_deadline && !completed ? `Due ${formatTime(task.effective_deadline)}` : minutesLabel(task.duration)}
          {locked && ' · Locked'}
          {task.priority === 'high' && ' · High priority'}
          {cancelled && ' · Cancelled'}
          {upcoming && task.effective_deadline && ` · Due ${formatTime(task.effective_deadline)}`}
          {upcoming && task.unallocated_minutes > 0 && ` · ${minutesLabel(task.unallocated_minutes)} to place`}
        </span>
        {task.dependency_issue && <span className="task-meta">{task.dependency_issue}</span>}
        {task.allocation_issue && <span className="task-meta">{task.allocation_issue}</span>}
        {unconfirmed && <span className="task-meta">Past work awaiting a report</span>}
      </div>
      {(task.effective_deadline || upcoming) && !completed && <span className="task-duration">{minutesLabel(task.remaining_minutes)}</span>}
      {!completed && !cancelled && <details className="action-menu row-actions" name="workspace-actions">
        <summary aria-label={`Actions for ${task.title}`}>···</summary>
        <div className="menu-popover">
          <button type="button" onClick={closeMenu(() => onEdit(task.id))}>Edit task</button>
          {upcoming && <button type="button" onClick={closeMenu(() => onLocate(upcoming.start))}>Show in calendar</button>}
          {active.length === 1 && <>
            <button type="button" disabled={busy} onClick={closeMenu(() => onAction('lock', task, upcoming))}>{locked ? 'Unlock block' : 'Lock block'}</button>
            {wallInput(upcoming.start) > now && <button type="button" disabled={busy || locked}
              onClick={closeMenu(() => onAction('unschedule', task, upcoming))}>Remove time block</button>}
          </>}
          <button type="button" className="task-danger" disabled={busy || upcomingLock}
            onClick={closeMenu(() => onAction('cancel', task))}>Cancel task</button>
        </div>
      </details>}
    </li>
  );
}

function ProjectEditor({ project, onSave, onClose, busy }) {
  const [draft, setDraft] = useState({ title: project.title, status: project.status,
    description: project.description || '', deadline: wallInput(project.deadline) });
  const [error, setError] = useState('');
  const field = event => setDraft({ ...draft, [event.target.name]: event.target.value });
  const save = async event => {
    event.preventDefault();
    setError('');
    try {
      await onSave({ ...draft, deadline: draft.deadline || null });
      onClose();
    } catch (failure) {
      setError(failure.response?.data?.error || 'Could not save this project.');
    }
  };
  return <Dialog title={project.id ? 'Edit project' : 'New project'} onClose={() => !busy && onClose()}>
    <form className="work-form" onSubmit={save}>
      <FormField label="Project name" name="title" value={draft.title} onChange={field} required />
      <div className="work-form-grid">
        <FormField label="Project deadline" name="deadline" type="datetime-local" value={draft.deadline} onChange={field} />
        <FormField label="Project status" name="status" type="select" value={draft.status} onChange={field}
          options={['active', 'paused', 'completed'].map(status => ({ value: status, label: status }))} />
      </div>
      <label className="work-label">Description<textarea name="description" value={draft.description}
        onChange={field} maxLength={500} rows="3" /></label>
      {error && <p className="work-error" role="alert">{error}</p>}
      <footer className="dialog-actions">
        <button type="button" className="quiet-button" onClick={onClose}>Cancel</button>
        <button type="submit" className="primary-button" disabled={busy || !draft.title.trim()}>Save project</button>
      </footer>
    </form>
  </Dialog>;
}

function Projects({ projects, tasks, onEditProject, onEditTask, error }) {
  return <details className="task-group completed-group">
    <summary>Projects <span>{projects.length}</span></summary>
    <button type="button" className="quiet-button" onClick={() => onEditProject({ title: '', status: 'active' })}>New project</button>
    {error && <p className="work-error" role="alert">{error}</p>}
    {projects.map(project => <details className="details-fields" key={project.id}>
      <summary>{project.title}</summary>
      <p className="task-meta">{project.status} · {project.completed_tasks} of {project.task_ids.length} complete</p>
      {project.deadline && <p className="task-meta">Due {formatTime(project.deadline)}</p>}
      <p className="task-meta">{minutesLabel(project.remaining_minutes)} remaining · {minutesLabel(project.allocated_minutes)} allocated</p>
      {project.deadline_risk_ids.length > 0 && <p className="work-error">
        {project.deadline_risk_ids.length} {project.deadline_risk_ids.length === 1 ? 'task needs' : 'tasks need'} a feasible plan before the deadline.
      </p>}
      {project.blocked_tasks > 0 && <p className="task-meta">{project.blocked_tasks} blocked</p>}
      <ul className="task-rows">{tasks.filter(task => task.project_id === project.id).map(task => <li key={task.id}>
        <button type="button" className="task-title" onClick={() => onEditTask(task.id)}>{task.title}</button>
        <span className="task-meta">{task.is_milestone ? 'Milestone · ' : ''}{task.status}</span>
      </li>)}</ul>
      <button type="button" className="quiet-button" onClick={() => onEditProject(project)}>Edit project</button>
    </details>)}
  </details>;
}

function ChangeGroup({ title, items, moved, onLocate, onSkip, busy }) {
  if (!items.length) return null;
  const occurrences = new Map(items.filter(item => item.occurrence_key).map(item => [item.occurrence_key, item]));
  return (
    <section className="plan-group">
      <h3>{title} <span>{items.length}</span></h3>
      <ul>
        {items.map(item => (
          <li key={item.id ?? `${item.task_id}/${item.new_start}`}>
            <button type="button" onClick={() => onLocate(item.new_start)}>
              <strong>{item.title}</strong>
              {moved && <span className="previous-time">{formatTime(item.old_start)} – {wallInput(item.old_end).slice(11)}</span>}
              <span>{formatTime(item.new_start)} – {wallInput(item.new_end).slice(11)}</span>
            </button>
            {item.reason && <p>{item.reason}</p>}
            {occurrences.get(item.occurrence_key) === item && <button type="button" className="quiet-button"
              disabled={busy} onClick={() => onSkip(item)}>Skip occurrence</button>}
          </li>
        ))}
      </ul>
    </section>
  );
}

function CapacitySummary({ capacity, risks }) {
  if (!capacity.valid) return <p className="work-error">Capacity is unavailable because a calendar interval could not be validated.</p>;
  const duration = minutes => minutesLabel(Math.round(minutes));
  const mostConstrained = [...risks].sort((a, b) => a.headroom_minutes - b.headroom_minutes)[0];
  const affected = mostConstrained?.affected_ids.length;
  return (
    <section className="plan-capacity" aria-label="Planning capacity">
      <dl>
        <div><dt>{capacity.protects_accepted_work ? 'Time around accepted blocks' : 'Time if flexible blocks move'}</dt>
          <dd>{duration(capacity.rearrangeable_minutes)}</dd></div>
        <div><dt>Available in this option</dt><dd>{duration(capacity.free_minutes)}</dd></div>
        <div><dt>Task demand in this option</dt><dd>{duration(capacity.demand_minutes)}</dd></div>
        <div><dt>Free after this plan</dt><dd>{duration(capacity.remaining_minutes)}</dd></div>
      </dl>
      {mostConstrained && <div className="deadline-risk">
        <strong>{mostConstrained.at_horizon ? 'Planning capacity' : 'Deadline pressure'}</strong>
        <p>{mostConstrained.headroom_minutes < 0
          ? `${affected} ${affected === 1 ? 'task needs' : 'tasks need'} ${mostConstrained.additional_minutes_lower_bound < 1 ? 'more time' : `at least ${minutesLabel(Math.floor(mostConstrained.additional_minutes_lower_bound))} more`} within ${formatWindow(mostConstrained.start, mostConstrained.end)}.`
          : `${duration(mostConstrained.headroom_minutes)} spare in the window ending ${formatTime(mostConstrained.end)}.`}</p>
        {!capacity.protects_accepted_work && <p>Estimate assumes flexible blocks can move.</p>}
      </div>}
      <details>
        <summary>Capacity breakdown</summary>
        <dl>
          <div><dt>Configured availability</dt><dd>{duration(capacity.configured_minutes)}</dd></div>
          {capacity.sleep_minutes > 0 && <div><dt>Protected sleep</dt><dd>{duration(capacity.sleep_minutes)}</dd></div>}
          <div><dt>Fixed and repeating events</dt><dd>{duration(capacity.commitment_minutes)}</dd></div>
          <div><dt>Protected task time</dt><dd>{duration(capacity.protected_minutes)}</dd></div>
          {capacity.workload_limited_minutes > 0 && <div><dt>Excluded by daily work limit</dt>
            <dd>{duration(capacity.workload_limited_minutes)}</dd></div>}
          {capacity.retained_task_demand_minutes > 0 && <>
            <div><dt>Unresolved work left on calendar</dt><dd>{duration(capacity.retained_task_demand_minutes)}</dd></div>
            <div><dt>Availability used by those blocks</dt><dd>{duration(capacity.retained_minutes)}</dd></div>
          </>}
          <div><dt>Rearrangeable scheduled time</dt><dd>{duration(capacity.flexible_minutes)}</dd></div>
          <div><dt>Free in gaps shorter than any task</dt><dd>{duration(capacity.fragmented_minutes)}</dd></div>
          {capacity.weeks.map(week => <div key={week.week_start}>
            <dt>Free in week of {weekDisplay.format(new Date(week.week_start))}</dt><dd>{duration(week.remaining_minutes)}</dd>
          </div>)}
        </dl>
      </details>
    </section>
  );
}

function PlanOptions({ proposal, preview, onSelect, busy }) {
  if (!proposal.alternatives.length) return null;
  return (
    <fieldset className="plan-options" disabled={busy}>
      <legend>Plan options</legend>
      {[proposal, ...proposal.alternatives].map(option => (
        <label key={option.plan_id}>
          <input type="radio" name="plan-option" aria-label={option.label}
            checked={preview.plan_id === option.plan_id} onChange={() => onSelect(option)} />
          <span>{option.label}<small>
            {option.metrics.scheduled_tasks} fit · {option.metrics.changed_allocations} {option.metrics.changed_allocations === 1 ? 'move' : 'moves'}
            {option.metrics.movement_minutes >= 1 && ` (${minutesLabel(Math.floor(option.metrics.movement_minutes))})`}
            {' · '}{option.metrics.deadlines_met} due {option.metrics.deadlines_met === 1 ? 'task fits' : 'tasks fit'}
          </small></span>
        </label>
      ))}
    </fieldset>
  );
}

export default function PlanningPanel({
  events, pane, scope, onScope, onClose, onTasks, onRefresh, proposal, preview, onPreviewChange, onSelectPlan,
  editingId, onEdit, onLocate, onUndo, canUndo, recoveryIds, onRecover, onFocus,
}) {
  const [tasks, setTasks] = useState([]);
  const [projects, setProjects] = useState([]);
  const [projectError, setProjectError] = useState('');
  const [editingProject, setEditingProject] = useState(null);
  const [recurrences, setRecurrences] = useState([]);
  const [recurrenceError, setRecurrenceError] = useState('');
  const [taskError, setTaskError] = useState('');
  const [taskRetry, setTaskRetry] = useState(0);
  const [taskLoading, setTaskLoading] = useState(true);
  const [capture, setCapture] = useState(emptyCapture);
  const [filters, setFilters] = useState({ query: '', project: '', category: '', priority: '', sort: '' });
  const [horizon, setHorizon] = useState(14);
  const [selection, setSelection] = useState(null);
  const [bulkPriority, setBulkPriority] = useState('medium');
  const [busy, setBusy] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [planError, setPlanError] = useState('');
  const [cancelTask, setCancelTask] = useState(null);
  const mutation = useRef(false);
  const planRequest = useRef(null);
  const basis = useRef(events);
  const currentPane = useRef(pane);
  const selected = editingId === 'new' ? newTask : tasks.find(task => task.id === editingId);
  const inbox = tasks.filter(task => task.status === 'open' && !task.scheduled && !task.expired);
  const scheduled = tasks.filter(task => task.status === 'open' && task.scheduled && !task.expired);
  const completed = tasks.filter(task => task.status === 'completed');
  const interrupted = [...inbox, ...scheduled].filter(task => task.allocation_issue ||
    (task.dependency_issue && task.scheduled) ||
    (task.unallocated_minutes > 0 && task.allocations.some(block => !block.active)));
  const changes = (preview?.moves.length || 0) + (preview?.new_allocations.length || 0);
  const now = getCurrentDateTime();
  const dueSoon = new Date(Date.parse(`${now}:00Z`) + 48 * 60 * 60 * 1000).toISOString().slice(0, 16);
  const matchesScope = task => {
    const active = task.status === 'open' && !task.expired;
    const deadline = wallInput(task.effective_deadline);
    const pending = active && task.unallocated_minutes > 0;
    if (scope === 'attention') {
      return task.allocations.some(block => wallInput(block.end) <= now && block.outcome === 'planned')
        || (active && (task.allocation_issue || task.dependency_issue || (pending && deadline && deadline <= dueSoon)));
    }
    if (scope === 'overdue') return active && deadline && deadline < now;
    if (scope === 'unresolved') return pending || (active && Boolean(task.allocation_issue));
    if (scope === 'blocked') return active && Boolean(task.dependency_issue);
    return scope === 'all' || scope === task.status;
  };
  const filtering = scope !== 'all' || Object.values(filters).some(Boolean);
  const matches = filtering ? tasks.filter(task =>
    matchesScope(task)
    && task.title.toLocaleLowerCase().includes(filters.query.trim().toLocaleLowerCase())
    && (!filters.project || String(task.project_id) === filters.project)
    && (!filters.category || task.category === filters.category)
    && (!filters.priority || task.priority === filters.priority),
  ) : [];
  if (filters.sort === 'deadline' || scope === 'attention' || scope === 'overdue') {
    matches.sort((a, b) => (wallInput(a.effective_deadline) || '~').localeCompare(wallInput(b.effective_deadline) || '~'));
  } else if (filters.sort === 'remaining') {
    matches.sort((a, b) => b.remaining_minutes - a.remaining_minutes);
  } else if (filters.sort === 'schedule') {
    matches.sort((a, b) => Number(a.scheduled) - Number(b.scheduled) || b.unallocated_minutes - a.unallocated_minutes);
  }
  const suggestion = captureSuggestion(capture, now.slice(0, 10));
  const captureField = event => setCapture(current => ({ ...current, [event.target.name]: event.target.value }));
  const filterField = event => setFilters(current => ({ ...current, [event.target.name]: event.target.value }));
  const toggleSelection = id => setSelection(current => current.includes(id)
    ? current.filter(value => value !== id) : [...current, id]);
  const selectedOpen = selection?.filter(id => tasks.some(task => task.id === id && task.status === 'open' && !task.expired));

  useEffect(() => {
    basis.current = events;
    currentPane.current = pane;
    planRequest.current?.abort();
    setGenerating(false);
    setPlanError('');
  }, [events, pane, recoveryIds]);

  useEffect(() => {
    const controller = new AbortController();
    setTaskLoading(true);
    setTaskError('');
    api('/tasks', 'get', undefined, controller.signal).then(data => {
      if (!controller.signal.aborted) setTasks(data);
    }).catch(() => {
      if (!controller.signal.aborted) setTaskError('Tasks could not be loaded.');
    }).finally(() => {
      if (!controller.signal.aborted) setTaskLoading(false);
    });
    api('/projects', 'get', undefined, controller.signal).then(data => {
      if (!controller.signal.aborted) { setProjects(data); setProjectError(''); }
    }).catch(() => {
      if (!controller.signal.aborted) setProjectError('Projects could not be loaded.');
    });
    api('/task-recurrences', 'get', undefined, controller.signal).then(data => {
      if (!controller.signal.aborted) { setRecurrences(data); setRecurrenceError(''); }
    }).catch(() => {
      if (!controller.signal.aborted) setRecurrenceError('Repeating tasks could not be loaded.');
    });
    return () => controller.abort();
  }, [events, taskRetry]);

  const mutate = async (path, method, data) => {
    if (mutation.current) throw new Error('Another change is in progress.');
    mutation.current = true;
    setBusy(true);
    try {
      const result = await api(path, method, data);
      await onRefresh();
      return result;
    } finally {
      mutation.current = false;
      setBusy(false);
    }
  };
  const add = async event => {
    event.preventDefault();
    if (busy || !capture.title.trim()) return;
    try {
      await mutate('/tasks', 'post', {
        ...newTask, title: capture.title.trim(), duration: Number(capture.duration || newTask.duration),
        priority: capture.priority, earliest_start: capture.earliest_start || null,
        deadline: capture.deadline || null, project_id: Number(capture.project_id) || null,
      });
      setCapture(emptyCapture);
      setFilters({ query: '', project: '', category: '', priority: '', sort: '' });
      onScope('all');
      toast.success('Added to inbox', { id: 'task-feedback' });
    } catch (error) {
      toast.error(error.response?.data?.error || 'Could not add task.');
    }
  };
  const action = async (kind, task, block) => {
    if (kind === 'cancel') {
      setCancelTask(task);
      return;
    }
    try {
      if (kind === 'unschedule') await mutate(`/events/${block.id}`, 'delete');
      else await mutate(kind === 'lock' ? `/events/${block.id}/lock` : `/tasks/${task.id}/${kind}`, 'post', {});
      setCancelTask(null);
      toast.success({
        complete: 'Task completed', reopen: 'Task reopened', unschedule: 'Time block removed',
        lock: block?.locked ? 'Time block unlocked' : 'Time block locked',
      }[kind], { id: 'task-feedback' });
    } catch (error) {
      toast.error(error.response?.data?.error || 'Could not update task.');
    }
  };
  const applyPriorities = async () => {
    try {
      const { updated } = await mutate('/tasks/priorities', 'put', {
        tasks: tasks.filter(task => selectedOpen.includes(task.id)).map(({ id, updated_at }) => ({ id, updated_at })),
        priority: bulkPriority,
      });
      setSelection(null);
      toast.success(updated ? `Updated priority for ${updated} task${updated === 1 ? '' : 's'}` : 'Selected tasks already have this priority');
    } catch (error) {
      toast.error(error.response?.data?.error || 'Could not change the selected priorities.');
      setTaskRetry(previous => previous + 1);
    }
  };
  const generate = async () => {
    if (generating || busy) return;
    const controller = new AbortController();
    const snapshot = events;
    planRequest.current?.abort();
    planRequest.current = controller;
    setGenerating(true);
    setPlanError('');
    onPreviewChange(null);
    try {
      const request = recoveryIds ? { horizon_days: horizon, task_ids: recoveryIds } : { horizon_days: horizon };
      const result = await api('/planning/preview', 'post', request, controller.signal);
      if (!controller.signal.aborted && basis.current === snapshot && currentPane.current === 'plan') {
        onPreviewChange({ events: snapshot, result });
        const first = result.moves[0] || result.new_allocations[0];
        if (first) onLocate(first.new_start);
      }
    } catch (error) {
      if (!controller.signal.aborted) setPlanError(error.response?.data?.error || 'Could not generate the plan.');
    } finally {
      if (!controller.signal.aborted) setGenerating(false);
    }
  };
  const apply = async () => {
    if (!changes || busy) return;
    setPlanError('');
    try {
      const result = await mutate('/planning/apply', 'post', {
        plan_id: preview.plan_id, moves: preview.moves, new_allocations: preview.new_allocations,
      });
      onTasks();
      toast.success(`Applied ${result.applied} change${result.applied === 1 ? '' : 's'}`, { id: 'task-feedback' });
    } catch (error) {
      setPlanError(error.response?.data?.error || 'Could not apply the plan.');
      if (error.response?.status === 409) onPreviewChange(null);
    }
  };
  const skip = async occurrence => {
    setPlanError('');
    try {
      await mutate(`/task-recurrences/${occurrence.recurrence_id}/skip`, 'post', { occurrence_key: occurrence.occurrence_key });
      onTasks();
      toast.success('Occurrence skipped');
    } catch (error) {
      setPlanError(error.response?.data?.error || 'Could not skip this occurrence.');
      if (error.response?.status === 409) onPreviewChange(null);
    }
  };
  const renderRows = items => <ul className="task-rows">{items.map(task =>
    <TaskRow key={task.id} task={task} busy={busy} onEdit={onEdit} onAction={action} onLocate={onLocate}
      selected={selection?.includes(task.id) || false} onSelect={selection && toggleSelection} />,
  )}</ul>;

  const closeDetails = () => onEdit(null);

  return (<>
    {pane && <aside className="task-lane" aria-label={pane === 'plan' ? 'Planning review' : 'Tasks'}>
      <header className="lane-heading">
        <div><h2>{pane === 'plan' ? 'Planning review' : 'Tasks'}</h2>
          <span>{pane === 'plan'
            ? recoveryIds?.length > 1 ? `Recover ${recoveryIds.length} tasks`
              : tasks.find(task => task.id === recoveryIds?.[0])?.title || 'Preview changes before applying'
            : `${inbox.length + scheduled.length} open`}</span></div>
        <button type="button" className="quiet-button square-button" onClick={onClose} aria-label="Close side panel">×</button>
      </header>
      {pane === 'tasks' ? <>
        <form className="capture-form" onSubmit={add}>
          <div className="quick-capture">
            <input aria-label="New task" name="title" placeholder="Add a task…" value={capture.title}
              onChange={captureField} maxLength={200} readOnly={busy} />
            <button type="submit" className="quiet-button square-button" disabled={busy || !capture.title.trim()} aria-label="Add task">+</button>
          </div>
          {suggestion && <button type="button" className="quiet-button duration-shortcut" disabled={busy}
            onClick={() => setCapture({ ...capture, ...suggestion.change })}>
            {suggestion.label}
          </button>}
          <details className="capture-options">
            <summary>Task options{capture.duration && ` · ${capture.duration} min`}
              {capture.earliest_start && ` · From ${capture.earliest_start.slice(0, 10)}`}
              {capture.deadline && ` · Due before ${capture.deadline.replace('T', ' ')}`}</summary>
            <fieldset disabled={busy} className="work-form-grid">
              <FormField label="Duration in minutes" type="number" min={1} placeholder="60" name="duration" value={capture.duration} onChange={captureField} />
              <FormField label="Earliest start" type="datetime-local" name="earliest_start" value={capture.earliest_start} onChange={captureField} />
              <FormField label="Deadline" type="datetime-local" name="deadline" value={capture.deadline} onChange={captureField} />
              <FormField label="Priority" type="select" name="priority" value={capture.priority} options={PRIORITY_OPTIONS} onChange={captureField} />
              {projects.length > 0 && <FormField label="Project" type="select" name="project_id" value={capture.project_id}
                options={[{ value: '', label: 'No project' }, ...projects.map(project => ({ value: project.id, label: project.title }))]}
                onChange={captureField} />}
            </fieldset>
          </details>
        </form>
        <div className="lane-scroll" aria-busy={taskLoading}>
          {taskError && <p className="work-error" role="alert">{taskError} <button type="button" onClick={() => setTaskRetry(value => value + 1)}>Retry</button></p>}
          <div className="task-filters">
            <input aria-label="Find tasks" type="search" placeholder="Find tasks" name="query" value={filters.query} onChange={filterField} />
            <select aria-label="Task status" value={scope} onChange={event => onScope(event.target.value)}>
              {taskScopes.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
            <details>
              <summary>Filters and sort</summary>
              <div className="work-form-grid">
                <FormField label="Project filter" type="select" name="project" value={filters.project} onChange={filterField}
                  options={[{ value: '', label: 'All projects' }, ...projects.map(project => ({ value: project.id, label: project.title }))]} />
                <FormField label="Category filter" type="select" name="category" value={filters.category} onChange={filterField}
                  options={[{ value: '', label: 'All categories' }, ...CATEGORY_OPTIONS]} />
                <FormField label="Priority filter" type="select" name="priority" value={filters.priority} onChange={filterField}
                  options={[{ value: '', label: 'All priorities' }, ...PRIORITY_OPTIONS]} />
                <FormField label="Sort tasks" type="select" name="sort" value={filters.sort} onChange={filterField}
                  options={[{ value: '', label: 'Default' }, { value: 'deadline', label: 'Deadline' },
                    { value: 'remaining', label: 'Remaining effort' }, { value: 'schedule', label: 'Scheduling status' }]} />
              </div>
            </details>
          </div>
          <div className="task-selection">
            <button type="button" className="quiet-button" aria-pressed={Boolean(selection)}
              onClick={() => setSelection(selection ? null : [])}>{selection ? 'Stop selecting' : 'Select tasks'}</button>
            {selection && <button type="button" className="primary-button" disabled={!selectedOpen.length}
              onClick={() => { onRecover(selectedOpen); setSelection(null); }}>Plan selected ({selectedOpen.length})</button>}
            {Boolean(selectedOpen?.length) && <FormField label="Selected task priority" type="select" value={bulkPriority}
              options={PRIORITY_OPTIONS} onChange={event => setBulkPriority(event.target.value)} />}
            {Boolean(selectedOpen?.length) && <button type="button" className="quiet-button"
              disabled={busy || selectedOpen.length > 100} onClick={applyPriorities}>Apply priority to {selectedOpen.length}</button>}
          </div>
          {filtering ? <section className="task-group" aria-label="Task results">
            {matches.length ? renderRows(matches) : <p className="lane-empty">{taskLoading ? 'Loading tasks…' : 'No matching tasks.'}</p>}
          </section> : <>
          {interrupted.length > 1 && <button type="button" className="quiet-button" onClick={() => onRecover(interrupted.map(task => task.id))}>
            Review disrupted work
          </button>}
          <section className="task-group"><h3>Inbox <span>{inbox.length}</span></h3>
            {inbox.length ? renderRows(inbox) : <p className="lane-empty">{taskLoading ? 'Loading tasks…' : 'No tasks in the inbox.'}</p>}
          </section>
          <section className="task-group"><h3>Scheduled <span>{scheduled.length}</span></h3>
            {scheduled.length ? renderRows(scheduled) : !taskLoading && <p className="lane-empty">No scheduled tasks.</p>}
          </section>
          {completed.length > 0 && <details className="task-group completed-group">
            <summary>Completed <span>{completed.length}</span></summary>{renderRows(completed)}
          </details>}
          <Projects projects={projects} tasks={tasks} onEditProject={setEditingProject} onEditTask={onEdit} error={projectError} />
          <TaskRecurrences rules={recurrences} tasks={tasks} onEditTask={onEdit} busy={busy} error={recurrenceError}
            onSave={(id, data) => mutate(id ? `/task-recurrences/${id}` : '/task-recurrences', id ? 'put' : 'post', data)} />
          </>}
        </div>
        {canUndo && <footer className="lane-footer"><button className="quiet-button" type="button" onClick={onUndo}>↶ Undo last change</button></footer>}
      </> : <>
        <div className="lane-scroll plan-scroll" aria-busy={generating}>
          <fieldset className="planning-window" disabled={generating || busy}>
            <FormField label="Planning window" type="select" value={horizon}
              options={[1, 7, 14, 30].map(days => ({ value: days, label: days === 1 ? 'Next day' : `Next ${days} days` }))}
              onChange={event => { setHorizon(Number(event.target.value)); onPreviewChange(null); }} />
          </fieldset>
          {planError && <p className="work-error" role="alert">{planError}</p>}
          {generating && <p className="lane-empty" role="status">Finding time for your tasks…</p>}
          {!preview && !generating && <p className="lane-empty">Generate a proposal to see where your tasks could fit.</p>}
          {preview && <>
            <PlanOptions proposal={proposal} preview={preview} onSelect={onSelectPlan} busy={busy} />
            <div className="plan-summary">
              <strong>{preview.metrics.scheduled_tasks} of {proposal.task_count}</strong><span>tasks fit in this plan</span>
            </div>
            <CapacitySummary capacity={preview.capacity} risks={proposal.deadline_risks} />
            {preview.search_budget_exhausted && preview.infeasible.length > 0 &&
              <p className="lane-empty">The planning search reached its limit. Other placements may still fit.</p>}
            {preview.infeasible.length > 0 && <section className="plan-group infeasible-group">
              <h3>{preview.comparison_only ? 'Left unresolved' : 'Could not schedule'} <span>{preview.infeasible.length}</span></h3>
              <ul>{preview.infeasible.map(item => <li key={item.id}>
                {item.task_id == null ? <strong>{item.title}</strong> : (
                  <button type="button" className="task-title" onClick={() => onEdit(item.task_id)}>{item.title}</button>
                )}
                <p>{item.reason}{item.existing_kept && ' The existing block stays on the calendar.'}</p>
                {item.occurrence_key && <button type="button" className="quiet-button"
                  disabled={busy} onClick={() => skip(item)}>Skip occurrence</button>}
              </li>)}</ul>
            </section>}
            <ChangeGroup title="New placements" items={preview.new_allocations} onLocate={onLocate} onSkip={skip} busy={busy} />
            <ChangeGroup title="Moves" items={preview.moves} moved onLocate={onLocate} />
            {preview.metrics.kept_allocations > 0 && <p className="lane-empty">
              {preview.metrics.kept_allocations} existing {preview.metrics.kept_allocations === 1 ? 'time kept' : 'times kept'}
            </p>}
          </>}
        </div>
        <footer className="lane-footer plan-footer">
          <button type="button" className={preview ? 'quiet-button' : 'primary-button'} onClick={generate} disabled={generating || busy}>
            {generating ? 'Planning…' : preview ? 'Refresh' : 'Generate plan'}
          </button>
          {preview?.comparison_only
            ? <button type="button" className="primary-button" onClick={onClose}>Done</button>
            : preview && <button type="button" className="primary-button" disabled={!changes || busy} onClick={apply}>{busy ? 'Applying…' : 'Apply plan'}</button>}
        </footer>
      </>}
    </aside>}
    {selected && <TaskDetails key={selected.id} task={selected} tasks={tasks} projects={projects} onClose={closeDetails} busy={busy} mutate={mutate}
      onLocate={onLocate} onRecover={onRecover} onFocus={onFocus} />}
    {editingProject && <ProjectEditor project={editingProject} busy={busy} onClose={() => setEditingProject(null)}
      onSave={data => mutate(editingProject.id ? `/projects/${editingProject.id}` : '/projects', editingProject.id ? 'put' : 'post', data)} />}
    {editingId != null && !selected && <Dialog title="Task details" onClose={closeDetails}><p className="lane-empty" role="status">
      {taskLoading ? 'Loading task…' : taskError || 'This task is no longer available.'}
    </p></Dialog>}
    {cancelTask && <ConfirmDialog title="Cancel task?" confirmLabel="Cancel task" message={`“${cancelTask.title}” will leave your active tasks.`}
      onCancel={() => !busy && setCancelTask(null)} onConfirm={async () => {
        try {
          await mutate(`/tasks/${cancelTask.id}/cancel`, 'post', {});
          setCancelTask(null);
          toast.success('Task cancelled');
        } catch (error) {
          toast.error(error.response?.data?.error || 'Could not cancel task.');
        }
      }} busy={busy} />}
  </>);
}
