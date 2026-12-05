import Dialog from './Dialog';
import './Analytics.css';
import { ReviewAttention } from './WorkspaceDialogs';

const days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];
const dates = new Intl.DateTimeFormat(undefined, { timeZone: 'UTC', month: 'short', day: 'numeric', year: 'numeric' });

const duration = value => {
  const minutes = Math.round(value);
  return minutes >= 60 ? `${Math.floor(minutes / 60)}h ${minutes % 60}m` : `${minutes} min`;
};

function WorkStatistics({ work, openWork, projects, capacity, attention, onTask }) {
  return <>
    <h3>Work this week</h3>
    <dl className="stats-metrics">
      <div><dt>Planned work</dt><dd>{duration(work.planned_minutes)}</dd></div>
      <div><dt>Actual effort dated to this week</dt><dd>{work.actual_minutes == null ? 'Unreported' : duration(work.actual_minutes)}</dd></div>
      {work.unattributed_minutes > 0 && <div><dt>Undated effort from this week’s completions</dt>
        <dd>{duration(work.unattributed_minutes)}</dd></div>}
      {work.inconsistent_task_reports > 0 && <div><dt>Task totals below their dated reports</dt>
        <dd>{work.inconsistent_task_reports}</dd></div>}
      <div><dt>Tasks completed</dt><dd>{work.completed_tasks}</dd></div>
      <div><dt>Blocks reported completed</dt><dd>{work.completed_blocks}</dd></div>
      {work.missed_blocks > 0 && <div><dt>Blocks reported missed</dt><dd>{work.missed_blocks}</dd></div>}
      {work.unconfirmed_blocks > 0 && <div><dt>Unconfirmed blocks</dt><dd>{work.unconfirmed_blocks}</dd></div>}
      <div><dt>Available for planning</dt><dd>{duration(capacity.minutes)}</dd></div>
      {work.estimate_comparisons > 0 && <div><dt>Mean error from original estimate</dt>
        <dd>{duration(work.mean_absolute_error_minutes)} · {work.estimate_comparisons} {work.estimate_comparisons === 1 ? 'report' : 'reports'}</dd></div>}
    </dl>
    <details className="stats-details">
      <summary>Current work</summary>
      <dl className="stats-metrics">
        <div><dt>Estimated remaining effort</dt><dd>{duration(openWork.remaining_minutes)}</dd></div>
        <div><dt>Allocated</dt><dd>{duration(openWork.allocated_minutes)}</dd></div>
        <div><dt>Unallocated</dt><dd>{duration(openWork.unallocated_minutes)}</dd></div>
        <div><dt>Unresolved tasks</dt><dd>{openWork.unresolved_tasks}</dd></div>
      </dl>
    </details>
    <ReviewAttention entries={attention} onTask={onTask} />
    {projects.length > 0 && <details className="stats-details">
      <summary>Project progress</summary>
      <dl className="stats-metrics">{projects.map(project => <div key={project.id}>
        <dt>{project.title}</dt><dd>{project.completed_tasks} of {project.task_ids.length} complete · {duration(project.remaining_minutes)} remaining</dd>
      </div>)}</dl>
    </details>}
  </>;
}

export default function Analytics({ statistics, onClose, onWeekChange, loading, error, onRetry, onTask }) {
  const totals = statistics?.summary;
  const values = days.map(day => statistics?.daily_breakdown?.[day]?.duration || 0);
  const max = Math.max(...values, 1);
  const categories = Object.entries(statistics?.category_durations || {}).sort(([, a], [, b]) => b - a);
  const total = categories.reduce((sum, [, value]) => sum + value, 0);
  let range = '';
  if (statistics?.week_start) {
    const start = new Date(`${statistics.week_start.slice(0, 10)}T00:00:00Z`);
    const end = new Date(`${statistics.week_end.slice(0, 10)}T00:00:00Z`);
    end.setUTCDate(end.getUTCDate() - 1);
    range = dates.formatRange(start, end);
  }
  return (
    <Dialog title="Weekly statistics" onClose={onClose}>
      <div className="dialog-body stats-body" aria-busy={loading}>
        <div className="stats-navigation">
          <button type="button" className="quiet-button square-button" disabled={loading} onClick={() => onWeekChange(-1)} aria-label="Previous statistics week">‹</button>
          <strong aria-live="polite">{range || 'Calendar week'}</strong>
          <button type="button" className="quiet-button square-button" disabled={loading} onClick={() => onWeekChange(1)} aria-label="Next statistics week">›</button>
        </div>
        {loading && <p role="status">Loading weekly statistics…</p>}
        {error && <p className="work-error" role="alert">{error} <button type="button" onClick={onRetry}>Retry</button></p>}
        {!loading && !error && statistics?.work && <WorkStatistics work={statistics.work}
          openWork={statistics.open_work} projects={statistics.projects} capacity={statistics.capacity}
          attention={statistics.attention} onTask={onTask} />}
        {!loading && !error && !totals?.total_events && <p className="lane-empty">No scheduled events for this week.</p>}
        {!loading && !error && totals?.total_events > 0 && <>
          <div className="stats-totals">
            <div><strong>{duration(totals.total_hours * 60)}</strong><span>Scheduled time</span></div>
            <div><strong>{totals.total_events}</strong><span>Calendar events</span></div>
          </div>
          <h3>Time by day</h3>
          <ul className="stats-rows">
            {days.map((day, index) => <li key={day}>
              <span>{day.slice(0, 3)}</span>
              <span className="stats-track" aria-hidden="true"><i style={{ width: `${100 * values[index] / max}%` }} /></span>
              <span>{duration(values[index])}</span>
            </li>)}
          </ul>
          <h3>Time by category</h3>
          <ul className="stats-rows category-stats">
            {categories.map(([category, value]) => <li key={category} className={`category-${category.toLowerCase()}`}>
              <span>{category}</span>
              <span className="stats-track" aria-hidden="true"><i style={{ width: `${100 * value / total}%` }} /></span>
              <span>{duration(value)}</span>
            </li>)}
          </ul>
        </>}
      </div>
    </Dialog>
  );
}
