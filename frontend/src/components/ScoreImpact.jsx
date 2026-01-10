import React from 'react';
import './ScoreImpact.css';

/**
 * ScoreImpact Component
 * 
 * Displays real-time health and productivity score predictions
 * Shows "+5 Health, -2 Productivity" with color-coded indicators
 */
export default function ScoreImpact({ impact, loading = false }) {
  if (loading) {
    return (
      <div className="score-impact loading">
        <span className="impact-label">Calculating impact...</span>
      </div>
    );
  }

  if (!impact) {
    return null;
  }

  const { health_delta, productivity_delta } = impact;

  // Format delta with + or - sign
  const formatDelta = (delta) => {
    if (delta === 0) return '0';
    return delta > 0 ? `+${delta}` : `${delta}`;
  };

  // Determine color class based on delta
  const getColorClass = (delta) => {
    if (delta > 0) return 'positive';
    if (delta < 0) return 'negative';
    return 'neutral';
  };

  // Get icon based on delta
  const getIcon = (delta) => {
    if (delta > 0) return '↑';
    if (delta < 0) return '↓';
    return '•';
  };

  // Get overall assessment
  const getOverallAssessment = () => {
    const totalImpact = health_delta + productivity_delta;
    if (totalImpact > 5) return { text: 'Great addition!', class: 'great' };
    if (totalImpact > 0) return { text: 'Positive impact', class: 'good' };
    if (totalImpact === 0) return { text: 'Neutral impact', class: 'neutral' };
    if (totalImpact > -5) return { text: 'Minor concern', class: 'concern' };
    return { text: 'Consider rescheduling', class: 'warning' };
  };

  const assessment = getOverallAssessment();

  return (
    <div className={`score-impact ${assessment.class}`}>
      <div className="impact-header">
        <span className="impact-label">Score Impact:</span>
        <span className={`assessment ${assessment.class}`}>{assessment.text}</span>
      </div>
      
      <div className="impact-values">
        <div className={`impact-item health ${getColorClass(health_delta)}`}>
          <span className="impact-icon">{getIcon(health_delta)}</span>
          <span className="impact-score">{formatDelta(health_delta)}</span>
          <span className="impact-type">Health</span>
        </div>
        
        <div className={`impact-item productivity ${getColorClass(productivity_delta)}`}>
          <span className="impact-icon">{getIcon(productivity_delta)}</span>
          <span className="impact-score">{formatDelta(productivity_delta)}</span>
          <span className="impact-type">Productivity</span>
        </div>
      </div>
      
      {(Math.abs(health_delta) > 5 || Math.abs(productivity_delta) > 5) && (
        <div className="impact-tooltip">
          {health_delta > 5 && <div className="tip positive">✓ Boosts health score</div>}
          {health_delta < -5 && <div className="tip negative">⚠ Reduces health score</div>}
          {productivity_delta > 5 && <div className="tip positive">✓ Boosts productivity score</div>}
          {productivity_delta < -5 && <div className="tip negative">⚠ Reduces productivity score</div>}
        </div>
      )}
    </div>
  );
}
