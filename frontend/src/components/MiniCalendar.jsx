import { useEffect, useState } from 'react';
import { SCHEDULE_TIME_ZONE } from '../utils/constants';

const localDay = new Intl.DateTimeFormat('sv-SE', {
  timeZone: SCHEDULE_TIME_ZONE, year: 'numeric', month: '2-digit', day: '2-digit',
});
const monthFormat = new Intl.DateTimeFormat(undefined, { month: 'long', year: 'numeric', timeZone: 'UTC' });
const weekday = new Intl.DateTimeFormat(undefined, { weekday: 'narrow', timeZone: 'UTC' });
const fullDate = new Intl.DateTimeFormat(undefined, { dateStyle: 'full', timeZone: 'UTC' });
const isoDay = date => date.toISOString().slice(0, 10);
const monthOf = date => date.slice(0, 7);
const utcDate = (month, day = 1) => new Date(`${month}-${String(day).padStart(2, '0')}T12:00:00Z`);

export default function MiniCalendar({ date, start, end, view, onPick }) {
  const [month, setMonth] = useState(monthOf(date));
  useEffect(() => setMonth(monthOf(date)), [date]);
  const first = utcDate(month);
  const offset = (first.getUTCDay() + 6) % 7;
  const today = localDay.format(new Date());
  const days = Array.from({ length: 42 }, (_, index) => {
    const day = utcDate(month);
    day.setUTCDate(index + 1 - offset);
    return day;
  });
  const jumpMonth = by => {
    const next = utcDate(month);
    next.setUTCMonth(next.getUTCMonth() + by);
    setMonth(monthOf(isoDay(next)));
  };

  return (
    <section className="mini-calendar" aria-label="Jump to date">
      <div className="mini-calendar-head">
        <h2 aria-live="polite">{monthFormat.format(first)}</h2>
        <button type="button" className="quiet-button" onClick={() => jumpMonth(-1)} aria-label="Previous mini-calendar month">‹</button>
        <button type="button" className="quiet-button" onClick={() => jumpMonth(1)} aria-label="Next mini-calendar month">›</button>
      </div>
      <div className="mini-calendar-grid">
        {Array.from({ length: 7 }, (_, index) => (
          <span key={index} aria-hidden="true">{weekday.format(new Date(Date.UTC(2026, 10, 30 + index)))}</span>
        ))}
        {days.map(day => {
          const value = isoDay(day);
          const visible = view !== 'dayGridMonth' && value >= start && value < end;
          return (
            <button type="button" key={value} aria-label={fullDate.format(day)}
              aria-current={value === today ? 'date' : undefined}
              aria-pressed={value === date}
              className={[visible && 'in-period', monthOf(value) !== month && 'outside-month'].filter(Boolean).join(' ')}
              onClick={() => onPick(value)}>{day.getUTCDate()}</button>
          );
        })}
      </div>
    </section>
  );
}
