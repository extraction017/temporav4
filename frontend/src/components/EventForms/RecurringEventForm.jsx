import React from 'react';
import FormField from '../FormField';
import DurationInput from '../DurationInput';
import ScoreImpact from '../ScoreImpact';
import { PRIORITY_OPTIONS, CATEGORY_OPTIONS, VALIDATION } from '../../utils/constants';

/**
 * RecurringEventForm Component
 * Form for creating recurring events with optional preferred time window
 * 
 * @param {object} formData - Current form data
 * @param {function} handleInputChange - Handler for input changes
 * @param {function} handleSubmit - Handler for form submission
 * @param {function} onCancel - Handler for cancel action
 * @param {string} durationUnit - Current duration unit (minutes/hours)
 * @param {function} setDurationUnit - Handler for duration unit change
 * @param {boolean} preferredTimeEnabled - Whether preferred time window is enabled
 * @param {function} setPreferredTimeEnabled - Handler for preferred time toggle
 * @param {string} preferredTimeStart - Preferred time window start
 * @param {function} setPreferredTimeStart - Handler for preferred start time
 * @param {string} preferredTimeEnd - Preferred time window end
 * @param {function} setPreferredTimeEnd - Handler for preferred end time
 * @param {object} validationResult - Real-time validation results
 * @param {boolean} validating - Whether validation is in progress
 */
const RecurringEventForm = ({
  formData,
  handleInputChange,
  handleSubmit,
  onCancel,
  durationUnit,
  setDurationUnit,
  preferredTimeEnabled,
  setPreferredTimeEnabled,
  preferredTimeStart,
  setPreferredTimeStart,
  preferredTimeEnd,
  setPreferredTimeEnd,
  validationResult,
  validating,
  isSubmitting = false
}) => {
  const handleNotesChange = (e) => {
    if (e.target.value.length <= VALIDATION.MAX_NOTE_LENGTH) {
      handleInputChange(e);
    }
  };

  return (
    <form onSubmit={handleSubmit} className="event-form">
      <h3>🔁 Recurring Event</h3>
      <p className="form-description">
        Schedule a repeating task with customizable frequency. 
        The system will automatically find optimal time slots for each instance.
      </p>
      
      <div className="form-row three-cols">
        <FormField
          label="Title"
          type="text"
          name="title"
          value={formData.title}
          onChange={handleInputChange}
          required
        />
        <FormField
          label="Priority"
          type="select"
          name="priority"
          value={formData.priority}
          onChange={handleInputChange}
          options={PRIORITY_OPTIONS}
        />
        <FormField
          label="Category"
          type="select"
          name="category"
          value={formData.category}
          onChange={handleInputChange}
          options={CATEGORY_OPTIONS}
        />
      </div>
      
      <div className="form-row three-cols">
        <FormField
          label="Start Date"
          type="datetime-local"
          name="start_date"
          value={formData.start_date}
          onChange={handleInputChange}
          required
        />
        <DurationInput
          value={formData.duration}
          unit={durationUnit}
          onValueChange={handleInputChange}
          onUnitChange={(e) => setDurationUnit(e.target.value)}
        />
        <FormField
          label="Frequency (days)"
          type="number"
          name="frequency"
          value={formData.frequency}
          onChange={handleInputChange}
          required
          min="1"
        />
      </div>
      
      <div style={{ margin: '15px 0' }}>
        <label style={{ display: 'flex', alignItems: 'center', gap: '8px', cursor: 'pointer' }}>
          <input 
            type="checkbox" 
            checked={preferredTimeEnabled}
            onChange={(e) => setPreferredTimeEnabled(e.target.checked)}
          />
          <span>⏰ Set Preferred Time Window</span>
        </label>
      </div>
      
      {preferredTimeEnabled && (
        <div className="form-row two-cols">
          <FormField
            label="Start Time"
            type="time"
            value={preferredTimeStart}
            onChange={(e) => setPreferredTimeStart(e.target.value)}
          />
          <FormField
            label="End Time"
            type="time"
            value={preferredTimeEnd}
            onChange={(e) => setPreferredTimeEnd(e.target.value)}
          />
        </div>
      )}
      
      <div className="form-field">
        <label>
          📝 Notes (Optional) 
          <span className="char-count">{formData.notes.length}/{VALIDATION.MAX_NOTE_LENGTH}</span>
        </label>
        <textarea
          name="notes"
          value={formData.notes}
          onChange={handleNotesChange}
          placeholder="Add extra information about this event..."
          maxLength={VALIDATION.MAX_NOTE_LENGTH}
          rows={3}
          className="notes-input"
        />
      </div>
      
      {/* Score Impact Prediction */}
      {validationResult?.score_impact && (
        <ScoreImpact 
          impact={validationResult.score_impact}
          loading={validating}
        />
      )}
      
      {/* Real-time Validation Warnings */}
      {validating && !validationResult && (
        <div className="validation-loading">
          ⏳ Checking for schedule conflicts...
        </div>
      )}
      
      {validationResult && (validationResult.errors?.length > 0 || validationResult.warnings?.length > 0 || validationResult.suggestions?.length > 0) && (
        <div className="validation-results">
          {/* Errors (blocking issues) */}
          {validationResult.errors && validationResult.errors.length > 0 && (
            <div className="validation-section validation-errors">
              <h4>❌ Errors</h4>
              {validationResult.errors.map((error, idx) => (
                <div key={idx} className="validation-item error">
                  <strong>{error.type}:</strong> {error.message}
                </div>
              ))}
            </div>
          )}
          
          {/* Warnings (recommended to fix) */}
          {validationResult.warnings && validationResult.warnings.length > 0 && (
            <div className="validation-section validation-warnings">
              <h4>⚠️ Warnings</h4>
              {validationResult.warnings.map((warning, idx) => (
                <div key={idx} className="validation-item warning">
                  <strong>{warning.type}:</strong> {warning.message}
                </div>
              ))}
            </div>
          )}
          
          {/* Suggestions (helpful tips) */}
          {validationResult.suggestions && validationResult.suggestions.length > 0 && (
            <div className="validation-section validation-suggestions">
              <h4>💡 Suggestions</h4>
              {validationResult.suggestions.map((suggestion, idx) => (
                <div key={idx} className="validation-item suggestion">
                  <strong>{suggestion.type}:</strong> {suggestion.message}
                </div>
              ))}
            </div>
          )}
        </div>
      )}
      
      <div className="form-buttons">
        <button type="submit" disabled={isSubmitting}>
          {isSubmitting ? 'Creating...' : 'Create Event'}
        </button>
        <button type="button" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
};

export default RecurringEventForm;
