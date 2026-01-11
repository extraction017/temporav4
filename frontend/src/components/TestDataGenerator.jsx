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
  const [startDate, setStartDate] = useState(new Date().toISOString().split('T')[0]);
  const [isGenerating, setIsGenerating] = useState(false);
  
  // Event type selections
  const [generateFixed, setGenerateFixed] = useState(true);
  const [generateFloating, setGenerateFloating] = useState(true);
  const [generateRecurring, setGenerateRecurring] = useState(true);
  
  // Priority selections
  const [priorities, setPriorities] = useState({
    high: true,
    medium: true,
    low: true
  });
  
  // Category selections
  const [categories, setCategories] = useState({
    Work: true,
    Meeting: true,
    Personal: true,
    Recreational: true,
    Meal: true
  });

  const handleGenerate = async () => {
    if (days < 1 || days > 30) {
      toast.error('Days must be between 1 and 30');
      return;
    }

    // Validate at least one event type is selected
    if (!generateFixed && !generateFloating && !generateRecurring) {
      toast.error('Please select at least one event type');
      return;
    }

    // Validate at least one priority is selected
    const selectedPriorities = Object.entries(priorities)
      .filter(([_, enabled]) => enabled)
      .map(([key, _]) => key);
    
    if (selectedPriorities.length === 0) {
      toast.error('Please select at least one priority');
      return;
    }

    // Validate at least one category is selected
    const selectedCategories = Object.entries(categories)
      .filter(([_, enabled]) => enabled)
      .map(([key, _]) => key);
    
    if (selectedCategories.length === 0) {
      toast.error('Please select at least one category');
      return;
    }

    setIsGenerating(true);
    try {
      const response = await axios.post(`${API_BASE_URL}/dev/generate-test-data`, { 
        days,
        start_date: startDate,
        event_types: {
          fixed: generateFixed,
          floating: generateFloating,
          recurring: generateRecurring
        },
        priorities: selectedPriorities,
        categories: selectedCategories
      });
      
      if (response.data.success) {
        const summary = response.data.summary;
        toast.success(
          `Generated ${summary.total_events} events:\n` +
          `${summary.events_by_type.fixed || 0} fixed, ` +
          `${summary.events_by_type.floating || 0} floating, ` +
          `${summary.events_by_type.recurring || 0} recurring`,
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
                Customize event types, priorities, and categories.
              </p>

              <div className="test-data-input-group">
                <label htmlFor="start-date-input">Start Date:</label>
                <input
                  id="start-date-input"
                  type="date"
                  value={startDate}
                  onChange={(e) => setStartDate(e.target.value)}
                  disabled={isGenerating}
                />
              </div>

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

              <div className="test-data-options">
                <h3>Event Types:</h3>
                <div className="checkbox-group">
                  <label>
                    <input
                      type="checkbox"
                      checked={generateFixed}
                      onChange={(e) => setGenerateFixed(e.target.checked)}
                      disabled={isGenerating}
                    />
                    Fixed Events (3-8 per day)
                  </label>
                  <label>
                    <input
                      type="checkbox"
                      checked={generateFloating}
                      onChange={(e) => setGenerateFloating(e.target.checked)}
                      disabled={isGenerating}
                    />
                    Floating Events (1-3 per day)
                  </label>
                  <label>
                    <input
                      type="checkbox"
                      checked={generateRecurring}
                      onChange={(e) => setGenerateRecurring(e.target.checked)}
                      disabled={isGenerating}
                    />
                    Recurring Events (1-3 series)
                  </label>
                </div>
              </div>

              <div className="test-data-options">
                <h3>Priorities:</h3>
                <div className="checkbox-group">
                  <label>
                    <input
                      type="checkbox"
                      checked={priorities.high}
                      onChange={(e) => setPriorities({...priorities, high: e.target.checked})}
                      disabled={isGenerating}
                    />
                    High
                  </label>
                  <label>
                    <input
                      type="checkbox"
                      checked={priorities.medium}
                      onChange={(e) => setPriorities({...priorities, medium: e.target.checked})}
                      disabled={isGenerating}
                    />
                    Medium
                  </label>
                  <label>
                    <input
                      type="checkbox"
                      checked={priorities.low}
                      onChange={(e) => setPriorities({...priorities, low: e.target.checked})}
                      disabled={isGenerating}
                    />
                    Low
                  </label>
                </div>
              </div>

              <div className="test-data-options">
                <h3>Categories:</h3>
                <div className="checkbox-group">
                  <label>
                    <input
                      type="checkbox"
                      checked={categories.Work}
                      onChange={(e) => setCategories({...categories, Work: e.target.checked})}
                      disabled={isGenerating}
                    />
                    Work
                  </label>
                  <label>
                    <input
                      type="checkbox"
                      checked={categories.Meeting}
                      onChange={(e) => setCategories({...categories, Meeting: e.target.checked})}
                      disabled={isGenerating}
                    />
                    Meeting
                  </label>
                  <label>
                    <input
                      type="checkbox"
                      checked={categories.Personal}
                      onChange={(e) => setCategories({...categories, Personal: e.target.checked})}
                      disabled={isGenerating}
                    />
                    Personal
                  </label>
                  <label>
                    <input
                      type="checkbox"
                      checked={categories.Recreational}
                      onChange={(e) => setCategories({...categories, Recreational: e.target.checked})}
                      disabled={isGenerating}
                    />
                    Recreational
                  </label>
                  <label>
                    <input
                      type="checkbox"
                      checked={categories.Meal}
                      onChange={(e) => setCategories({...categories, Meal: e.target.checked})}
                      disabled={isGenerating}
                    />
                    Meal
                  </label>
                </div>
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
