import { useEffect, useState } from 'react';
import Dialog from './Dialog';
import FormField from './FormField';
import { SCHEDULE_TIME_ZONE } from '../utils/constants';

const reportDate = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeZone: SCHEDULE_TIME_ZONE });

function Elapsed({ session }) {
  const { active_seconds: seconds, state } = session;
  const [elapsed, setElapsed] = useState(seconds);
  useEffect(() => {
    const received = Date.now();
    setElapsed(seconds);
    if (state !== 'active') return;
    const timer = window.setInterval(() => {
      setElapsed(seconds + Math.min(45, Math.max(0, Math.floor((Date.now() - received) / 1000))));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [seconds, state]);
  return <p className="focus-clock" aria-label="Measured active time">
    {Math.floor(elapsed / 60)}:{String(elapsed % 60).padStart(2, '0')}
  </p>;
}

function EffortForm({ session, change, busy, onReport }) {
  const [actual, setActual] = useState(() => Math.max(1, Math.round(session.active_seconds / 60)));
  const [remaining, setRemaining] = useState('');
  const [complete, setComplete] = useState(false);
  const [total, setTotal] = useState('');
  return <form className="work-form" onSubmit={async event => {
    event.preventDefault();
    const saved = await change('confirm', {
      id: session.id, actual_minutes: Number(actual), complete,
      remaining_minutes: !complete && remaining ? Number(remaining) : null,
      total_minutes: complete && total ? Number(total) : null,
    });
    if (saved) onReport();
  }}>
    <p>Review the measured time and enter the actual work you want to record.</p>
    {!session.block_id && <p className="task-meta">Effort date {reportDate.format(new Date(session.started_at))} (Berlin)</p>}
    <FormField label="Actual minutes" type="number" min={1} required value={actual}
      onChange={event => setActual(event.target.value)} />
    <label className="check-label"><input type="checkbox" checked={complete}
      onChange={event => setComplete(event.target.checked)} /> Complete task</label>
    {complete ? <FormField label="Total task effort in minutes (optional)" type="number" min={1} value={total}
      onChange={event => setTotal(event.target.value)} /> :
      <FormField label="Updated remaining minutes (optional)" type="number" min={1} value={remaining}
        onChange={event => setRemaining(event.target.value)} />}
    <button className="primary-button" disabled={busy}>Confirm effort</button>
  </form>;
}

export default function FocusDialog({ focus, target, onClose, onReport, onTasks }) {
  const { session, error, busy, change } = focus;
  const [discard, setDiscard] = useState(false);
  const act = action => change(action, { id: session.id });
  return <Dialog title="Focus" onClose={() => !busy && onClose()}>
    <div className="dialog-body work-form" aria-busy={busy}>
      {session ? <>
        <h3>{session.title}</h3>
        <p>{session.block_id ? 'Planned work block' : 'Work outside a planned block'}</p>
        <Elapsed key={session.id} session={session} />
        <p role="status">{({ active: 'Running', paused: 'Paused', finished: 'Ready to review' })[session.state]}</p>
        {session.interrupted && <p>Tempora paused after losing contact with the timer. Review any work done during the gap.</p>}
        {session.state === 'active' && <p className="task-meta">Keep Tempora visible to measure work. Time is saved only when you confirm a report.</p>}
        {session.state === 'finished' ? <EffortForm session={session} change={change} busy={busy} onReport={onReport} /> :
          <div className="dialog-actions">
            {session.state === 'active'
              ? <button type="button" className="quiet-button" disabled={busy} onClick={() => act('pause')}>Pause</button>
              : <button type="button" className="quiet-button" disabled={busy} onClick={() => act('resume')}>Resume</button>}
            <button type="button" className="primary-button" disabled={busy} onClick={() => act('finish')}>Finish session</button>
          </div>}
        {discard ? <div className="dialog-actions">
          <button type="button" className="quiet-button" onClick={() => setDiscard(false)}>Keep session</button>
          <button type="button" className="danger-button" disabled={busy} onClick={async () => {
            if (await act('discard')) onClose();
          }}>Discard without reporting</button>
        </div> : <button type="button" className="quiet-button" disabled={busy} onClick={() => setDiscard(true)}>Discard session</button>}
      </> : target.task_id ? <>
        <h3>{target.title}</h3>
        <p>{target.block_id ? 'Measure effort for this work block.' : 'Measure work outside a planned block.'}</p>
        <button type="button" className="primary-button" disabled={busy}
          onClick={() => change('start', { task_id: target.task_id, block_id: target.block_id })}>Start focus</button>
      </> : <>
        <p>Choose Focus in an open task or work block to start measuring effort.</p>
        <button type="button" className="quiet-button" onClick={onTasks}>Open tasks</button>
      </>}
      {error && <p className="work-error" role="alert">{error}</p>}
    </div>
  </Dialog>;
}
