import React, { useEffect } from 'react';
import { Pie, Bar, Doughnut } from 'react-chartjs-2';
import { Chart as ChartJS, ArcElement, BarElement, CategoryScale, LinearScale, Tooltip, Legend } from 'chart.js';
import './Analytics.css';

// Register Chart.js components
ChartJS.register(ArcElement, BarElement, CategoryScale, LinearScale, Tooltip, Legend);

ChartJS.defaults.font.family = 'system-ui, -apple-system, sans-serif';

// Chart color palette
const CATEGORY_COLORS = {
  'Work': '#5d7a8c',
  'Meeting': '#8e7a9a',
  'Personal': '#7ba372',
  'Recreational': '#d4a574',
  'Meal': '#c77c7c'
};
const CATEGORY_COLOR_TOKENS = {
  Work: '--cobalt',
  Meeting: '--violet',
  Personal: '--jade',
  Recreational: '--citrus',
  Meal: '--coral',
};

const Analytics = ({ statistics, onClose, onWeekChange, weekOffset, theme }) => {
  useEffect(() => {
    ChartJS.defaults.color = theme === 'light' ? '#686570' : '#c7c8d7';
    ChartJS.defaults.borderColor = theme === 'light' ? '#e5e3df' : '#353a56';
  }, [theme]);

  // Chart configuration helpers
  const getPieChartConfig = (categoryDurations) => {
    if (!categoryDurations || Object.keys(categoryDurations).length === 0) {
      return {
        labels: [],
        datasets: [{
          data: [],
          backgroundColor: [],
          hoverBackgroundColor: []
        }]
      };
    }
    
    const categories = Object.keys(categoryDurations);
    const colors = categories.map(cat => CATEGORY_COLORS[cat] || '#95a5a6');
    
    return {
      labels: categories,
      datasets: [
        {
          data: Object.values(categoryDurations).map(duration => Math.round(duration * 10) / 10),
          backgroundColor: colors,
          hoverBackgroundColor: colors
        }
      ]
    };
  };

  const getBarChartConfig = (dailyBreakdown) => {
    const days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];
    const counts = days.map(day => dailyBreakdown[day]?.count || 0);
    return {
      labels: days,
      datasets: [
        {
          label: 'Events per Day',
          data: counts,
          backgroundColor: '#3498db',
          borderRadius: 6,
          maxBarThickness: 32,
        }
      ]
    };
  };

  const getDonutChartConfig = (priorityDurations) => {
    if (!priorityDurations || Object.keys(priorityDurations).length === 0) {
      return {
        labels: [],
        datasets: [{
          data: [],
          backgroundColor: [],
          hoverBackgroundColor: []
        }]
      };
    }

    const priorityColors = {
      'high': '#c77c7c',
      'medium': '#d4a574',
      'low': '#7ba372'
    };

    const labels = Object.keys(priorityDurations).map(p => 
      p.charAt(0).toUpperCase() + p.slice(1) + ' Priority'
    );
    const data = Object.values(priorityDurations).map(duration => Math.round(duration));
    const colors = Object.keys(priorityDurations).map(p => priorityColors[p] || '#95a5a6');

    return {
      labels: labels,
      datasets: [
        {
          data: data,
          backgroundColor: colors,
          hoverBackgroundColor: colors,
          borderWidth: 2,
          borderColor: '#252930'
        }
      ]
    };
  };

  if (!statistics) return null;

  const handleOverlayClick = (e) => {
    if (e.target.className === 'analytics-overlay') {
      onClose();
    }
  };

  const hasWeeklyEvents = statistics.summary?.total_events > 0;
  const firstDay = new Date(`${statistics.week_start.slice(0, 10)}T00:00:00Z`);
  const lastDay = new Date(`${statistics.week_end.slice(0, 10)}T00:00:00Z`);
  lastDay.setUTCDate(lastDay.getUTCDate() - 1);
  const formatDay = new Intl.DateTimeFormat(undefined, { timeZone: 'UTC', dateStyle: 'short' });
  return (
    <div className="analytics-overlay" onClick={handleOverlayClick}>
      <section className="analytics-modal" role="dialog" aria-modal="true" aria-labelledby="analytics-title">
        <div className="analytics-header">
          <h3 id="analytics-title">Weekly statistics</h3>
          <button type="button" className="close-button" onClick={onClose} aria-label="Close analytics">×</button>
        </div>

        <div className="analytics-content">
            <div className="week-navigation">
              <button 
                className="week-nav-button" 
                onClick={() => onWeekChange(-1)}
                title="Previous Week"
              >
                ← Previous Week
              </button>
              <p className="analytics-date-range">
                {weekOffset === 0 && <span className="current-week-badge">Current Week • </span>}
                {weekOffset < 0 && <span className="past-week-badge">{Math.abs(weekOffset)} {Math.abs(weekOffset) === 1 ? 'week' : 'weeks'} ago • </span>}
                {weekOffset > 0 && <span className="future-week-badge">{weekOffset} {weekOffset === 1 ? 'week' : 'weeks'} ahead • </span>}
                {formatDay.formatRange(firstDay, lastDay)}
              </p>
              <button 
                className="week-nav-button" 
                onClick={() => onWeekChange(1)}
                title="Next Week"
              >
                Next Week →
              </button>
            </div>

            {hasWeeklyEvents ? (
              <>
            {statistics.summary && (
              <div className="summary-cards">
                <div className="summary-card">
                  <div className="card-icon">📅</div>
                  <div className="card-content">
                    <div className="card-value">{statistics.summary.total_events}</div>
                    <div className="card-label">Total Events</div>
                  </div>
                </div>
                
                <div className="summary-card">
                  <div className="card-icon">⏰</div>
                  <div className="card-content">
                    <div className="card-value">{statistics.summary.total_hours}h</div>
                    <div className="card-label">Scheduled hours</div>
                  </div>
                </div>
                
                <div className="summary-card">
                  <div className="card-icon">📊</div>
                  <div className="card-content">
                    <div className="card-value">{statistics.summary.avg_events_per_day}</div>
                    <div className="card-label">Events per active day</div>
                  </div>
                </div>
                
                <div className="summary-card">
                  <div className="card-icon">⚡</div>
                  <div className="card-content">
                    <div className="card-value">{statistics.summary.avg_event_duration} min</div>
                    <div className="card-label">Avg Duration</div>
                  </div>
                </div>
                
                <div className="summary-card">
                  <div className="card-icon">💼</div>
                  <div className="card-content">
                    <div className="card-value">{statistics.summary.work_and_meeting_hours}h</div>
                    <div className="card-label">Work and meeting time</div>
                  </div>
                </div>
                
                <div className="summary-card">
                  <div className="card-icon">☕</div>
                  <div className="card-content">
                    <div className="card-value">{statistics.summary.meal_hours}h</div>
                    <div className="card-label">Meal time</div>
                  </div>
                </div>
                
                {statistics.summary.busiest_day && (
                  <div className="summary-card highlight">
                    <div className="card-icon">🔥</div>
                    <div className="card-content">
                      <div className="card-value">{statistics.summary.busiest_day.day}</div>
                      <div className="card-label">{statistics.summary.busiest_day.event_count} events, {statistics.summary.busiest_day.total_hours}h</div>
                    </div>
                  </div>
                )}
              </div>
            )}
            
            <div className="charts-section">
              <div className="charts-section-header">
                <span className="icon">📈</span>
                <h3>Visual Analytics</h3>
              </div>
              
              <div className="charts-container">
                <div className="bar-chart-container">
                  <h4>Daily activity</h4>
                  <div className="chart-wrapper">
                    <Bar
                      data={getBarChartConfig(statistics.daily_breakdown)}
                      options={{
                        responsive: true,
                        maintainAspectRatio: false,
                        plugins: {
                          legend: { display: false },
                          tooltip: { enabled: true }
                        },
                        scales: {
                          x: { grid: { display: false } },
                          y: { beginAtZero: true }
                        }
                      }}
                    />
                  </div>
                </div>

                <div className="pie-chart-container">
                  <h4>Time by category</h4>
                  <div className="chart-wrapper">
                    {Object.keys(statistics.category_durations || {}).length > 0 ? (
                      <Pie
                        data={getPieChartConfig(statistics.category_durations)}
                        options={{
                          responsive: true,
                          maintainAspectRatio: false,
                          plugins: { legend: { position: 'bottom' } }
                        }}
                      />
                    ) : <p className="chart-empty">No category totals for this week.</p>}
                  </div>
                </div>

                <div className="donut-chart-container">
                  <h4>Time by priority</h4>
                  <div className="chart-wrapper">
                    {Object.keys(statistics.priority_durations || {}).length > 0 ? (
                      <Doughnut
                        data={getDonutChartConfig(statistics.priority_durations)}
                        options={{
                          responsive: true,
                          maintainAspectRatio: false,
                          plugins: { legend: { position: 'bottom' } }
                        }}
                      />
                    ) : <p className="chart-empty">No priority totals for this week.</p>}
                  </div>
                </div>
              </div>
            </div>
              </>
            ) : (
              <div className="analytics-empty" role="status">
                <h4>No scheduled events this week</h4>
                <p>Weekly totals appear when events are scheduled.</p>
              </div>
            )}
        </div>
      </section>
    </div>
  );
};

export default Analytics;
