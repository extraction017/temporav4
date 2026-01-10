import React from 'react';
import FormField from '../FormField';
import { getCurrentDateTime } from '../../utils/eventHelpers';
import { OPTIMIZATION } from '../../utils/constants';

/**
 * RescheduleForm Component
 * Form for workload balancing optimization
 * 
 * @param {object} formData - Current form data
 * @param {function} handleInputChange - Handler for input changes
 * @param {function} handleSubmit - Handler for form submission
 * @param {function} onCancel - Handler for cancel action
 */
const RescheduleForm = ({
  formData,
  handleInputChange,
  handleSubmit,
  onCancel,
  isSubmitting = false
}) => {
  return (
    <form onSubmit={handleSubmit} className="event-form">
      <h3>⚖️ Balance Workload</h3>
      <p className="form-description">
        Evenly distribute events across the selected time range to balance daily workload.
        Events are redistributed by total duration (not just count) to prevent overloaded days.
        <br /><strong>Maximum range: {OPTIMIZATION.MAX_DAYS} days • Cannot schedule in the past</strong>
      </p>
      
      <div className="form-row two-cols">
        <FormField
          label="Start Date/Time"
          type="datetime-local"
          name="start"
          value={formData.start}
          onChange={handleInputChange}
          min={getCurrentDateTime()}
          required
        />
        <FormField
          label={`End Date/Time (Max ${OPTIMIZATION.MAX_DAYS} days from start)`}
          type="datetime-local"
          name="end"
          value={formData.end}
          onChange={handleInputChange}
          min={getCurrentDateTime()}
          required
        />
      </div>
      
      <div className="optimization-info">
        <p className="info-text">
          <strong>How workload is balanced:</strong>
        </p>
        <ul className="optimization-list">
          <li>🔒 <strong>Locked events</strong> - Never moved (immovable anchors)</li>
          <li>⚖️ <strong>Duration-based balancing</strong> - Days balanced by total hours, not just event count</li>
          <li>📊 <strong>Priority ordering</strong> - High priority scheduled first, then medium, then low</li>
          <li>🎯 <strong>Smart placement</strong> - Events placed in appropriate time windows by category</li>
        </ul>
      </div>
      
      <div className="form-buttons">
        <button type="submit" disabled={isSubmitting}>
          {isSubmitting ? 'Optimizing...' : 'Balance Workload'}
        </button>
        <button type="button" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
};

export default RescheduleForm;
