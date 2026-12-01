import { HTTP_STATUS, EVENT_COLORS } from './constants';

/**
 * Generate user-friendly error messages based on HTTP status and operation
 * @param {Error} error - The error object from axios
 * @param {string} operation - The operation that failed (e.g., 'add event', 'update event')
 * @returns {string} - User-friendly error message
 */
export const handleAPIError = (error, operation = 'operation') => {
  if (error.response?.status === HTTP_STATUS.CONFLICT) {
    return 'The time slot for this event is already occupied.';
  }
  if (error.response?.status === HTTP_STATUS.NOT_FOUND) {
    return 'The requested resource was not found.';
  }
  if (error.response?.status === HTTP_STATUS.BAD_REQUEST) {
    return error.response?.data?.error || 'Invalid request. Please check your input.';
  }
  return `Failed to ${operation}. Please check the console for details.`;
};

/**
 * Get current date/time for min validation in datetime-local inputs
 * @returns {string} - Formatted date-time string (YYYY-MM-DDTHH:MM)
 */
export const getCurrentDateTime = () => {
  const now = new Date();
  const year = now.getFullYear();
  const month = String(now.getMonth() + 1).padStart(2, '0');
  const day = String(now.getDate()).padStart(2, '0');
  const hours = String(now.getHours()).padStart(2, '0');
  const minutes = String(now.getMinutes()).padStart(2, '0');
  return `${year}-${month}-${day}T${hours}:${minutes}`;
};

/**
 * Validate fixed event dates (handles overnight/multi-day events)
 * @param {string} startStr - Start datetime string
 * @param {string} endStr - End datetime string
 * @returns {object} - { valid: boolean, message?: string }
 */
export const validateFixedEventDates = (startStr, endStr) => {
  const startDateTime = new Date(startStr);
  const endDateTime = new Date(endStr);
  
  // Extract just the dates (without time) for comparison
  const startDateOnly = new Date(startDateTime).setHours(0, 0, 0, 0);
  const endDateOnly = new Date(endDateTime).setHours(0, 0, 0, 0);
  
  // Case 1: End date is before start date (e.g., Oct 13 → Oct 12)
  if (endDateOnly < startDateOnly) {
    return {
      valid: false,
      message: "End date is before start date."
    };
  }
  
  // Case 2: Multi-day event (e.g., Oct 12 22:00 → Oct 13 06:00)
  // These are always valid since they span multiple days
  if (endDateOnly > startDateOnly) {
    return { valid: true };
  }
  
  // Case 3: Same-day event - check if end time is after start time
  if (endDateTime <= startDateTime) {
    return {
      valid: false,
      message: "End time must be after start time."
    };
  }
  
  return { valid: true };
};

/**
 * Get event color based on priority
 * @param {object} event - Event object with priority property
 * @returns {string} - Color hex code
 */
export const getEventColor = (event) => {
  if (event.priority === "high") return EVENT_COLORS.HIGH;
  if (event.priority === "medium") return EVENT_COLORS.MEDIUM;
  return EVENT_COLORS.LOW;
};
