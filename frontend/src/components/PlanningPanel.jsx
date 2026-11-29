import React, { useEffect, useMemo, useState } from 'react';
import axios from 'axios';
import toast from 'react-hot-toast';
import { API_BASE_URL } from '../utils/constants';
import './PlanningPanel.css';

const defaultDeadline = () => {
  const date = new Date();
  date.setDate(date.getDate() + 1);
  date.setHours(18, 0, 0, 0);
  const offset = date.getTimezoneOffset() * 60000;
  return new Date(date.getTime() - offset).toISOString().slice(0, 16);
};

export default function PlanningPanel({ events, open, onClose, onRefresh }) {
  const [title, setTitle] = useState('');
  const [duration, setDuration] = useState(60);
  const [deadline, setDeadline] = useState(defaultDeadline);
  const [preview, setPreview] = useState(null);
  const [loading, setLoading] = useState(false);
  const [editingId, setEditingId] = useState(null);
  const [editTitle, setEditTitle] = useState('');
  const [editDuration, setEditDuration] = useState(60);
  const [editDeadline, setEditDeadline] = useState('');

  const tasks = useMemo(
    () => events.filter(event => event.type === 'floating'),
    [events],
  );

  useEffect(() => {
    if (open) {
      previewPlan();
    }
  }, [open, events]);

  const previewPlan = async () => {
    setLoading(true);
    try {
      const response = await axios.post(`${API_BASE_URL}/planning/preview`, { horizon_days: 14 });
      setPreview(response.data);
      return response.data;
    } catch (error) {
      toast.error(error.response?.data?.error || 'Could not evaluate the plan');
      return null;
    } finally {
      setLoading(false);
    }
  };

  const addTask = async (event) => {
    event.preventDefault();
    if (!title.trim()) return;

    setLoading(true);
    try {
      await axios.post(`${API_BASE_URL}/events`, {
        type: 'floating',
        title: title.trim(),
        priority: 'medium',
        category: 'Work',
        duration: String(duration),
        earliest_start: new Date().toISOString().slice(0, 16),
        deadline,
        preferred_time: { enabled: false, start: null, end: null },
      });
      setTitle('');
      await onRefresh();
      toast.success('Task added to the plan');
    } catch (error) {
      toast.error(error.response?.data?.error || 'Could not add task');
    } finally {
      setLoading(false);
    }
  };

  const applyPlan = async () => {
    if (!preview?.moves?.length) return;
    setLoading(true);
    try {
      await axios.post(`${API_BASE_URL}/planning/apply`, { moves: preview.moves });
      await onRefresh();
      setPreview(await previewPlan());
      toast.success('Flexible tasks rescheduled');
    } catch (error) {
      toast.error(error.response?.data?.error || 'Could not apply plan');
    } finally {
      setLoading(false);
    }
  };

  const startEditing = (task) => {
    setEditingId(task.id);
    setEditTitle(task.title);
    setEditDuration(Number(task.duration || 60));
    setEditDeadline(task.deadline ? task.deadline.slice(0, 16) : defaultDeadline());
  };

  const saveTask = async (event) => {
    event.preventDefault();
    setLoading(true);
    try {
      await axios.put(`${API_BASE_URL}/events/${editingId}`, {
        title: editTitle.trim(),
        duration: editDuration,
        deadline: editDeadline,
      });
      setEditingId(null);
      await onRefresh();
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
      await axios.delete(`${API_BASE_URL}/events/${task.id}`);
      await onRefresh();
      toast.success(completed ? 'Task completed' : 'Task removed');
    } catch (error) {
      toast.error(error.response?.data?.error || 'Could not remove task');
    } finally {
      setLoading(false);
    }
  };

  if (!open) return null;

  return (
    <aside className="planning-panel" aria-label="Planning">
      <div className="planning-header">
        <div>
          <p className="planning-kicker">Adaptive plan</p>
          <h2>Today</h2>
        </div>
        <button type="button" className="icon-button" onClick={onClose} aria-label="Close planning">×</button>
      </div>

      <form className="quick-task" onSubmit={addTask}>
        <label htmlFor="task-title">Add a task</label>
        <input
          id="task-title"
          value={title}
          onChange={event => setTitle(event.target.value)}
          placeholder="What needs to get done?"
          autoFocus
        />
        <div className="quick-task-fields">
          <label>
            Duration
            <select value={duration} onChange={event => setDuration(Number(event.target.value))}>
              <option value={30}>30m</option>
              <option value={60}>1h</option>
              <option value={90}>1h 30m</option>
              <option value={120}>2h</option>
            </select>
          </label>
          <label>
            Due
            <input type="datetime-local" value={deadline} onChange={event => setDeadline(event.target.value)} />
          </label>
        </div>
        <button type="submit" className="primary-action" disabled={loading || !title.trim()}>
          Add to plan
        </button>
      </form>

      <section className="task-list" aria-label="Flexible tasks">
        <div className="section-heading">
          <span>{tasks.length} flexible</span>
          <button type="button" onClick={previewPlan} disabled={loading}>Replan</button>
        </div>
        {tasks.length === 0 ? (
          <p className="empty-state">Your flexible work is scheduled. Add a task to begin.</p>
        ) : tasks.map(task => (
          editingId === task.id ? (
            <form className="task-edit" key={task.id} onSubmit={saveTask}>
              <input value={editTitle} onChange={event => setEditTitle(event.target.value)} aria-label="Task title" />
              <div className="task-edit-fields">
                <select value={editDuration} onChange={event => setEditDuration(Number(event.target.value))} aria-label="Task duration">
                  <option value={30}>30m</option>
                  <option value={60}>1h</option>
                  <option value={90}>1h 30m</option>
                  <option value={120}>2h</option>
                </select>
                <input type="datetime-local" value={editDeadline} onChange={event => setEditDeadline(event.target.value)} aria-label="Task deadline" />
              </div>
              <div className="task-actions">
                <button type="submit" disabled={loading || !editTitle.trim()}>Save</button>
                <button type="button" onClick={() => setEditingId(null)}>Cancel</button>
              </div>
            </form>
          ) : (
            <div className="task-row" key={task.id}>
              <span className={`task-dot ${task.priority || 'medium'}`} />
              <div className="task-row-content">
                <strong>{task.title}</strong>
                <small>{task.duration ? `${task.duration} min` : 'Flexible'} · due {task.deadline ? task.deadline.slice(0, 16).replace('T', ' ') : 'unspecified'}</small>
                <div className="task-actions">
                  <button type="button" onClick={() => startEditing(task)}>Edit</button>
                  <button type="button" onClick={() => removeTask(task, true)}>Done</button>
                  <button type="button" onClick={() => removeTask(task)}>Remove</button>
                </div>
              </div>
            </div>
          )
        ))}
      </section>

      {preview && (
        <section className="plan-preview" aria-live="polite">
          {preview.moves.length === 0 ? (
            <p className="plan-status">{preview.infeasible.length ? `${preview.infeasible.length} task cannot fit` : 'The plan is already coherent'}</p>
          ) : (
            <>
              <p className="plan-status">{preview.moves.length} proposed {preview.moves.length === 1 ? 'change' : 'changes'}</p>
              {preview.moves.slice(0, 4).map(move => (
                <div className="move-row" key={move.id}>
                  <strong>{move.title}</strong>
                  <span>{new Date(move.new_start).toLocaleString([], { weekday: 'short', hour: '2-digit', minute: '2-digit' })}</span>
                </div>
              ))}
              <button type="button" className="apply-action" onClick={applyPlan} disabled={loading}>
                Apply changes
              </button>
            </>
          )}
        </section>
      )}
    </aside>
  );
}
