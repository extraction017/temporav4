import React, { useState, useEffect } from 'react';
import { Pie, Bar, Doughnut, Line, Radar } from 'react-chartjs-2';
import { Chart as ChartJS, ArcElement, BarElement, CategoryScale, LinearScale, LineElement, PointElement, RadialLinearScale, Tooltip, Legend, Filler } from 'chart.js';
import axios from 'axios';
import toast from 'react-hot-toast';
import './Analytics.css';

// Register Chart.js components
ChartJS.register(ArcElement, BarElement, CategoryScale, LinearScale, LineElement, PointElement, RadialLinearScale, Tooltip, Legend, Filler);

// Configure Chart.js defaults for dark theme
ChartJS.defaults.color = '#999';
ChartJS.defaults.borderColor = 'rgba(91, 163, 183, 0.2)';
ChartJS.defaults.backgroundColor = 'rgba(91, 163, 183, 0.2)';
ChartJS.defaults.font.family = 'system-ui, -apple-system, sans-serif';

const API_BASE_URL = import.meta.env.VITE_API_URL || "http://localhost:5000";

// Chart color palette
const CHART_COLORS = ['#8e44ad', '#3498db', '#f1c40f', '#1abc9c', '#34495e', '#95a5a6'];
const CATEGORY_COLORS = {
  'Work': '#5d7a8c',
  'Meeting': '#8e7a9a',
  'Personal': '#7ba372',
  'Recreational': '#d4a574',
  'Meal': '#c77c7c'
};

