import React, { useState, useEffect } from 'react';
import { Pie, Bar, Doughnut, Line } from 'react-chartjs-2';
import { Chart as ChartJS, ArcElement, BarElement, CategoryScale, LinearScale, LineElement, PointElement, Tooltip, Legend } from 'chart.js';
import axios from 'axios';
import toast from 'react-hot-toast';
import './Statistics.css';

// Register Chart.js components
ChartJS.register(ArcElement, BarElement, CategoryScale, LinearScale, LineElement, PointElement, Tooltip, Legend);

const API_BASE_URL = import.meta.env.VITE_API_URL || "http://localhost:5000";

// Chart color palette for statistics
const CHART_COLORS = [
  '#8e44ad', // purple
  '#3498db', // blue
  '#f1c40f', // yellow
  '#1abc9c', // turquoise
  '#34495e', // dark grey
  '#95a5a6'  // light grey
];

const Statistics = ({ statistics, onClose, onWeekChange, weekOffset }) => {
  const [activeTab, setActiveTab] = useState('weekly');
  const [scoreHistory, setScoreHistory] = useState([]);
  const [goals, setGoals] = useState([]);
  const [loadingHistory, setLoadingHistory] = useState(false);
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

  // Category-specific colors matching our design system (muted palette)
  const CATEGORY_COLORS = {
    'Work': '#5d7a8c',        // Muted blue-grey
    'Meeting': '#8e7a9a',     // Muted purple
    'Personal': '#7ba372',    // Muted green
    'Recreational': '#d4a574', // Muted orange
    'Meal': '#c77c7c'         // Muted red
  };

  // Helper function to generate pie chart configuration for categories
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
          data: Object.values(categoryDurations).map(duration => Math.round(duration * 10) / 10), // Round to 1 decimal
          backgroundColor: colors,
          hoverBackgroundColor: colors
        }
      ]
    };
  };

  // Helper function to generate bar chart config for daily event trends
  const getBarChartConfig = (dailyBreakdown) => {
    const days = [
      'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'
    ];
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

  // Line chart configuration for score history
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

  // STEP 4.2: Helper function to generate donut chart config for priority breakdown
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

    // Priority colors matching event colors
    const priorityColors = {
      'high': '#c77c7c',     // Muted red
      'medium': '#d4a574',   // Muted orange
      'low': '#7ba372'       // Muted green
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
          borderColor: '#ffffff'
        }
      ]
    };
  };

  if (!statistics) return null;

  const handleOverlayClick = (e) => {
    // Close if clicking the overlay background (not the modal content)
    if (e.target.className === 'statistics-overlay') {
      onClose();
    }
  };

  return (
    <div className="statistics-overlay" onClick={handleOverlayClick}>
      <div className="statistics-modal">
        <div className="stats-header">
          <h3>📊 Statistics & Trends</h3>
          <button className="close-button" onClick={onClose}>✕</button>
        </div>

        {/* Tabs */}
        <div className="stats-tabs">
          <button 
            className={`stats-tab ${activeTab === 'weekly' ? 'active' : ''}`}
            onClick={() => setActiveTab('weekly')}
          >
            📅 Weekly Stats
          </button>
          <button 
            className={`stats-tab ${activeTab === 'trends' ? 'active' : ''}`}
            onClick={() => setActiveTab('trends')}
          >
            📈 Trends & Goals
          </button>
        </div>

        {activeTab === 'weekly' && (
          <>
            {/* Week Navigation */}
            <div className="week-navigation">
              <button 
                className="week-nav-button" 
                onClick={() => onWeekChange(-1)}
                title="Previous Week"
              >
                ← Previous Week
              </button>
              <p className="stats-date-range">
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
      
      {/* Summary Cards */}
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
      
      {/* Charts Section with Header */}
      <div className="charts-section">
        <div className="charts-section-header">
          <span className="icon">📈</span>
          <h3>Visual Analytics</h3>
        </div>
        
        <div className="charts-container">
          {/* Bar Chart for Daily Event Trends */}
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
                      tooltip: { 
                        enabled: true,
                        callbacks: {
                          title: function(context) {
                            return context[0].label;
                          },
                          label: function(context) {
                            const value = context.parsed.y;
                            return `Events: ${value}`;
                          }
                        }
                      }
                  },
                  scales: {
                    x: {
                      grid: { display: false },
                      ticks: { 
                        font: { family: 'Inter', size: 10 },
                        maxRotation: 0,
                        minRotation: 0
                      }
                    },
                    y: {
                      beginAtZero: true,
                      ticks: { 
                        stepSize: 1,
                        font: { family: 'Inter', size: 10 }
                      },
                      grid: { color: '#e8ecf1' }
                    }
                  }
                }}
              />
            </div>
          </div>
        
        {/* Pie Chart for Category Distribution */}
        <div className="pie-chart-container">
          <h4>📊 Category Distribution</h4>
          <div className="chart-wrapper">
            <Pie
              data={getPieChartConfig(statistics.category_durations)}
              options={{
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                  legend: { 
                    position: 'right',
                    labels: { 
                      font: { family: 'Inter', size: 10 },
                      boxWidth: 12,
                      padding: 8
                    }
                  },
                  tooltip: {
                    callbacks: {
                      label: function(context) {
                        const label = context.label || '';
                        const value = context.parsed || 0;
                        const hours = Math.floor(value / 60);
                        const minutes = Math.round(value % 60);
                        return `${label}: ${hours}h ${minutes}m`;
                      }
                    }
                  }
                }
              }}
            />
          </div>
        </div>

        {/* STEP 4.2: Donut Chart for Priority Breakdown */}
        <div className="donut-chart-container">
          <h4>🎯 Priority Distribution</h4>
          <div className="chart-wrapper">
              <Doughnut
                data={getDonutChartConfig(statistics.priority_durations)}
                options={{
                  responsive: true,
                  maintainAspectRatio: false,
                  plugins: {
                    legend: { 
                      position: 'bottom',
                      labels: { 
                        font: { family: 'Inter', size: 10 },
                        boxWidth: 12,
                        padding: 8
                      }
                    },
                    tooltip: {
                      callbacks: {
                        label: function(context) {
                          const label = context.label || '';
                          const value = context.parsed || 0;
                          const hours = Math.floor(value / 60);
                          const minutes = Math.round(value % 60);
                          return `${label}: ${hours}h ${minutes}m`;
                        }
                      }
                    }
                  },
                  cutout: '60%'
                }}
              />
            </div>
          </div>
        </div>
      </div>
          </>
        )}

        {activeTab === 'trends' && (
          <div className="trends-content">
            {/* Score History Chart */}
            <div className="trends-section">
              <h4>📈 Score Trends (Last 30 Days)</h4>
              {loadingHistory ? (
                <div className="loading-trends">Loading history...</div>
              ) : scoreHistory.length > 0 ? (
                <div className="chart-wrapper-line">
                  <Line
                    data={getLineChartConfig(scoreHistory, 'both')}
                    options={{
                      responsive: true,
                      maintainAspectRatio: false,
                      plugins: {
                        legend: { 
                          position: 'top',
                          labels: { 
                            font: { family: 'Inter', size: 12 },
                            color: '#e8ecf1'
                          }
                        },
                        tooltip: {
                          callbacks: {
                            label: function(context) {
                              return `${context.dataset.label}: ${context.parsed.y}/100`;
                            }
                          }
                        }
                      },
                      scales: {
                        y: {
                          beginAtZero: true,
                          max: 100,
                          ticks: { color: '#a8b2c1' },
                          grid: { color: 'rgba(61, 67, 80, 0.3)' }
                        },
                        x: {
                          ticks: { color: '#a8b2c1' },
                          grid: { color: 'rgba(61, 67, 80, 0.3)' }
                        }
                      }
                    }}
                  />
                </div>
              ) : (
                <div className="no-trends-data">
                  <p>No historical data available yet. Keep using TEMPORA to build your trends!</p>
                  <button 
                    onClick={async () => {
                      try {
                        await axios.post(`${API_BASE_URL}/scores/backfill`, { days_back: 30 });
                        toast.success('Historical data backfilled');
                        fetchScoreHistory();
                      } catch (error) {
                        toast.error('Failed to backfill data');
                      }
                    }}
                    className="backfill-button"
                  >
                    📊 Backfill Last 30 Days
                  </button>
                </div>
              )}
            </div>

            {/* Goals Section */}
            <div className="goals-section">
              <div className="goals-header">
                <h4>🎯 Your Goals</h4>
                <button 
                  className="add-goal-button"
                  onClick={() => setShowGoalForm(!showGoalForm)}
                >
                  {showGoalForm ? '✕ Cancel' : '+ New Goal'}
                </button>
              </div>

              {showGoalForm && (
                <div className="goal-form">
                  <div className="form-row">
                    <select
                      value={newGoal.type}
                      onChange={(e) => setNewGoal({...newGoal, type: e.target.value})}
                      className="goal-input"
                    >
                      <option value="health">Health Score</option>
                      <option value="productivity">Productivity Score</option>
                    </select>
                    <input
                      type="number"
                      placeholder="Target (0-100)"
                      value={newGoal.target_value}
                      onChange={(e) => setNewGoal({...newGoal, target_value: parseInt(e.target.value)})}
                      className="goal-input"
                      min="0"
                      max="100"
                    />
                  </div>
                  <input
                    type="text"
                    placeholder="Goal title"
                    value={newGoal.title}
                    onChange={(e) => setNewGoal({...newGoal, title: e.target.value})}
                    className="goal-input"
                  />
                  <input
                    type="date"
                    value={newGoal.target_date}
                    onChange={(e) => setNewGoal({...newGoal, target_date: e.target.value})}
                    className="goal-input"
                  />
                  <textarea
                    placeholder="Description (optional)"
                    value={newGoal.description}
                    onChange={(e) => setNewGoal({...newGoal, description: e.target.value})}
                    className="goal-input"
                    rows="2"
                  />
                  <button onClick={handleCreateGoal} className="create-goal-button">
                    Create Goal
                  </button>
                </div>
              )}

              <div className="goals-list">
                {goals.length > 0 ? (
                  goals.map(goal => (
                    <div key={goal.id} className="goal-card">
                      <div className="goal-header-row">
                        <span className="goal-type-badge">{goal.type}</span>
                        <button 
                          onClick={() => handleDeleteGoal(goal.id)}
                          className="delete-goal-button"
                        >
                          🗑️
                        </button>
                      </div>
                      <h5>{goal.title}</h5>
                      {goal.description && <p className="goal-description">{goal.description}</p>}
                      <div className="goal-progress">
                        <div className="progress-bar">
                          <div 
                            className="progress-fill"
                            style={{ width: `${goal.progress_percent}%` }}
                          />
                        </div>
                        <span className="progress-text">
                          {goal.current_value}/{goal.target_value} ({goal.progress_percent}%)
                        </span>
                      </div>
                      <div className="goal-footer">
                        <span className={`days-remaining ${goal.is_overdue ? 'overdue' : ''}`}>
                          {goal.is_overdue 
                            ? `${Math.abs(goal.days_remaining)} days overdue`
                            : `${goal.days_remaining} days remaining`
                          }
                        </span>
                        <span className="target-date">
                          Target: {new Date(goal.target_date).toLocaleDateString()}
                        </span>
                      </div>
                    </div>
                  ))
                ) : (
                  <div className="no-goals">
                    <p>No active goals. Create one to track your progress!</p>
                  </div>
                )}
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};

export default Statistics;
