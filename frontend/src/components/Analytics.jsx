import Dialog from './Dialog';
import './Analytics.css';

const days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];
const dates = new Intl.DateTimeFormat(undefined, { timeZone: 'UTC', month: 'short', day: 'numeric', year: 'numeric' });

const duration = value => {
  const minutes = Math.round(value);
  return minutes >= 60 ? `${Math.floor(minutes / 60)}h ${minutes % 60}m` : `${minutes} min`;
};

export default function Analytics({ statistics, onClose, onWeekChange, loading, error, onRetry }) {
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
