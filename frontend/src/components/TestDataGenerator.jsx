import React, { useState } from 'react';
import axios from 'axios';
import toast from 'react-hot-toast';
import { API_BASE_URL } from '../utils/constants';
import './TestDataGenerator.css';

/**
 * TestDataGenerator Component
 * Development tool for generating test events
 * Allows selecting number of days and generates randomized events
 */
const TestDataGenerator = () => {
  const [isOpen, setIsOpen] = useState(false);
  const [days, setDays] = useState(7);
  const [isGenerating, setIsGenerating] = useState(false);

  const handleGenerate = async () => {
    if (days < 1 || days > 30) {
      toast.error('Days must be between 1 and 30');
      return;
    }

    setIsGenerating(true);
    try {
      const response = await axios.post(`${API_BASE_URL}/dev/generate-test-data`, { days });
      
      if (response.data.success) {
        const summary = response.data.summary;
        toast.success(
          `Generated ${summary.total_events} events:\n` +
          `${summary.events_by_type.fixed} fixed, ` +
          `${summary.events_by_type.floating} floating, ` +
          `${summary.events_by_type.recurring} recurring`,
          { duration: 5000 }
        );
        setIsOpen(false);
        
        // Reload page to show new events
        setTimeout(() => window.location.reload(), 1000);
      }
    } catch (error) {
      console.error('Error generating test data:', error);
      toast.error('Failed to generate test data');
    } finally {
      setIsGenerating(false);
    }
  };

  const handleClearAll = async () => {
    if (!window.confirm('Are you sure you want to delete ALL events? This cannot be undone!')) {
      return;
    }

    setIsGenerating(true);
    try {
      const response = await axios.post(`${API_BASE_URL}/dev/clear-all-events`);
      
      if (response.data.success) {
        toast.success(`Deleted ${response.data.deleted_count} events`);
        setIsOpen(false);
        
        // Reload page to show cleared calendar
        setTimeout(() => window.location.reload(), 1000);
      }
    } catch (error) {
      console.error('Error clearing events:', error);
      toast.error('Failed to clear events');
    } finally {
      setIsGenerating(false);
    }
  };

  return (
    <>
      {/* Trigger Button - Bottom Left */}
      <button
        className="test-data-button"
        onClick={() => setIsOpen(true)}
        title="Generate Test Data (Dev Tool)"
      >
        🧪 Test Data
      </button>

      {/* Modal */}
      {isOpen && (
        <div className="test-data-modal-overlay" onClick={() => !isGenerating && setIsOpen(false)}>
          <div className="test-data-modal" onClick={(e) => e.stopPropagation()}>
            <div className="test-data-header">
              <h2>🧪 Test Data Generator</h2>
              <button
                className="close-button"
                onClick={() => setIsOpen(false)}
                disabled={isGenerating}
              >
                ×
              </button>
            </div>

            <div className="test-data-content">
              <p className="test-data-description">
                Generate randomized test events for development and testing.
                Events will include various categories, priorities, and types.
              </p>

              <div className="test-data-input-group">
                <label htmlFor="days-input">Number of Days:</label>
                <input
                  id="days-input"
                  type="number"
                  min="1"
                  max="30"
                  value={days}
                  onChange={(e) => setDays(parseInt(e.target.value) || 1)}
                  disabled={isGenerating}
                />
                <span className="input-hint">1-30 days</span>
              </div>

              <div className="test-data-info">
                <h3>What will be generated:</h3>
                <ul>
                  <li>3-8 fixed events per day</li>
                  <li>1-3 floating events per day (random)</li>
                  <li>1-3 recurring events across the period</li>
                  <li>Mix of all categories (Work, Meeting, Personal, etc.)</li>
                  <li>Mix of all priorities (High, Medium, Low)</li>
                  <li>Randomized times and durations</li>
                </ul>
              </div>

              <div className="test-data-actions">
                <button
                  className="generate-button"
                  onClick={handleGenerate}
                  disabled={isGenerating}
                >
                  {isGenerating ? 'Generating...' : `Generate ${days} Day${days > 1 ? 's' : ''} of Events`}
                </button>
                
                <button
                  className="clear-button"
                  onClick={handleClearAll}
                  disabled={isGenerating}
                >
                  Clear All Events
                </button>

                <button
                  className="cancel-button"
                  onClick={() => setIsOpen(false)}
                  disabled={isGenerating}
                >
                  Cancel
                </button>
              </div>

              <div className="test-data-warning">
                ⚠️ This is a development tool. Generated events are random and may overlap or conflict.
              </div>
            </div>
          </div>
        </div>
      )}
    </>
  );
};

export default TestDataGenerator;
