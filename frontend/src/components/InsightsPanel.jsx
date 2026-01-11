import React, { useState, useEffect } from 'react';
import axios from 'axios';
import toast from 'react-hot-toast';
import { API_BASE_URL } from '../utils/constants';
import './InsightsPanel.css';

const InsightsPanel = ({ onClose }) => {
  const [insights, setInsights] = useState(null);
  const [loading, setLoading] = useState(true);
  const [daysBack, setDaysBack] = useState(30);
  const [activeTab, setActiveTab] = useState('recommendations');

  useEffect(() => {
    fetchInsights();
  }, [daysBack]);

  const fetchInsights = async () => {
    setLoading(true);
    try {
      const response = await axios.get(`${API_BASE_URL}/insights?days_back=${daysBack}`);
      setInsights(response.data);
    } catch (error) {
      console.error('Error fetching insights:', error);
      toast.error('Failed to load insights');
    } finally {
      setLoading(false);
    }
  };

  const refreshInsights = async () => {
    setLoading(true);
    try {
      const response = await axios.post(`${API_BASE_URL}/insights/refresh`, { days_back: daysBack });
      setInsights(response.data.insights);
      toast.success('Insights refreshed');
    } catch (error) {
      console.error('Error refreshing insights:', error);
      toast.error('Failed to refresh insights');
    } finally {
      setLoading(false);
    }
  };

  const getPriorityIcon = (priority) => {
    switch (priority) {
      case 'high': return '🔴';
      case 'medium': return '🟡';
      case 'low': return '🟢';
      default: return '⚪';
    }
  };

  const getConfidenceColor = (confidence) => {
    if (confidence >= 70) return 'high';
    if (confidence >= 40) return 'medium';
    return 'low';
  };

  if (loading) {
    return (
      <div className="insights-overlay">
        <div className="insights-panel">
          <div className="insights-loading">
            <div className="spinner"></div>
            <p>Analyzing your schedule...</p>
          </div>
        </div>
      </div>
    );
  }

  if (!insights) {
    return null;
  }

  return (
    <div className="insights-overlay" onClick={onClose}>
      <div className="insights-panel" onClick={(e) => e.stopPropagation()}>
        <div className="insights-header">
          <div className="insights-title">
            <h2>📊 Personalized Insights</h2>
            <p className="insights-subtitle">
              Based on {daysBack} days of data
            </p>
          </div>
          <div className="insights-controls">
            <select 
              value={daysBack} 
              onChange={(e) => setDaysBack(Number(e.target.value))}
              className="days-selector"
            >
              <option value={7}>Last 7 days</option>
              <option value={14}>Last 2 weeks</option>
              <option value={30}>Last month</option>
              <option value={60}>Last 2 months</option>
              <option value={90}>Last 3 months</option>
            </select>
            <button onClick={refreshInsights} className="refresh-button" title="Refresh insights">
              🔄
            </button>
            <button onClick={onClose} className="close-button">✕</button>
          </div>
        </div>

        <div className="insights-tabs">
          <button 
            className={`tab-button ${activeTab === 'recommendations' ? 'active' : ''}`}
            onClick={() => setActiveTab('recommendations')}
          >
            💡 Recommendations
          </button>
          <button 
            className={`tab-button ${activeTab === 'time' ? 'active' : ''}`}
            onClick={() => setActiveTab('time')}
          >
            ⏰ Time Patterns
          </button>
          <button 
            className={`tab-button ${activeTab === 'balance' ? 'active' : ''}`}
            onClick={() => setActiveTab('balance')}
          >
            ⚖️ Balance
          </button>
          <button 
            className={`tab-button ${activeTab === 'meetings' ? 'active' : ''}`}
            onClick={() => setActiveTab('meetings')}
          >
            💼 Meetings
          </button>
        </div>

        <div className="insights-content">
          {activeTab === 'recommendations' && (
            <div className="tab-content">
              <h3>Recommendations</h3>
              {insights.recommendations && insights.recommendations.length > 0 ? (
                <div className="recommendations-list">
                  {insights.recommendations.map((rec, index) => (
                    <div key={index} className={`recommendation-card priority-${rec.priority}`}>
                      <div className="recommendation-header">
                        <span className="priority-icon">{getPriorityIcon(rec.priority)}</span>
                        <h4>{rec.title}</h4>
                      </div>
                      <p className="recommendation-reason">{rec.reason}</p>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="no-data">Not enough data to generate recommendations. Keep using TEMPORA!</p>
              )}
            </div>
          )}

          {activeTab === 'time' && (
            <div className="tab-content">
              <h3>Time Patterns</h3>
              
              {insights.time_patterns.best_time && (
                <div className="insight-card highlight">
                  <h4>🌟 Your Peak Time</h4>
                  <p className="peak-time">{insights.time_patterns.best_time.slot}</p>
                  <p className="confidence">
                    Confidence: 
                    <span className={`confidence-badge ${getConfidenceColor(insights.time_patterns.best_time.confidence)}`}>
                      {insights.time_patterns.best_time.confidence}%
                    </span>
                  </p>
                  <p className="insight-tip">
                    Schedule your most important tasks during this time for optimal productivity.
                  </p>
                </div>
              )}

              {insights.time_patterns.time_slots && Object.keys(insights.time_patterns.time_slots).length > 0 && (
                <div className="time-slots-grid">
                  {Object.entries(insights.time_patterns.time_slots)
                    .sort((a, b) => b[1].avg_productivity - a[1].avg_productivity)
                    .map(([slot, data]) => (
                      <div key={slot} className="time-slot-card">
                        <div className="slot-header">
                          <span className="slot-name">{slot}</span>
                          <span className="slot-score">{data.avg_productivity.toFixed(1)}</span>
                        </div>
                        <div className="slot-details">
                          <span className="event-count">{data.event_count} events</span>
                          <span className={`confidence-badge ${getConfidenceColor(data.confidence)}`}>
                            {data.confidence}%
                          </span>
                        </div>
                      </div>
                    ))}
                </div>
              )}

              {insights.day_patterns.best_days && insights.day_patterns.best_days.length > 0 && (
                <div className="insight-card">
                  <h4>📅 Most Productive Days</h4>
                  <div className="best-days-list">
                    {insights.day_patterns.best_days.map((day, index) => (
                      <div key={index} className="day-item">
                        <span className="day-name">{day.day}</span>
                        <span className="day-score">{day.avg_productivity.toFixed(1)}</span>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}

          {activeTab === 'balance' && (
            <div className="tab-content">
              <h3>Category Balance</h3>
              
              {insights.category_balance.categories && (
                <div className="category-grid">
                  {Object.entries(insights.category_balance.categories).map(([category, data]) => (
                    <div key={category} className="category-card">
                      <h4>{category}</h4>
                      <div className="category-stats">
                        <div className="stat">
                          <span className="stat-label">Events</span>
                          <span className="stat-value">{data.count}</span>
                        </div>
                        <div className="stat">
                          <span className="stat-label">Hours</span>
                          <span className="stat-value">{data.hours}h</span>
                        </div>
                        <div className="stat">
                          <span className="stat-label">% of Time</span>
                          <span className="stat-value">{data.hours_percentage}%</span>
                        </div>
                      </div>
                      <div className="category-bar">
                        <div 
                          className="category-bar-fill"
                          style={{ width: `${data.hours_percentage}%` }}
                        ></div>
                      </div>
                    </div>
                  ))}
                </div>
              )}

              {insights.category_balance.balance_insights && insights.category_balance.balance_insights.length > 0 && (
                <div className="balance-insights">
                  <h4>Balance Suggestions</h4>
                  {insights.category_balance.balance_insights.map((insight, index) => (
                    <div key={index} className={`balance-insight ${insight.type}`}>
                      <span className="insight-icon">
                        {insight.type === 'warning' ? '⚠️' : '💡'}
                      </span>
                      <p>{insight.message}</p>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {activeTab === 'meetings' && (
            <div className="tab-content">
              <h3>Meeting Patterns</h3>
              
              {insights.meeting_patterns.meeting_count > 0 ? (
                <>
                  <div className="meeting-stats-grid">
                    <div className="stat-card">
                      <span className="stat-icon">📊</span>
                      <div className="stat-info">
                        <span className="stat-label">Total Meetings</span>
                        <span className="stat-value">{insights.meeting_patterns.meeting_count}</span>
                      </div>
                    </div>
                    <div className="stat-card">
                      <span className="stat-icon">⏱️</span>
                      <div className="stat-info">
                        <span className="stat-label">Avg Duration</span>
                        <span className="stat-value">{insights.meeting_patterns.avg_duration_hours.toFixed(1)}h</span>
                      </div>
                    </div>
                    <div className="stat-card">
                      <span className="stat-icon">📅</span>
                      <div className="stat-info">
                        <span className="stat-label">Per Day</span>
                        <span className="stat-value">{insights.meeting_patterns.avg_per_day.toFixed(1)}</span>
                      </div>
                    </div>
                  </div>

                  {insights.meeting_patterns.insights && insights.meeting_patterns.insights.length > 0 && (
                    <div className="meeting-insights">
                      <h4>Meeting Efficiency</h4>
                      {insights.meeting_patterns.insights.map((insight, index) => (
                        <div key={index} className={`meeting-insight ${insight.type}`}>
                          <span className="insight-icon">
                            {insight.type === 'warning' ? '⚠️' : '💡'}
                          </span>
                          <p>{insight.message}</p>
                        </div>
                      ))}
                    </div>
                  )}
                </>
              ) : (
                <p className="no-data">No meeting data available for this period.</p>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};

export default InsightsPanel;
