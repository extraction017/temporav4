import { HTTP_STATUS, EVENT_COLORS, SCHEDULE_TIME_ZONE } from './constants';

/**
 * Generate user-friendly error messages based on HTTP status and operation
 * @param {Error} error - The error object from axios
 * @param {string} operation - The operation that failed (e.g., 'add event', 'update event')
 * @returns {string} - User-friendly error message
 */
export const handleAPIError = (error, operation = 'operation') => {
  if (error.code === 'ECONNABORTED') {
    return 'The request timed out. Check the calendar before trying again.';
  }
  if (!error.response) {
    return 'Tempora could not reach the local server. Start it, then retry.';
  }
  if (error.response?.status === HTTP_STATUS.CONFLICT) {
    return error.response.data?.error || 'The calendar changed. Refresh and try again.';
  }
  if (error.response?.status === HTTP_STATUS.NOT_FOUND) {
    return 'The requested resource was not found.';
  }
  if (error.response?.status === HTTP_STATUS.BAD_REQUEST) {
    return error.response?.data?.error || 'Invalid request. Please check your input.';
  }
  return `Could not ${operation}. Try again.`;
};

/**
 * Get current date/time for min validation in datetime-local inputs
 * @returns {string} - Formatted date-time string (YYYY-MM-DDTHH:MM)
 */
export const getCurrentDateTime = () => {
  return new Intl.DateTimeFormat('sv-SE', {
    timeZone: SCHEDULE_TIME_ZONE,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hourCycle: 'h23',
  }).format(new Date()).replace(' ', 'T');
};

/**
 * Validate fixed event dates (handles overnight/multi-day events)
 * @param {string} startStr - Start datetime string
 * @param {string} endStr - End datetime string
 * @returns {object} - { valid: boolean, message?: string }
 */
export const validateFixedEventDates = (startStr, endStr) => {
  if (!startStr || !endStr || endStr <= startStr) {
    return { valid: false, message: 'End time must be after start time.' };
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
