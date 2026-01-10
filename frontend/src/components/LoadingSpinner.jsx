import React from 'react';
import './LoadingSpinner.css';

/**
 * LoadingSpinner Component
 * Displays a spinning loader with optional text
 * 
 * @param {string} size - Size variant: 'small', 'medium', 'large'
 * @param {string} text - Optional loading text to display
 * @param {boolean} inline - Whether to display inline vs centered
 */
const LoadingSpinner = ({ size = 'medium', text = '', inline = false }) => {
  const sizeClass = `spinner-${size}`;
  const containerClass = inline ? 'spinner-inline' : 'spinner-centered';

  return (
    <div className={`loading-spinner ${containerClass}`}>
      <div className={`spinner ${sizeClass}`}></div>
      {text && <p className="spinner-text">{text}</p>}
    </div>
  );
};

export default LoadingSpinner;
