import React from 'react';
import './ScoreImpact.css';

const formatDelta = delta => {
  if (delta === 0) return '0';
  return delta > 0 ? `+${delta}` : `${delta}`;
};

const getDirection = delta => {
  if (delta > 0) return 'positive';
  if (delta < 0) return 'negative';
  return 'neutral';
};

export default function ScoreImpact({ impact, loading = false, error = null }) {
  if (!loading && !error && !impact) return null;

  return (
    <div
      className={`score-impact${loading ? ' is-loading' : ''}`}
      role={error ? 'alert' : 'status'}
      aria-live={error ? 'assertive' : 'polite'}
    >
      {error ? (
        <p className="impact-error">{error}</p>
      ) : loading ? (
        <p className="impact-loading">Updating estimated impact…</p>
      ) : (
        <>
          <p className="impact-label">Estimated schedule impact</p>
          <div className="impact-values">
            {[
              ['Health', impact.health_delta],
              ['Productivity', impact.productivity_delta],
            ].map(([label, delta]) => (
              <div key={label} className={`impact-item ${getDirection(delta)}`}>
                <span className="impact-type">{label}</span>
                <strong className="impact-score">{formatDelta(delta)}</strong>
              </div>
            ))}
          </div>
        </>
      )}
    </div>
  );
}
