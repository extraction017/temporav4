import React, { useState, useMemo } from 'react';
import './OptimizationPreview.css';

/**
 * OptimizationPreview Component
 * Modern modal for previewing schedule optimizations with before/after comparison
 * Matches TEMPORA's current design language
 */
export default function OptimizationPreview({ 
  isOpen, 
  data, 
  onApply, 
  onClose,
  applying 
}) {
  const [viewMode, setViewMode] = useState('changes'); // 'changes', 'timeline', 'impact'
  
  if (!isOpen || !data) return null;

  const { 
    action, 
    modifications = [], 
    score_improvement = {}, 
    recommendations = [],
    message 
  } = data;

  // Extract score data
  const healthBefore = score_improvement?.health?.before || 0;
  const healthAfter = score_improvement?.health?.after || 0;
  const healthDelta = score_improvement?.health?.delta || 0;
  
  const prodBefore = score_improvement?.productivity?.before || 0;
  const prodAfter = score_improvement?.productivity?.after || 0;
  const prodDelta = score_improvement?.productivity?.delta || 0;

  // Get optimization metadata
  const optimizationInfo = useMemo(() => {
    const info = {
      'smart_optimize_week': {
        title: 'Smart Weekly Balance',
        icon: '⚡',
        description: 'Distribute workload evenly across the week',
        color: '#5ba3b7'
      },
      'consolidate_schedule': {
        title: 'Consolidate Tasks',
        icon: '📦',
        description: 'Group similar tasks together to reduce context switching',
        color: '#8e7a9a'
      },
      'group_deep_work': {
        title: 'Deep Work Blocks',
        icon: '🎯',
        description: 'Create uninterrupted focus blocks for complex work',
        color: '#7ba372'
      },
      'add_planning_buffer': {
        title: 'Add Buffers',
        icon: '🔄',
        description: 'Add breathing room between meetings and tasks',
        color: '#d4a574'
      },
      'reduce_meeting_load': {
        title: 'Reduce Meetings',
        icon: '📉',
        description: 'Optimize meeting distribution to prevent overload',
        color: '#c77c7c'
      },
      'add_recovery_time': {
        title: 'Add Recovery',
        icon: '🧘',
        description: 'Schedule breaks and recovery periods',
        color: '#7ba372'
      },
      'fix_sleep_schedule': {
        title: 'Protect Sleep',
        icon: '😴',
        description: 'Move conflicting events out of sleep hours',
        color: '#8e7a9a'
      }
    };
    return info[action] || {
      title: action,
      icon: '✨',
      description: 'Schedule optimization',
      color: '#5ba3b7'
    };
  }, [action]);

  // Format datetime for display
  const formatDateTime = (isoString) => {
    if (!isoString) return '';
    const date = new Date(isoString);
    const dayNames = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
    const day = dayNames[date.getDay()];
    const month = date.getMonth() + 1;
    const dayNum = date.getDate();
    const hours = date.getHours();
    const minutes = date.getMinutes();
    const ampm = hours >= 12 ? 'PM' : 'AM';
    const displayHours = hours % 12 || 12;
    const displayMinutes = minutes.toString().padStart(2, '0');
    
    return {
      date: `${day} ${month}/${dayNum}`,
      time: `${displayHours}:${displayMinutes} ${ampm}`,
      full: `${day}, ${month}/${dayNum} at ${displayHours}:${displayMinutes} ${ampm}`
    };
  };

  // Calculate move distance for each modification
  const enhancedModifications = useMemo(() => {
    return modifications.map(mod => {
      const oldDate = new Date(mod.old_start);
      const newDate = new Date(mod.new_start);
      const timeDiff = (newDate - oldDate) / (1000 * 60); // minutes
      const dayDiff = Math.floor(timeDiff / (60 * 24));
      
      return {
        ...mod,
        timeDiff,
        dayDiff,
        oldFormatted: formatDateTime(mod.old_start),
        newFormatted: formatDateTime(mod.new_start),
        movedDays: dayDiff !== 0,
        movedTime: timeDiff !== 0
      };
    });
  }, [modifications]);

  // Group modifications by day for timeline view
  const timelineData = useMemo(() => {
    const grouped = {};
    enhancedModifications.forEach(mod => {
      const date = mod.newFormatted.date;
      if (!grouped[date]) {
        grouped[date] = [];
      }
      grouped[date].push(mod);
    });
    return Object.entries(grouped).sort((a, b) => 
      new Date(a[1][0].new_start) - new Date(b[1][0].new_start)
    );
  }, [enhancedModifications]);

  // Get score change styling
  const getScoreStyle = (delta) => {
    if (delta > 5) return { color: '#4caf50', icon: '↑↑' };
    if (delta > 0) return { color: '#66bb6a', icon: '↑' };
    if (delta < -5) return { color: '#f44336', icon: '↓↓' };
    if (delta < 0) return { color: '#ff9800', icon: '↓' };
    return { color: '#757575', icon: '•' };
  };

  const healthStyle = getScoreStyle(healthDelta);
  const prodStyle = getScoreStyle(prodDelta);

  return (
    <div className="opt-preview-overlay" onClick={onClose}>
      <div className="opt-preview-modal" onClick={e => e.stopPropagation()}>
        
        {/* Header */}
        <div className="opt-preview-header" style={{ borderLeftColor: optimizationInfo.color }}>
          <div className="opt-header-content">
            <div className="opt-title-row">
              <span className="opt-icon">{optimizationInfo.icon}</span>
              <div className="opt-title-text">
                <h2>{optimizationInfo.title}</h2>
                <p className="opt-description">{optimizationInfo.description}</p>
              </div>
            </div>
            <button className="opt-close-btn" onClick={onClose} disabled={applying}>×</button>
          </div>
        </div>

        {applying ? (
          <div className="opt-applying">
            <div className="opt-spinner"></div>
            <p>Applying optimization...</p>
          </div>
        ) : (
          <>
            {/* Score Impact Summary */}
            <div className="opt-score-summary">
              <h3>📊 Score Impact</h3>
              <div className="opt-score-cards">
                <div className="opt-score-card">
                  <div className="opt-score-label">Health Score</div>
                  <div className="opt-score-change">
                    <span className="opt-score-value">{healthBefore}</span>
                    <span className="opt-score-arrow">→</span>
                    <span className="opt-score-value" style={{ color: healthStyle.color }}>
                      {healthAfter}
                    </span>
                    <span 
                      className="opt-score-delta"
                      style={{ color: healthStyle.color }}
                    >
                      {healthStyle.icon} {healthDelta > 0 ? '+' : ''}{healthDelta}
                    </span>
                  </div>
                </div>
                <div className="opt-score-card">
                  <div className="opt-score-label">Productivity Score</div>
                  <div className="opt-score-change">
                    <span className="opt-score-value">{prodBefore}</span>
                    <span className="opt-score-arrow">→</span>
                    <span className="opt-score-value" style={{ color: prodStyle.color }}>
                      {prodAfter}
                    </span>
                    <span 
                      className="opt-score-delta"
                      style={{ color: prodStyle.color }}
                    >
                      {prodStyle.icon} {prodDelta > 0 ? '+' : ''}{prodDelta}
                    </span>
                  </div>
                </div>
              </div>
            </div>

            {/* View Mode Tabs */}
            <div className="opt-tabs">
              <button 
                className={`opt-tab ${viewMode === 'changes' ? 'active' : ''}`}
                onClick={() => setViewMode('changes')}
              >
                📝 Changes ({modifications.length})
              </button>
              <button 
                className={`opt-tab ${viewMode === 'timeline' ? 'active' : ''}`}
                onClick={() => setViewMode('timeline')}
              >
                📅 Timeline
              </button>
              {recommendations.length > 0 && (
                <button 
                  className={`opt-tab ${viewMode === 'impact' ? 'active' : ''}`}
                  onClick={() => setViewMode('impact')}
                >
                  💡 Insights ({recommendations.length})
                </button>
              )}
            </div>

            {/* Content Area */}
            <div className="opt-content">
              {/* Changes View */}
              {viewMode === 'changes' && (
                <div className="opt-changes-list">
                  {enhancedModifications.map((mod, index) => (
                    <div key={index} className="opt-change-item">
                      <div className="opt-change-number">{index + 1}</div>
                      <div className="opt-change-content">
                        <div className="opt-change-title">{mod.title}</div>
                        <div className="opt-change-times">
                          <div className="opt-time-block old">
                            <span className="opt-time-label">Current</span>
                            <div className="opt-time-value">
                              <span className="opt-date">{mod.oldFormatted.date}</span>
                              <span className="opt-time">{mod.oldFormatted.time}</span>
                            </div>
                          </div>
                          <div className="opt-arrow">→</div>
                          <div className="opt-time-block new">
                            <span className="opt-time-label">New</span>
                            <div className="opt-time-value">
                              <span className="opt-date">{mod.newFormatted.date}</span>
                              <span className="opt-time">{mod.newFormatted.time}</span>
                            </div>
                          </div>
                        </div>
                        {mod.reason && (
                          <div className="opt-change-reason">
                            <span className="opt-reason-icon">💡</span>
                            {mod.reason}
                          </div>
                        )}
                        {mod.movedDays && (
                          <div className="opt-moved-badge">
                            📅 Moved {Math.abs(mod.dayDiff)} day{Math.abs(mod.dayDiff) !== 1 ? 's' : ''}
                          </div>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              )}

              {/* Timeline View */}
              {viewMode === 'timeline' && (
                <div className="opt-timeline">
                  {timelineData.map(([date, mods]) => (
                    <div key={date} className="opt-timeline-day">
                      <div className="opt-timeline-date">{date}</div>
                      <div className="opt-timeline-events">
                        {mods.map((mod, idx) => (
                          <div key={idx} className="opt-timeline-event">
                            <div className="opt-timeline-time">{mod.newFormatted.time}</div>
                            <div className="opt-timeline-title">{mod.title}</div>
                            {mod.movedDays && (
                              <span className="opt-timeline-moved">
                                from {mod.oldFormatted.date}
                              </span>
                            )}
                          </div>
                        ))}
                      </div>
                    </div>
                  ))}
                </div>
              )}

              {/* Insights View */}
              {viewMode === 'impact' && recommendations.length > 0 && (
                <div className="opt-insights">
                  {recommendations.map((rec, index) => (
                    <div key={index} className="opt-insight-item">
                      <div className="opt-insight-icon">💡</div>
                      <div className="opt-insight-content">
                        <div className="opt-insight-action">{rec.action}</div>
                        <div className="opt-insight-reason">{rec.reason}</div>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* Action Buttons */}
            <div className="opt-actions">
              <button 
                className="opt-btn opt-btn-cancel"
                onClick={onClose}
                disabled={applying}
              >
                Cancel
              </button>
              <button 
                className="opt-btn opt-btn-apply"
                onClick={onApply}
                disabled={applying || modifications.length === 0}
              >
                {modifications.length > 0 
                  ? `Apply ${modifications.length} Change${modifications.length !== 1 ? 's' : ''}`
                  : 'No Changes'
                }
              </button>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
