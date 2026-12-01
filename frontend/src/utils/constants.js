// API Configuration
export const API_BASE_URL = import.meta.env.VITE_API_URL || "http://127.0.0.1:5000";

// Event type constants to avoid magic strings
export const EVENT_TYPES = {
  FIXED: 'event',        // Backend uses 'event' not 'fixed'
  RECURRING: 'recurring',
  FLOATING: 'floating'
};

// Priority options for event forms
export const PRIORITY_OPTIONS = [
  { value: 'high', label: 'High' },
  { value: 'medium', label: 'Medium' },
  { value: 'low', label: 'Low' }
];

// Category options for event forms
export const CATEGORY_OPTIONS = [
  { value: 'Work', label: '💼 Work' },
  { value: 'Meeting', label: '🤝 Meeting' },
  { value: 'Personal', label: '👤 Personal' },
  { value: 'Recreational', label: '🎯 Recreational' },
  { value: 'Meal', label: '🍽️ Meal' }
];

export const SCHEDULE_TIME_ZONE = "Europe/Berlin";

// Time format configuration for FullCalendar
export const TIME_FORMAT = {
  hour: '2-digit',
  minute: '2-digit',
  hour12: false,
};

// Validation constants
export const VALIDATION = {
  DEBOUNCE_MS: 500,              // Form validation debounce (ms)
  MAX_NOTE_LENGTH: 200,          // Maximum characters in notes field
  MIN_DURATION_MINUTES: 15,      // Minimum event duration
  MAX_DURATION_HOURS: 8,         // Maximum event duration
};

// Time constants
export const TIME = {
  MS_PER_DAY: 1000 * 60 * 60 * 24,
  MINUTES_PER_HOUR: 60,
  DEEP_WORK_THRESHOLD: 90,       // Minutes for "deep work" block
};

// Optimization constants
export const OPTIMIZATION = {
  MAX_DAYS: 7,                   // Maximum days for workload optimization
  MIN_SLOT_DURATION: 15,         // Minimum time slot (minutes)
  MAX_CONTINUOUS_WORK: 240,      // 4 hours max without break (minutes)
};

// HTTP Status codes
export const HTTP_STATUS = {
  OK: 200,
  CREATED: 201,
  BAD_REQUEST: 400,
  NOT_FOUND: 404,
  CONFLICT: 409,
  SERVER_ERROR: 500,
};

// Event colors by priority
export const EVENT_COLORS = {
  HIGH: "#8b7db8",      // Bluish-purple (important)
  MEDIUM: "#6a9bd6",    // Clear blue (balanced)
  LOW: "#5dae9f",       // Bluish-green/teal (calm)
};

// Default form values
export const DEFAULT_FORM_DATA = {
  title: "",
  priority: "medium",
  category: "Personal",
  start: "",
  end: "",
  duration: "",
  frequency: "",
  start_date: "",
  preferred_time: "",
  earliest_start: "",
  deadline: "",
  notes: "",
};

// Default preferences
export const DEFAULT_PREFERENCES = {
  sleep_start: '23:00',
  sleep_end: '07:00',
  work_start: '09:00',
  work_end: '18:00',
  round_to_minutes: 5
};

// Default preferred time window
export const DEFAULT_PREFERRED_TIME = {
  enabled: false,
  start: "09:00",
  end: "17:00"
};
