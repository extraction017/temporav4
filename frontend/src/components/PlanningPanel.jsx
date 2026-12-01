import React, { useCallback, useEffect, useMemo, useState } from 'react';
import axios from 'axios';
import toast from 'react-hot-toast';
import { API_BASE_URL } from '../utils/constants';
import './PlanningPanel.css';

const defaultDeadline = () => {
  const date = new Date();
  date.setDate(date.getDate() + 1);
  date.setHours(18, 0, 0, 0);
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, '0');
  const day = String(date.getDate()).padStart(2, '0');
  const hours = String(date.getHours()).padStart(2, '0');
  const minutes = String(date.getMinutes()).padStart(2, '0');
  return `${year}-${month}-${day}T${hours}:${minutes}`;
};

const formatDateTime = value => new Date(value).toLocaleString([], {
  weekday: 'short',
  hour: 'numeric',
  minute: '2-digit',
});

const formatLocalDateTime = date => {
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, '0');
  const day = String(date.getDate()).padStart(2, '0');
  const hours = String(date.getHours()).padStart(2, '0');
  const minutes = String(date.getMinutes()).padStart(2, '0');
  return `${year}-${month}-${day}T${hours}:${minutes}`;
};

export default function PlanningPanel({ events, open, onClose, onRefresh, onPreviewChange }) {
  const [title, setTitle] = useState('');
  const [duration, setDuration] = useState(60);
  const [deadline, setDeadline] = useState(defaultDeadline);
  const [preview, setPreview] = useState(null);
  const [loading, setLoading] = useState(false);
  const [editingId, setEditingId] = useState(null);
  const [editTitle, setEditTitle] = useState('');
  const [editDuration, setEditDuration] = useState(60);
  const [editDeadline, setEditDeadline] = useState('');
  const [tasks, setTasks] = useState([]);

  const openTasks = useMemo(() => tasks.filter(task => task.status === 'open'), [tasks]);
  const inboxTasks = useMemo(() => openTasks.filter(task => !task.scheduled), [openTasks]);
  const scheduledTasks = useMemo(() => openTasks.filter(task => task.scheduled), [openTasks]);
  const completedTasks = useMemo(() => tasks.filter(task => task.status === 'completed'), [tasks]);

  const fetchTasks = useCallback(async () => {
    const response = await axios.get(`${API_BASE_URL}/tasks`);
    setTasks(response.data);
  }, []);

  const previewPlan = useCallback(async () => {
    setLoading(true);
    try {
      const response = await axios.post(`${API_BASE_URL}/planning/preview`, { horizon_days: 14 });
      setPreview(response.data);
      onPreviewChange(response.data);
      return response.data;
    } catch (error) {
      toast.error(error.response?.data?.error || 'Could not evaluate the plan');
      setPreview(null);
      onPreviewChange(null);
      return null;
    } finally {
      setLoading(false);
    }
  }, [onPreviewChange]);

  useEffect(() => {
    if (open) {
      void fetchTasks();
      void previewPlan();
    } else {
      setPreview(null);
      onPreviewChange(null);
    }
  }, [open, events, onPreviewChange, previewPlan, fetchTasks]);

  const addTask = async event => {
    event.preventDefault();
    if (!title.trim()) return;

    setLoading(true);
    try {
      await axios.post(`${API_BASE_URL}/tasks`, {
        title: title.trim(),
        priority: 'medium',
        category: 'Work',
        duration,
        earliest_start: formatLocalDateTime(new Date()),
        deadline,
        preferred_time: { enabled: false, start: null, end: null },
      });
      setTitle('');
      await fetchTasks();
      await previewPlan();
      toast.success('Task added to the plan');
    } catch (error) {
      toast.error(error.response?.data?.error || 'Could not add task');
    } finally {
      setLoading(false);
    }
  };

  const applyPlan = async () => {
    if (!preview || (!(preview.moves || []).length && !(preview.new_allocations || []).length)) return;
    setLoading(true);
    try {
      await axios.post(`${API_BASE_URL}/planning/apply`, {
        plan_id: preview.plan_id,
        moves: preview.moves,
        new_allocations: preview.new_allocations || [],
      });
      await onRefresh();
      await fetchTasks();
      await previewPlan();
      toast.success('Flexible tasks rescheduled');
    } catch (error) {
      toast.error(error.response?.data?.error || 'Could not apply plan');
    } finally {
      setLoading(false);
    }
  };

  const startEditing = task => {
    setEditingId(task.id);
    setEditTitle(task.title);
    setEditDuration(Number(task.duration || 60));
    setEditDeadline(task.deadline ? task.deadline.slice(0, 16) : defaultDeadline());
  };

  const saveTask = async event => {
    event.preventDefault();
    setLoading(true);
    try {
      await axios.put(`${API_BASE_URL}/tasks/${editingId}`, {
        title: editTitle.trim(),
        duration: editDuration,
        deadline: editDeadline,
      });
      setEditingId(null);
      await onRefresh();
      await fetchTasks();
      toast.success('Task updated');
    } catch (error) {
      toast.error(error.response?.data?.error || 'Could not update task');
    } finally {
      setLoading(false);
    }
  };

  const removeTask = async (task, completed = false) => {
    setLoading(true);
    try {
      await axios.post(`${API_BASE_URL}/tasks/${task.id}/${completed ? 'complete' : 'cancel'}`);
      await onRefresh();
      await fetchTasks();
      toast.success(completed ? 'Task completed' : 'Task removed');
    } catch (error) {
      toast.error(error.response?.data?.error || 'Could not remove task');
    } finally {
      setLoading(false);
    }
  };

  const removeAllocation = async task => {
    setLoading(true);
    try {
      await axios.post(`${API_BASE_URL}/tasks/${task.id}/unschedule`);
      await onRefresh();
      await fetchTasks();
      await previewPlan();
      toast.success('Time block removed; task kept in inbox');
    } catch (error) {
      toast.error(error.response?.data?.error || 'Could not remove time block');
    } finally {
      setLoading(false);
    }
  };

  const toggleLock = async task => {
    setLoading(true);
    try {
      await axios.post(`${API_BASE_URL}/events/${task.allocation.id}/lock`);
      await onRefresh();
      await fetchTasks();
      await previewPlan();
      toast.success(task.allocation.locked ? 'Time block unlocked' : 'Time block locked');
    } catch (error) {
      toast.error(error.response?.data?.error || 'Could not change lock state');
    } finally {
      setLoading(false);
    }
  };

  if (!open) return null;

  return (
    <aside className="task-lane" aria-label="Flexible tasks and schedule plan">
      <header className="task-lane-header">
        <div>
          <h2>Plan your time</h2>
          <p>{openTasks.length === 0 ? 'Capture work even when the calendar is full.' : `${openTasks.length} open task${openTasks.length === 1 ? '' : 's'}`}</p>
        </div>
        <button type="button" className="lane-close" onClick={onClose} aria-label="Close task lane">
          <svg viewBox="0 0 16 16" aria-hidden="true">
            <path d="m4 4 8 8m0-8-8 8" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
          </svg>
        </button>
      </header>

      <form className="task-capture" onSubmit={addTask}>
        <label className="visually-hidden" htmlFor="task-title">New flexible task</label>
        <input
          id="task-title"
          value={title}
          onChange={event => setTitle(event.target.value)}
          placeholder="What needs time?"
          autoFocus
        />
        <button type="submit" disabled={loading || !title.trim()} aria-label="Add task">
          <svg viewBox="0 0 16 16" aria-hidden="true">
            <path d="M8 3v10M3 8h10" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
          </svg>
        </button>
        <details className="task-timing">
          <summary>Set duration and due date</summary>
          <div className="task-timing-fields">
            <label>
              Duration
              <select value={duration} onChange={event => setDuration(Number(event.target.value))}>
                <option value={30}>30 minutes</option>
                <option value={60}>1 hour</option>
                <option value={90}>1.5 hours</option>
                <option value={120}>2 hours</option>
              </select>
            </label>
            <label>
              Due
              <input type="datetime-local" value={deadline} onChange={event => setDeadline(event.target.value)} />
            </label>
          </div>
        </details>
      </form>

      <section className="task-queue" aria-label="Unfinished flexible tasks">
        <div className="lane-section-heading">
          <h3>Flexible work</h3>
          <button type="button" onClick={previewPlan} disabled={loading}>
            {loading ? 'Checking…' : 'Preview week'}
          </button>
        </div>

        {inboxTasks.length === 0 ? (
          <p className="queue-empty">Your commitments stay fixed. Add a task and Tempora will look for a clear window.</p>
        ) : (
          <ul className="task-list">
            {inboxTasks.map(task => (
              <li className={`task-item priority-${task.priority || 'medium'}`} key={task.id}>
                {editingId === task.id ? (
                  <form className="task-edit" onSubmit={saveTask}>
                    <label className="visually-hidden" htmlFor={`edit-title-${task.id}`}>Task title</label>
                    <input
                      id={`edit-title-${task.id}`}
                      value={editTitle}
                      onChange={event => setEditTitle(event.target.value)}
                    />
                    <div className="task-edit-fields">
                      <label>
                        Duration
                        <select value={editDuration} onChange={event => setEditDuration(Number(event.target.value))}>
                          <option value={30}>30 min</option>
                          <option value={60}>1 hour</option>
                          <option value={90}>1.5 hours</option>
                          <option value={120}>2 hours</option>
                        </select>
                      </label>
                      <label>
                        Due
                        <input
                          type="datetime-local"
                          value={editDeadline}
                          onChange={event => setEditDeadline(event.target.value)}
                        />
                      </label>
                    </div>
                    <div className="task-edit-actions">
                      <button type="submit" disabled={loading || !editTitle.trim()}>Save</button>
                      <button type="button" onClick={() => setEditingId(null)}>Cancel</button>
                    </div>
                  </form>
                ) : (
                  <>
                    <button
                      type="button"
                      className="task-complete"
                      onClick={() => removeTask(task, true)}
                      aria-label={`Complete ${task.title}`}
                    >
                      <svg viewBox="0 0 18 18" aria-hidden="true">
                        <circle cx="9" cy="9" r="6.5" />
                        <path d="m6 9 2 2 4-4" />
                      </svg>
                    </button>
                    <div className="task-item-copy">
                      <strong>{task.title}</strong>
                      <span>
                        {task.duration ? `${task.duration} min` : 'Flexible'}
                        {task.deadline && ` · Due ${new Date(task.deadline).toLocaleDateString([], { weekday: 'short', month: 'short', day: 'numeric' })}`}
                      </span>
                    </div>
                    <details className="task-actions-menu">
                      <summary aria-label={`Actions for ${task.title}`}>
                        <svg viewBox="0 0 16 16" aria-hidden="true">
                          <circle cx="3" cy="8" r="1.2" fill="currentColor" />
                          <circle cx="8" cy="8" r="1.2" fill="currentColor" />
                          <circle cx="13" cy="8" r="1.2" fill="currentColor" />
                        </svg>
                      </summary>
                      <div>
                        <button type="button" onClick={() => startEditing(task)}>Edit task</button>
                        <button type="button" onClick={() => removeTask(task)}>Remove task</button>
                      </div>
                    </details>
                  </>
                )}
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="task-queue" aria-label="Scheduled tasks">
        <div className="lane-section-heading"><h3>Scheduled</h3><span>{scheduledTasks.length}</span></div>
        {scheduledTasks.length === 0 ? (
          <p className="queue-empty">Tasks with a time block will appear here.</p>
        ) : (
          <ul className="task-list">
            {scheduledTasks.map(task => (
              <li className={`task-item priority-${task.priority || 'medium'}`} key={task.id}>
                {editingId === task.id ? (
                  <form className="task-edit" onSubmit={saveTask}>
                    <label className="visually-hidden" htmlFor={`edit-title-${task.id}`}>Task title</label>
                    <input
                      id={`edit-title-${task.id}`}
                      value={editTitle}
                      onChange={event => setEditTitle(event.target.value)}
                    />
                    <div className="task-edit-fields">
                      <label>
                        Duration
                        <select value={editDuration} onChange={event => setEditDuration(Number(event.target.value))}>
                          <option value={30}>30 min</option>
                          <option value={60}>1 hour</option>
                          <option value={90}>1.5 hours</option>
                          <option value={120}>2 hours</option>
                        </select>
                      </label>
                      <label>
                        Due
                        <input type="datetime-local" value={editDeadline} onChange={event => setEditDeadline(event.target.value)} />
                      </label>
                    </div>
                    <div className="task-edit-actions">
                      <button type="submit" disabled={loading || !editTitle.trim()}>Save</button>
                      <button type="button" onClick={() => setEditingId(null)}>Cancel</button>
                    </div>
                  </form>
                ) : (
                  <>
                    <button
                      type="button"
                      className="task-complete"
                      onClick={() => removeTask(task, true)}
                      aria-label={`Complete ${task.title}`}
                    >
                      <svg viewBox="0 0 18 18" aria-hidden="true">
                        <circle cx="9" cy="9" r="6.5" />
                        <path d="m6 9 2 2 4-4" />
                      </svg>
                    </button>
                    <div className="task-item-copy">
                      <strong>{task.title}</strong>
                      <span>
                        {task.duration} min · {new Date(task.allocation.start).toLocaleString([], { weekday: 'short', hour: 'numeric', minute: '2-digit' })}
                        {task.allocation.locked ? ' · Locked' : ''}
                      </span>
                    </div>
                    <details className="task-actions-menu">
                      <summary aria-label={`Actions for ${task.title}`}>
                        <svg viewBox="0 0 16 16" aria-hidden="true">
                          <circle cx="3" cy="8" r="1.2" fill="currentColor" />
                          <circle cx="8" cy="8" r="1.2" fill="currentColor" />
                          <circle cx="13" cy="8" r="1.2" fill="currentColor" />
                        </svg>
                      </summary>
                      <div>
                        <button type="button" onClick={() => startEditing(task)}>Edit task</button>
                        <button type="button" onClick={() => toggleLock(task)}>
                          {task.allocation.locked ? 'Unlock block' : 'Lock block'}
                        </button>
                        <button type="button" onClick={() => removeAllocation(task)}>Remove block</button>
                        <button type="button" onClick={() => removeTask(task)}>Cancel task</button>
                      </div>
                    </details>
                  </>
                )}
              </li>
            ))}
          </ul>
        )}
      </section>

      {completedTasks.length > 0 && (
        <details className="task-queue completed-tasks">
          <summary>Completed ({completedTasks.length})</summary>
          <ul className="task-list">
            {completedTasks.map(task => (
              <li className="task-item" key={task.id}>
                <div className="task-item-copy"><strong>{task.title}</strong><span>Completed</span></div>
                <button type="button" onClick={async () => {
                  setLoading(true);
                  try {
                    await axios.post(`${API_BASE_URL}/tasks/${task.id}/reopen`);
                    await onRefresh();
                    await fetchTasks();
                    await previewPlan();
                    toast.success('Task reopened');
                  } catch (error) {
                    toast.error(error.response?.data?.error || 'Could not reopen task');
                  } finally {
                    setLoading(false);
                  }
                }} disabled={loading}>Reopen</button>
              </li>
            ))}
          </ul>
        </details>
      )}

      <section className="schedule-preview" aria-label="Suggested schedule changes" aria-live="polite">
        <div className="lane-section-heading">
          <h3>Schedule preview</h3>
          {preview?.moves?.length > 0 && <span>{preview.moves.length} suggested</span>}
        </div>

        {!preview ? (
          <>
            <p className="preview-empty">Preview to see where work could fit.</p>
            <button type="button" className="apply-plan" onClick={previewPlan} disabled={loading}>
              {loading ? 'Preparing…' : 'Apply schedule'}
            </button>
          </>
        ) : preview.moves.length === 0 && !(preview.new_allocations || []).length ? (
          <>
            <p className="preview-empty">
              {preview.infeasible.length
                ? `No clear window for ${preview.infeasible.length} task${preview.infeasible.length === 1 ? '' : 's'}.`
                : 'Your current plan holds. No moves needed.'}
            </p>
            <button type="button" className="apply-plan" disabled>
              Apply schedule
            </button>
          </>
        ) : (
          <>
            <ul className="suggested-moves">
              {(preview.moves || []).concat((preview.new_allocations || []).map(allocation => ({
                ...allocation,
                id: `new-${allocation.task_id}`,
                old_start: null,
                new_start: allocation.new_start,
              }))).map(move => (
                <li className="suggested-move" key={move.id}>
                  <strong>{move.title}</strong>
                  <div className="move-route">
                    <time dateTime={move.old_start}>{move.old_start ? formatDateTime(move.old_start) : 'Inbox'}</time>
                    <svg viewBox="0 0 18 12" aria-hidden="true">
                      <path d="M1 6h15m-4-4 4 4-4 4" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
                    </svg>
                    <time dateTime={move.new_start}>{formatDateTime(move.new_start)}</time>
                  </div>
                  <p>{move.reason}</p>
                </li>
              ))}
            </ul>
            <button type="button" className="apply-plan" onClick={applyPlan} disabled={loading}>
              {loading ? 'Applying…' : `Apply ${(preview.moves.length || 0) + (preview.new_allocations?.length || 0)} change${(preview.moves.length || 0) + (preview.new_allocations?.length || 0) === 1 ? '' : 's'}`}
            </button>
          </>
        )}

        {preview?.infeasible?.length > 0 && (
          <ul className="infeasible-tasks">
            {preview.infeasible.map(task => (
              <li key={task.id}>
                <strong>{task.title}</strong>
                <span>{task.reason || 'No available time before its deadline'}</span>
              </li>
            ))}
          </ul>
        )}
      </section>

    </aside>
  );
}
