/**
 * Additional UX/UI Constants
 * Extracted magic numbers for better maintainability
 */

// Schedule Metrics
export const SCHEDULE_METRICS = {
  DEEP_WORK_THRESHOLD_MINUTES: 90,  // Minimum duration for "deep work" blocks
  MAX_CONTINUOUS_WORK_HOURS: 4,     // Maximum hours before break recommended
  OPTIMAL_MEETING_PERCENTAGE: 0.30,  // <30% of work time should be meetings
  SAFE_WORK_HOURS_PER_WEEK: 45,     // Hours/week before diminishing returns
  MIN_RECOVERY_HOURS_PER_WEEK: 10   // Minimum recreation/personal time per week
};

// UI/UX Constants
export const UI = {
  TOAST_DURATION_SUCCESS: 3000,      // Success toast display time (ms)
  TOAST_DURATION_ERROR: 4000,        // Error toast display time (ms)
  DEBOUNCE_SEARCH: 300,              // Search input debounce (ms)
  ANIMATION_DURATION: 200,           // Standard animation duration (ms)
  TOOLTIP_DELAY: 500,                // Hover delay before showing tooltip (ms)
};

// Keyboard Shortcuts
export const KEYBOARD_SHORTCUTS = {
  NEW_FIXED_EVENT: 'f',
  NEW_RECURRING_EVENT: 'r',
  NEW_FLOATING_EVENT: 't',
  BALANCE_WORKLOAD: 'b',
  OPEN_SETTINGS: 's',
  CLOSE_MODAL: 'Escape',
  SAVE_FORM: 'Enter' // When Ctrl/Cmd is pressed
};

// Calendar View Settings
export const CALENDAR_SETTINGS = {
  DEFAULT_VIEW: 'timeGridWeek',
  SLOT_DURATION: '00:15:00',         // 15-minute time slots
  SLOT_MIN_TIME: '06:00:00',         // Earliest time shown
  SLOT_MAX_TIME: '24:00:00',         // Latest time shown
  SCROLL_TIME: '08:00:00',           // Initial scroll position
};

// Form Field Limits
export const FORM_LIMITS = {
  TITLE_MIN_LENGTH: 1,
  TITLE_MAX_LENGTH: 100,
  NOTE_MAX_LENGTH: 200,
  MIN_DURATION_MINUTES: 15,
  MAX_DURATION_HOURS: 8,
  MAX_FREQUENCY_INSTANCES: 52        // Max weekly recurring events in a year
};
