import { useEffect, useState } from 'react';
import Dialog from './Dialog';
import FormField from './FormField';
import { SCHEDULE_TIME_ZONE } from '../utils/constants';

const reportDate = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeZone: SCHEDULE_TIME_ZONE });
const checkpointTime = new Intl.DateTimeFormat(undefined, {
  dateStyle: 'short', timeStyle: 'medium', timeZone: SCHEDULE_TIME_ZONE,
});

function Elapsed({ session }) {
  const [elapsed, setElapsed] = useState(session.active_seconds);
  useEffect(() => {
    const { active_seconds: seconds, state } = session;
    const received = performance.now();
    setElapsed(seconds);
    if (state !== 'active') return;
    const timer = window.setInterval(() => {
      setElapsed(seconds + Math.floor((performance.now() - received) / 1000));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [session]);
  return <p className="focus-clock" aria-label="Measured active time">
    {Math.floor(elapsed / 60)}:{String(elapsed % 60).padStart(2, '0')}
  </p>;
}

function EffortForm({ session, change, busy, onReport }) {
  const [actual, setActual] = useState(() => Math.round(session.active_seconds / 60) || '');
  const [remaining, setRemaining] = useState('');
  const [complete, setComplete] = useState(false);
  const [total, setTotal] = useState('');
  const [outside, setOutside] = useState(false);
  const changedBlock = session.report_target === 'changed_block';
  return <form className="work-form" onSubmit={async event => {
    event.preventDefault();
    const saved = await change('confirm', {
      id: session.id, actual_minutes: Number(actual), complete,
      remaining_minutes: !complete && remaining ? Number(remaining) : null,
      total_minutes: complete && total ? Number(total) : null,
      outside_block: changedBlock && outside,
    });
    if (saved) onReport();
  }}>
    <p>Review the measured time and enter the actual work you want to record.</p>
    {session.report_target !== 'block' && <p className="task-meta">Effort date {reportDate.format(new Date(session.started_at))} (Berlin)</p>}
    {changedBlock && <label className="check-label">
      <input type="checkbox" checked={outside} onChange={event => setOutside(event.target.checked)} />
      Record this effort outside the changed block
    </label>}
    <FormField label="Actual minutes" type="number" min={1} required value={actual}
      onChange={event => setActual(event.target.value)} />
    <label className="check-label"><input type="checkbox" checked={complete}
      onChange={event => setComplete(event.target.checked)} /> Complete task</label>
    {complete ? <FormField label="Total task effort in minutes (optional)" type="number" min={1} value={total}
      onChange={event => setTotal(event.target.value)} /> :
      <FormField label="Updated remaining minutes (optional)" type="number" min={1} value={remaining}
        onChange={event => setRemaining(event.target.value)} />}
    <button className="primary-button" disabled={busy || (changedBlock && !outside)}>Confirm effort</button>
  </form>;
}

export default function FocusDialog({ focus, target, onClose, onReport, onTasks }) {
  const { session, error, busy, change, refresh } = focus;
  const [discard, setDiscard] = useState(false);
  const active = session?.state === 'active';
  useEffect(() => {
    if (!active) return;
    const request = new AbortController();
    const interval = window.setInterval(() => {
      if (!document.hidden) void refresh(request.signal);
    }, 30000);
    return () => { request.abort(); window.clearInterval(interval); };
  }, [active, refresh]);
  const act = action => change(action, { id: session.id });
  return <Dialog title="Focus" onClose={() => !busy && onClose()}>
    <div className="dialog-body work-form" aria-busy={busy}>
      {session ? <>
        <h3>{session.title}</h3>
        <p>{session.block_id ? 'Planned work block' : 'Work outside a planned block'}</p>
        <Elapsed key={session.id} session={session} />
        <p role="status">{({ active: 'Running', paused: 'Paused', finished: 'Ready to review' })[session.state]}</p>
        {session.gap_start && <p>
          Time after the checkpoint at {checkpointTime.format(new Date(session.gap_start))} (Berlin) needs review.
          {session.gap_end && ` The timer was recovered at ${checkpointTime.format(new Date(session.gap_end))} (Berlin).`}
          {' Add any work from that gap when you confirm effort.'}
        </p>}
        {session.excluded_sleep_seconds > 0 && <p>
          Time excluded during system sleep {Math.floor(session.excluded_sleep_seconds / 60)} min {session.excluded_sleep_seconds % 60} sec.
        </p>}
        {session.clock_changed && <p>The system clock changed. Measured time uses the computer’s awake clock.</p>}
        {session.report_target === 'changed_block' && <p>The planned block changed. You can record effort outside the block after checking for an existing report.</p>}
        {session.report_target === 'task_unavailable' && <p>
          The task is unavailable. Reopen it or undo the change before reporting. This session stays available for review.
        </p>}
        {session.state === 'active' && <p className="task-meta">You can switch tabs or close the workspace while the timer runs. Review and confirm your actual work when you finish.</p>}
        {session.state === 'finished' ? session.report_target !== 'task_unavailable' &&
          <EffortForm key={session.id} session={session} change={change} busy={busy} onReport={onReport} /> :
          <div className="dialog-actions">
            {session.state === 'active'
              ? <button type="button" className="quiet-button" disabled={busy} onClick={() => act('pause')}>Pause</button>
              : <button type="button" className="quiet-button" disabled={busy || session.report_target === 'task_unavailable'}
                onClick={() => act('resume')}>Resume</button>}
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
