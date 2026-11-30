import React, { useState, useEffect } from 'react';
import { Pie, Bar, Doughnut, Line, Radar } from 'react-chartjs-2';
import { Chart as ChartJS, ArcElement, BarElement, CategoryScale, LinearScale, LineElement, PointElement, RadialLinearScale, Tooltip, Legend, Filler } from 'chart.js';
import axios from 'axios';
import toast from 'react-hot-toast';
import ConfirmDialog from './ConfirmDialog';
import './Analytics.css';

// Register Chart.js components
ChartJS.register(ArcElement, BarElement, CategoryScale, LinearScale, LineElement, PointElement, RadialLinearScale, Tooltip, Legend, Filler);

ChartJS.defaults.font.family = 'system-ui, -apple-system, sans-serif';

const API_BASE_URL = import.meta.env.VITE_API_URL || "http://localhost:5000";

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
  const [activeTab, setActiveTab] = useState('weekly');
  const [scoreHistory, setScoreHistory] = useState([]);
  const [goals, setGoals] = useState([]);
  const [insights, setInsights] = useState(null);
  const [loadingHistory, setLoadingHistory] = useState(false);
  const [loadingGoals, setLoadingGoals] = useState(false);
  const [loadingInsights, setLoadingInsights] = useState(false);
  const [historyError, setHistoryError] = useState(false);
  const [goalsError, setGoalsError] = useState(false);
  const [insightsError, setInsightsError] = useState(false);
  const [showGoalForm, setShowGoalForm] = useState(false);
  const [goalToDelete, setGoalToDelete] = useState(null);
  const [deletingGoal, setDeletingGoal] = useState(false);
  const [newGoal, setNewGoal] = useState({
    type: 'health',
    target_value: 80,
    title: '',
    target_date: '',
    description: ''
  });

  useEffect(() => {
    ChartJS.defaults.color = theme === 'light' ? '#686570' : '#c7c8d7';
    ChartJS.defaults.borderColor = theme === 'light' ? '#e5e3df' : '#353a56';
  }, [theme]);

  useEffect(() => {
    if (activeTab === 'trends') {
      fetchScoreHistory();
      fetchGoals();
    } else if (activeTab === 'insights' || activeTab === 'recommendations') {
      fetchInsights();
    }
  }, [activeTab]);

  const fetchScoreHistory = async () => {
    setLoadingHistory(true);
    setHistoryError(false);
    try {
      const response = await axios.get(`${API_BASE_URL}/scores/history?days_back=30`);
      if (!Array.isArray(response.data.history)) {
        throw new Error('The score history response was invalid.');
      }
      setScoreHistory(response.data.history);
    } catch (error) {
      console.error('Error fetching score history:', error);
      setHistoryError(true);
      toast.error('Failed to load score history');
    } finally {
      setLoadingHistory(false);
    }
  };

  const fetchGoals = async () => {
    setLoadingGoals(true);
    setGoalsError(false);
    try {
      const response = await axios.get(`${API_BASE_URL}/goals?active_only=true`);
      if (!Array.isArray(response.data.goals)) {
        throw new Error('The goals response was invalid.');
      }
      setGoals(response.data.goals);
    } catch (error) {
      console.error('Error fetching goals:', error);
      setGoalsError(true);
      toast.error('Failed to load goals');
    } finally {
      setLoadingGoals(false);
    }
  };

  const fetchInsights = async () => {
    setLoadingInsights(true);
    setInsightsError(false);
    try {
      const response = await axios.get(`${API_BASE_URL}/insights?days_back=30`);
      if (!response.data || typeof response.data !== 'object') {
        throw new Error('The insights response was invalid.');
      }
      setInsights(response.data);
    } catch (error) {
      console.error('Error fetching insights:', error);
      setInsightsError(true);
      toast.error('Failed to load insights');
    } finally {
      setLoadingInsights(false);
    }
  };

  const handleCreateGoal = async (event) => {
    event.preventDefault();
    if (!newGoal.title.trim() || !newGoal.target_date) {
      toast.error('Please fill in title and target date');
      return;
    }

    try {
      await axios.post(`${API_BASE_URL}/goals`, newGoal);
      toast.success('Goal created successfully');
      setShowGoalForm(false);
      setNewGoal({ type: 'health', target_value: 80, title: '', target_date: '', description: '' });
      await fetchGoals();
    } catch (error) {
      console.error('Error creating goal:', error);
      toast.error('Failed to create goal');
    }
  };

  const handleDeleteGoal = async () => {
    if (!goalToDelete || deletingGoal) return;
    setDeletingGoal(true);
    try {
      await axios.delete(`${API_BASE_URL}/goals/${goalToDelete.id}`);
      toast.success('Goal deleted');
      setGoalToDelete(null);
      await fetchGoals();
    } catch (error) {
      console.error('Error deleting goal:', error);
      toast.error('Failed to delete goal');
    } finally {
      setDeletingGoal(false);
    }
  };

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

  const getLineChartConfig = (history, scoreType) => {
    if (!history || history.length === 0) {
      return {
        labels: [],
        datasets: [{
          data: [],
          borderColor: '#5ba3b7',
          backgroundColor: 'rgba(91, 163, 183, 0.1)'
        }]
      };
    }

    const dates = history.map(entry => {
      const date = new Date(entry.date);
      return `${date.getMonth() + 1}/${date.getDate()}`;
    });

    const healthScores = history.map(entry => entry.health_score);
    const productivityScores = history.map(entry => entry.productivity_score);

    const datasets = [];
    
    if (scoreType === 'both' || scoreType === 'health') {
      datasets.push({
        label: 'Health Score',
        data: healthScores,
        borderColor: '#7ba372',
        backgroundColor: 'rgba(123, 163, 114, 0.1)',
        tension: 0.4,
        fill: true
      });
    }

    if (scoreType === 'both' || scoreType === 'productivity') {
      datasets.push({
        label: 'Productivity Score',
        data: productivityScores,
        borderColor: '#5d7a8c',
        backgroundColor: 'rgba(93, 122, 140, 0.1)',
        tension: 0.4,
        fill: true
      });
    }

    return {
      labels: dates,
      datasets: datasets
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

  // Time patterns radar chart
  const getTimeRadarConfig = () => {
    if (!insights?.time_patterns?.time_slots) return null;

    const slots = insights.time_patterns.time_slots;
    const slotOrder = [
      "Early Morning (6-9am)",
      "Morning (9am-12pm)",
      "Lunch (12-2pm)",
      "Afternoon (2-5pm)",
      "Evening (5-8pm)",
      "Night (8-11pm)",
      "Late Night/Early Morning",
    ];

    const labels = [];
    const productivity = [];

    slotOrder.forEach(slot => {
      if (slots[slot]) {
        labels.push(slot.split('(')[0].trim());
        productivity.push(slots[slot].avg_productivity);
      }
    });

    if (labels.length === 0) return null;

    return {
      labels: labels,
      datasets: [
        {
          label: 'Productivity Score',
          data: productivity,
          backgroundColor: 'rgba(91, 163, 183, 0.2)',
          borderColor: '#5ba3b7',
          borderWidth: 2,
          pointBackgroundColor: '#5ba3b7',
          pointBorderColor: '#252930',
          pointHoverBackgroundColor: '#252930',
          pointHoverBorderColor: '#5ba3b7'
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
  const hasPatternData = Boolean(
    getTimeRadarConfig()
    || Object.keys(insights?.day_patterns?.daily_patterns || {}).length > 0
    || Object.keys(insights?.category_balance?.categories || {}).length > 0
    || insights?.meeting_patterns?.meeting_count > 0,
  );
  const recommendations = Array.isArray(insights?.recommendations)
    ? insights.recommendations
    : [];

  return (
    <div className="analytics-overlay" onClick={handleOverlayClick}>
      <section className="analytics-modal" role="dialog" aria-modal="true" aria-labelledby="analytics-title">
        <div className="analytics-header">
          <h3 id="analytics-title">Analytics &amp; insights</h3>
          <button type="button" className="close-button" onClick={onClose} aria-label="Close analytics">×</button>
        </div>

        <div className="analytics-tabs" role="tablist" aria-label="Analytics sections">
          <button 
            type="button"
            role="tab"
            aria-selected={activeTab === 'weekly'}
            className={`analytics-tab ${activeTab === 'weekly' ? 'active' : ''}`}
            onClick={() => setActiveTab('weekly')}
          >
            Week
          </button>
          <button 
            type="button"
            role="tab"
            aria-selected={activeTab === 'trends'}
            className={`analytics-tab ${activeTab === 'trends' ? 'active' : ''}`}
            onClick={() => setActiveTab('trends')}
          >
            Trends &amp; goals
          </button>
          <button 
            type="button"
            role="tab"
            aria-selected={activeTab === 'insights'}
            className={`analytics-tab ${activeTab === 'insights' ? 'active' : ''}`}
            onClick={() => setActiveTab('insights')}
          >
            Patterns
          </button>
          <button 
            type="button"
            role="tab"
            aria-selected={activeTab === 'recommendations'}
            className={`analytics-tab ${activeTab === 'recommendations' ? 'active' : ''}`}
            onClick={() => setActiveTab('recommendations')}
          >
            Recommendations
          </button>
        </div>

        <div className="analytics-content">
        {/* Weekly Stats Tab */}
        {activeTab === 'weekly' && (
          <>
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
                {new Date(statistics.week_start).toLocaleDateString()} - {new Date(statistics.week_end).toLocaleDateString()}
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
                    <div className="card-label">Total Hours</div>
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
                    <div className="card-value">{statistics.summary.productive_hours}h</div>
                    <div className="card-label">Work and meeting time</div>
                  </div>
                </div>
                
                <div className="summary-card">
                  <div className="card-icon">☕</div>
                  <div className="card-content">
                    <div className="card-value">{statistics.summary.rest_hours}h</div>
                    <div className="card-label">Break and meal time</div>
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
                <p>Weekly totals and patterns appear when your calendar has activity.</p>
              </div>
            )}
          </>
        )}

        {/* Trends & Goals Tab */}
        {activeTab === 'trends' && (
          <div className="trends-content">
            <div className="trends-header">
              <h3>Score history · 30 days</h3>
              <button type="button" className="refresh-button" onClick={fetchScoreHistory}>
                Refresh
              </button>
            </div>

            {loadingHistory ? (
              <div className="loading-state" role="status">Loading trends…</div>
            ) : historyError ? (
              <div className="analytics-error" role="alert">
                <p>Score history could not be loaded.</p>
                <button type="button" className="refresh-button" onClick={fetchScoreHistory}>Try again</button>
              </div>
            ) : scoreHistory.length > 0 ? (
                <div className="line-chart-container">
                  <Line
                    data={getLineChartConfig(scoreHistory, 'both')}
                    options={{
                      responsive: true,
                      maintainAspectRatio: false,
                      plugins: {
                        legend: { position: 'top' },
                        tooltip: { mode: 'index', intersect: false }
                      },
                      scales: {
                        y: { beginAtZero: true, max: 100 }
                      }
                    }}
                  />
                </div>
            ) : (
                <div className="analytics-empty" role="status">
                  <h4>No score history available</h4>
                  <p>There are no recorded scores for this period.</p>
                </div>
              )}

            <div className="goals-section">
              <div className="goals-header">
                <h3>Active goals</h3>
                <button type="button" className="add-goal-button" onClick={() => setShowGoalForm(!showGoalForm)}>
                  {showGoalForm ? '✕ Cancel' : '+ New Goal'}
                </button>
              </div>

              {showGoalForm && (
                <form className="goal-form" onSubmit={handleCreateGoal}>
                  <label htmlFor="goal-title">Goal title</label>
                  <input
                    id="goal-title"
                    type="text"
                    value={newGoal.title}
                    onChange={(e) => setNewGoal({...newGoal, title: e.target.value})}
                    required
                  />
                  <label htmlFor="goal-type">Measure</label>
                  <select
                    id="goal-type"
                    value={newGoal.type}
                    onChange={(e) => setNewGoal({...newGoal, type: e.target.value})}
                  >
                    <option value="health">Health Score</option>
                    <option value="productivity">Productivity Score</option>
                  </select>
                  <label htmlFor="goal-target">Target value</label>
                  <input
                    id="goal-target"
                    type="number"
                    min="0"
                    max="100"
                    value={newGoal.target_value}
                    onChange={(e) => setNewGoal({
                      ...newGoal,
                      target_value: e.target.value === '' ? '' : Number(e.target.value),
                    })}
                    required
                  />
                  <label htmlFor="goal-date">Target date</label>
                  <input
                    id="goal-date"
                    type="date"
                    value={newGoal.target_date}
                    onChange={(e) => setNewGoal({...newGoal, target_date: e.target.value})}
                    required
                  />
                  <label htmlFor="goal-description">Description <span>(optional)</span></label>
                  <textarea
                    id="goal-description"
                    value={newGoal.description}
                    onChange={(e) => setNewGoal({...newGoal, description: e.target.value})}
                  />
                  <button type="submit" className="create-goal-button">
                    Create Goal
                  </button>
                </form>
              )}

              <div className="goals-list">
                {loadingGoals ? (
                  <p className="no-goals" role="status">Loading goals…</p>
                ) : goalsError ? (
                  <div className="analytics-error" role="alert">
                    <p>Goals could not be loaded.</p>
                    <button type="button" className="refresh-button" onClick={fetchGoals}>Try again</button>
                  </div>
                ) : goals.length === 0 ? (
                  <p className="no-goals">No active goals.</p>
                ) : (
                  goals.map(goal => (
                    <div key={goal.id} className="goal-card">
                      <div className="goal-info">
                        <h4>{goal.title}</h4>
                        <p className="goal-type">{goal.type === 'health' ? '❤️ Health' : '⚡ Productivity'} • Target: {goal.target_value}</p>
                        <p className="goal-date">Due: {new Date(goal.target_date).toLocaleDateString()}</p>
                        {goal.description && <p className="goal-description">{goal.description}</p>}
                      </div>
                      <button
                        type="button"
                        className="delete-goal-button"
                        onClick={() => setGoalToDelete(goal)}
                        aria-label={`Delete ${goal.title}`}
                      >
                        Delete
                      </button>
                    </div>
                  ))
                )}
              </div>
            </div>
          </div>
        )}

        {/* Insights Tab */}
        {activeTab === 'insights' && (
          <div className="insights-content">
            {loadingInsights ? (
              <div className="loading-state" role="status">Loading patterns…</div>
            ) : insightsError ? (
              <div className="analytics-error" role="alert">
                <p>Patterns could not be loaded.</p>
                <button type="button" className="refresh-button" onClick={fetchInsights}>Try again</button>
              </div>
            ) : hasPatternData ? (
              <>
                {/* Time Patterns */}
                {insights.time_patterns && (insights.time_patterns.best_time || getTimeRadarConfig()) && (
                  <div className="insight-section">
                    <h3>Priority by time of day</h3>
                    {insights.time_patterns.best_time?.score != null && (
                      <div className="insight-card highlight">
                        <div className="insight-content">
                          <h4>Highest average priority</h4>
                          <p className="insight-value">{insights.time_patterns.best_time.slot}</p>
                          <p className="insight-detail">
                            Average priority {insights.time_patterns.best_time.score.toFixed(2)}
                            {insights.time_patterns.time_slots?.[insights.time_patterns.best_time.slot]?.event_count != null
                              && ` across ${insights.time_patterns.time_slots[insights.time_patterns.best_time.slot].event_count} events`}
                          </p>
                        </div>
                      </div>
                    )}
                    {getTimeRadarConfig() && (
                      <div className="radar-chart-container">
                        <h4>Average priority by time window</h4>
                        <Radar
                          data={getTimeRadarConfig()}
                          options={{
                            responsive: true,
                            maintainAspectRatio: false,
                            scales: {
                              r: {
                                beginAtZero: true,
                                ticks: { backdropColor: 'transparent' }
                              }
                            }
                          }}
                        />
                      </div>
                    )}
                  </div>
                )}

                {/* Day Patterns */}
                {insights.day_patterns?.best_days?.length > 0 && (
                  <div className="insight-section">
                    <h3>Highest average priority by day</h3>
                    <div className="day-pattern-list">
                      {insights.day_patterns.best_days.map(day => (
                        <div key={day.day} className="insight-card">
                          <div className="insight-content">
                            <h4>{day.day}</h4>
                            <p className="insight-detail">
                              Average priority {day.avg_productivity.toFixed(2)}
                              {day.event_count != null && ` across ${day.event_count} events`}
                            </p>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {/* Category Balance */}
                {insights.category_balance && Object.keys(insights.category_balance.categories || {}).length > 0 && (
                  <div className="insight-section">
                    <h3>Scheduled time by category</h3>
                    {insights.category_balance.total_hours != null && (
                      <p className="category-total">{insights.category_balance.total_hours.toFixed(1)} hours analyzed</p>
                    )}
                    <div className="balance-grid">
                      {Object.entries(insights.category_balance.categories).map(([category, data]) => (
                        <div key={category} className="balance-card">
                          <h4>{category}</h4>
                          {data.hours != null && <p className="balance-hours">{data.hours.toFixed(1)}h</p>}
                          {data.hours_percentage != null && (
                            <>
                              <p className="balance-percentage">{data.hours_percentage.toFixed(1)}% of scheduled time</p>
                              <div
                                className="balance-bar"
                                role="progressbar"
                                aria-label={`${category} share of scheduled time`}
                                aria-valuemin={0}
                                aria-valuemax={100}
                                aria-valuenow={Math.min(100, Math.max(0, data.hours_percentage))}
                              >
                                <div
                                  className="balance-fill"
                                  style={{
                                    width: `${Math.min(100, Math.max(0, data.hours_percentage))}%`,
                                    backgroundColor: `var(${CATEGORY_COLOR_TOKENS[category] || '--muted'})`,
                                  }}
                                />
                              </div>
                            </>
                          )}
                          {data.count != null && <p className="balance-percentage">{data.count} events</p>}
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {/* Meeting Patterns */}
                {insights.meeting_patterns?.meeting_count > 0 && (
                  <div className="insight-section">
                    <h3>Meeting activity</h3>
                    <div className="meeting-stats">
                      <div className="meeting-stat">
                        <span className="stat-label">Total Meetings</span>
                        <span className="stat-value">{insights.meeting_patterns.meeting_count}</span>
                      </div>
                      {insights.meeting_patterns.avg_duration_hours != null && <div className="meeting-stat">
                        <span className="stat-label">Avg Duration</span>
                        <span className="stat-value">{insights.meeting_patterns.avg_duration_hours.toFixed(1)}h</span>
                      </div>}
                      {insights.meeting_patterns.avg_per_day != null && <div className="meeting-stat">
                        <span className="stat-label">Average per day</span>
                        <span className="stat-value">{insights.meeting_patterns.avg_per_day.toFixed(1)}</span>
                      </div>}
                    </div>
                  </div>
                )}
              </>
            ) : (
              <div className="analytics-empty" role="status">
                <h4>No patterns available</h4>
                <p>There is not enough recorded activity to show patterns yet.</p>
              </div>
            )}
          </div>
        )}

        {/* Recommendations Tab */}
        {activeTab === 'recommendations' && (
          <div className="recommendations-content">
            {loadingInsights ? (
              <div className="loading-state" role="status">Loading recommendations…</div>
            ) : insightsError ? (
              <div className="analytics-error" role="alert">
                <p>Recommendations could not be loaded.</p>
                <button type="button" className="refresh-button" onClick={fetchInsights}>Try again</button>
              </div>
            ) : recommendations.length > 0 ? (
              <div className="recommendations-list">
                {recommendations.map((rec, index) => (
                  <div key={index} className={`recommendation-card ${rec.priority}`}>
                    <div className="rec-content">
                      <h4>{rec.title}</h4>
                      {rec.reason && <p>{rec.reason}</p>}
                      {rec.action && <span className="recommendation-action">Suggested area: {rec.action.replace(/_/g, ' ')}</span>}
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <div className="analytics-empty" role="status">
                <h4>No recommendations available</h4>
                <p>No recommendations were returned for the recorded activity.</p>
                <button type="button" className="refresh-button" onClick={() => setActiveTab('insights')}>
                  View patterns
                </button>
              </div>
            )}
          </div>
        )}
        </div>
      </section>
      {goalToDelete && (
        <ConfirmDialog
          title="Delete goal?"
          message={`Delete "${goalToDelete.title}"? This cannot be undone.`}
          onConfirm={handleDeleteGoal}
          onCancel={() => {
            if (!deletingGoal) setGoalToDelete(null);
          }}
          busy={deletingGoal}
        />
      )}
    </div>
  );
};

export default Analytics;