const Analytics = ({ statistics, onClose, onWeekChange, weekOffset }) => {
  const [activeTab, setActiveTab] = useState('weekly');
  const [scoreHistory, setScoreHistory] = useState([]);
  const [goals, setGoals] = useState([]);
  const [insights, setInsights] = useState(null);
  const [loadingHistory, setLoadingHistory] = useState(false);
  const [loadingInsights, setLoadingInsights] = useState(false);
  const [showGoalForm, setShowGoalForm] = useState(false);
  const [newGoal, setNewGoal] = useState({
    type: 'health',
    target_value: 80,
    title: '',
    target_date: '',
    description: ''
  });

  useEffect(() => {
    if (activeTab === 'trends') {
      fetchScoreHistory();
      fetchGoals();
    } else if (activeTab === 'insights') {
      fetchInsights();
    }
  }, [activeTab]);

  const fetchScoreHistory = async () => {
    setLoadingHistory(true);
    try {
      const response = await axios.get(`${API_BASE_URL}/scores/history?days_back=30`);
      setScoreHistory(response.data.history || []);
    } catch (error) {
      console.error('Error fetching score history:', error);
      toast.error('Failed to load score history');
    } finally {
      setLoadingHistory(false);
    }
  };

  const fetchGoals = async () => {
    try {
      const response = await axios.get(`${API_BASE_URL}/goals?active_only=true`);
      setGoals(response.data.goals || []);
    } catch (error) {
      console.error('Error fetching goals:', error);
    }
  };

  const fetchInsights = async () => {
    setLoadingInsights(true);
    try {
      const response = await axios.get(`${API_BASE_URL}/insights?days_back=30`);
      setInsights(response.data);
    } catch (error) {
      console.error('Error fetching insights:', error);
      toast.error('Failed to load insights');
    } finally {
      setLoadingInsights(false);
    }
  };

  const handleCreateGoal = async () => {
    if (!newGoal.title || !newGoal.target_date) {
      toast.error('Please fill in title and target date');
      return;
    }

    try {
      await axios.post(`${API_BASE_URL}/goals`, newGoal);
      toast.success('Goal created successfully');
      setShowGoalForm(false);
      setNewGoal({ type: 'health', target_value: 80, title: '', target_date: '', description: '' });
      fetchGoals();
    } catch (error) {
      console.error('Error creating goal:', error);
      toast.error('Failed to create goal');
    }
  };

  const handleDeleteGoal = async (goalId) => {
    try {
      await axios.delete(`${API_BASE_URL}/goals/${goalId}`);
      toast.success('Goal deleted');
      fetchGoals();
    } catch (error) {
      console.error('Error deleting goal:', error);
      toast.error('Failed to delete goal');
    }
  };

  // Chart configuration helpers
  const getPieChartConfig = (categoryDurations) => {
    if (!categoryDurations || Object.keys(categoryDurations).length === 0) {
      return {
        labels: ['No data'],
        datasets: [{
          data: [1],
          backgroundColor: ['#e0e0e0'],
          hoverBackgroundColor: ['#e0e0e0']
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
        labels: ['No data'],
        datasets: [{
          data: [0],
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
        labels: ['No data'],
        datasets: [{
          data: [1],
          backgroundColor: ['#e0e0e0'],
          hoverBackgroundColor: ['#e0e0e0']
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
      "Night (8-11pm)"
    ];

    const labels = [];
    const productivity = [];
    const eventCounts = [];

    slotOrder.forEach(slot => {
      if (slots[slot]) {
        labels.push(slot.split('(')[0].trim());
        productivity.push(slots[slot].avg_productivity);
        eventCounts.push(slots[slot].event_count);
      }
    });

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

  return (
    <div className="analytics-overlay" onClick={handleOverlayClick}>
      <div className="analytics-modal">
        <div className="analytics-header">
          <h3>📊 Analytics Dashboard</h3>
          <button className="close-button" onClick={onClose}>✕</button>
        </div>

        {/* Tabs */}
        <div className="analytics-tabs">
          <button 
            className={`analytics-tab ${activeTab === 'weekly' ? 'active' : ''}`}
            onClick={() => setActiveTab('weekly')}
          >
            📅 Weekly Stats
          </button>
          <button 
            className={`analytics-tab ${activeTab === 'trends' ? 'active' : ''}`}
            onClick={() => setActiveTab('trends')}
          >
            📈 Trends & Goals
          </button>
          <button 
            className={`analytics-tab ${activeTab === 'insights' ? 'active' : ''}`}
            onClick={() => setActiveTab('insights')}
          >
            🔍 Insights
          </button>
          <button 
            className={`analytics-tab ${activeTab === 'recommendations' ? 'active' : ''}`}
            onClick={() => setActiveTab('recommendations')}
          >
            💡 Recommendations
          </button>
        </div>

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
                    <div className="card-label">Avg Events/Day</div>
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
                    <div className="card-value">{statistics.summary.productive_hours || 0}h</div>
                    <div className="card-label">Productive Time</div>
                  </div>
                </div>
                
                <div className="summary-card">
                  <div className="card-icon">☕</div>
                  <div className="card-content">
                    <div className="card-value">{statistics.summary.rest_hours || 0}h</div>
                    <div className="card-label">Rest Time</div>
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
                  <h4>📊 Daily Distribution</h4>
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
                  <h4>🎯 Category Breakdown</h4>
                  <div className="chart-wrapper">
                    <Pie 
                      data={getPieChartConfig(statistics.category_durations)}
                      options={{
                        responsive: true,
                        maintainAspectRatio: false,
                        plugins: {
                          legend: { position: 'bottom' }
                        }
                      }}
                    />
                  </div>
                </div>

                <div className="donut-chart-container">
                  <h4>🎨 Priority Distribution</h4>
                  <div className="chart-wrapper">
                    <Doughnut 
                      data={getDonutChartConfig(statistics.priority_durations)}
                      options={{
                        responsive: true,
                        maintainAspectRatio: false,
                        plugins: {
                          legend: { position: 'bottom' }
                        }
                      }}
                    />
                  </div>
                </div>
              </div>
            </div>
          </>
        )}

        {/* Trends & Goals Tab */}
        {activeTab === 'trends' && (
          <div className="trends-content">
            <div className="trends-header">
              <h3>📈 Score History (30 Days)</h3>
              <button className="refresh-button" onClick={fetchScoreHistory}>
                🔄 Refresh
              </button>
            </div>

            {loadingHistory ? (
              <div className="loading-state">Loading trends...</div>
            ) : (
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
            )}

            <div className="goals-section">
              <div className="goals-header">
                <h3>🎯 Active Goals</h3>
                <button className="add-goal-button" onClick={() => setShowGoalForm(!showGoalForm)}>
                  {showGoalForm ? '✕ Cancel' : '+ New Goal'}
                </button>
              </div>

              {showGoalForm && (
                <div className="goal-form">
                  <input
                    type="text"
                    placeholder="Goal title"
                    value={newGoal.title}
                    onChange={(e) => setNewGoal({...newGoal, title: e.target.value})}
                  />
                  <select
                    value={newGoal.type}
                    onChange={(e) => setNewGoal({...newGoal, type: e.target.value})}
                  >
                    <option value="health">Health Score</option>
                    <option value="productivity">Productivity Score</option>
                  </select>
                  <input
                    type="number"
                    min="0"
                    max="100"
                    placeholder="Target value"
                    value={newGoal.target_value}
                    onChange={(e) => setNewGoal({...newGoal, target_value: parseInt(e.target.value)})}
                  />
                  <input
                    type="date"
                    value={newGoal.target_date}
                    onChange={(e) => setNewGoal({...newGoal, target_date: e.target.value})}
                  />
                  <textarea
                    placeholder="Description (optional)"
                    value={newGoal.description}
                    onChange={(e) => setNewGoal({...newGoal, description: e.target.value})}
                  />
                  <button className="create-goal-button" onClick={handleCreateGoal}>
                    Create Goal
                  </button>
                </div>
              )}

              <div className="goals-list">
                {goals.length === 0 ? (
                  <p className="no-goals">No active goals. Create one to track your progress!</p>
                ) : (
                  goals.map(goal => (
                    <div key={goal.id} className="goal-card">
                      <div className="goal-info">
                        <h4>{goal.title}</h4>
                        <p className="goal-type">{goal.type === 'health' ? '❤️ Health' : '⚡ Productivity'} • Target: {goal.target_value}</p>
                        <p className="goal-date">Due: {new Date(goal.target_date).toLocaleDateString()}</p>
                        {goal.description && <p className="goal-description">{goal.description}</p>}
                      </div>
                      <button className="delete-goal-button" onClick={() => handleDeleteGoal(goal.id)}>
                        🗑️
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
              <div className="loading-state">Analyzing your patterns...</div>
            ) : insights ? (
              <>
                {/* Time Patterns */}
                {insights.time_patterns && (
                  <div className="insight-section">
                    <h3>⏰ Time Patterns</h3>
                    {insights.time_patterns.best_time && insights.time_patterns.best_time.score && (
                      <div className="insight-card highlight">
                        <div className="insight-icon">🌟</div>
                        <div className="insight-content">
                          <h4>Peak Productivity Time</h4>
                          <p className="insight-value">{insights.time_patterns.best_time.slot}</p>
                          <p className="insight-detail">Score: {insights.time_patterns.best_time.score.toFixed(2)} ({insights.time_patterns.best_time.confidence}% confidence)</p>
                        </div>
                      </div>
                    )}
                    {getTimeRadarConfig() && (
                      <div className="radar-chart-container">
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
                {insights.day_patterns && insights.day_patterns.best_day && (
                  <div className="insight-section">
                    <h3>📅 Day Patterns</h3>
                    {insights.day_patterns.best_day && insights.day_patterns.best_day.score && (
                      <div className="insight-card">
                        <div className="insight-icon">✨</div>
                        <div className="insight-content">
                          <h4>Most Productive Day</h4>
                          <p className="insight-value">{insights.day_patterns.best_day.day}</p>
                          <p className="insight-detail">Score: {insights.day_patterns.best_day.score.toFixed(2)}</p>
                        </div>
                      </div>
                    )}
                  </div>
                )}

                {/* Category Balance */}
                {insights.category_balance && insights.category_balance.distribution && (
                  <div className="insight-section">
                    <h3>🎯 Category Balance</h3>
                    <div className="balance-grid">
                      {Object.entries(insights.category_balance.distribution).map(([category, data]) => (
                        <div key={category} className="balance-card">
                          <h4>{category}</h4>
                          <p className="balance-hours">{data?.total_hours?.toFixed(1) || 0}h</p>
                          <p className="balance-percentage">{data?.percentage?.toFixed(1) || 0}% of time</p>
                          <div className="balance-bar">
                            <div 
                              className="balance-fill" 
                              style={{ 
                                width: `${data?.percentage || 0}%`,
                                backgroundColor: CATEGORY_COLORS[category] || '#95a5a6'
                              }}
                            />
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {/* Meeting Patterns */}
                {insights.meeting_patterns && (
                  <div className="insight-section">
                    <h3>👥 Meeting Patterns</h3>
                    <div className="meeting-stats">
                      <div className="meeting-stat">
                        <span className="stat-label">Total Meetings</span>
                        <span className="stat-value">{insights.meeting_patterns.total_meetings || 0}</span>
                      </div>
                      <div className="meeting-stat">
                        <span className="stat-label">Avg Duration</span>
                        <span className="stat-value">{insights.meeting_patterns.avg_duration || 0} min</span>
                      </div>
                      <div className="meeting-stat">
                        <span className="stat-label">Weekly Average</span>
                        <span className="stat-value">{insights.meeting_patterns.meetings_per_week?.toFixed(1) || 0}</span>
                      </div>
                    </div>
                  </div>
                )}
              </>
            ) : (
              <div className="empty-state">
                <p>Click "Analyze" to generate personalized insights</p>
                <button className="refresh-button" onClick={fetchInsights}>
                  🔍 Analyze Patterns
                </button>
              </div>
            )}
          </div>
        )}

        {/* Recommendations Tab */}
        {activeTab === 'recommendations' && (
          <div className="recommendations-content">
            {insights?.recommendations ? (
              <div className="recommendations-list">
                {insights.recommendations.map((rec, index) => (
                  <div key={index} className={`recommendation-card ${rec.priority}`}>
                    <div className="rec-icon">
                      {rec.priority === 'high' ? '🔴' : rec.priority === 'medium' ? '🟡' : '🟢'}
                    </div>
                    <div className="rec-content">
                      <h4>{rec.title}</h4>
                      <p>{rec.message}</p>
                      {rec.action_items && (
                        <ul className="action-items">
                          {rec.action_items.map((item, i) => (
                            <li key={i}>{item}</li>
                          ))}
                        </ul>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <div className="empty-state">
                <p>Generate insights first to see personalized recommendations</p>
                <button className="refresh-button" onClick={() => setActiveTab('insights')}>
                  Go to Insights
                </button>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
};

export default Analytics;
