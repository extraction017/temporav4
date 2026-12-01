-- TEMPORA Event Management System - SQLite Schema
-- Minimal MVP version with essential indexes only

-- Main events table - stores all event types
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    priority TEXT NOT NULL CHECK(priority IN ('high', 'medium', 'low')),
    type TEXT NOT NULL CHECK(type IN ('event', 'recurring', 'recurring_instance', 'floating')),
    category TEXT NOT NULL DEFAULT 'Personal' CHECK(category IN ('Work', 'Meeting', 'Personal', 'Recreational', 'Meal')),
    start_time TEXT NOT NULL,  -- ISO 8601 format: YYYY-MM-DDTHH:MM:SS
    end_time TEXT NOT NULL,     -- ISO 8601 format: YYYY-MM-DDTHH:MM:SS
    locked INTEGER DEFAULT 0,   -- SQLite boolean: 0 = False, 1 = True
    
    -- Recurring event fields (NULL for non-recurring)
    parent_id INTEGER,          -- Links recurring_instance to parent recurring event
    series_id TEXT,             -- Groups independently deletable recurring occurrences
    duration INTEGER,           -- Duration in minutes (for recurring/floating)
    frequency INTEGER,          -- Frequency in days (for recurring)
    
    -- Floating event fields (NULL for non-floating)
    earliest_start TEXT,        -- Earliest possible start time
    deadline TEXT,              -- Must complete by this time
    
    -- Preferred time window (stored as JSON string)
    preferred_time TEXT,        -- JSON: {"enabled": bool, "start": "HH:MM", "end": "HH:MM"}
    task_id INTEGER,             -- Optional durable task identity for floating allocations
    
    -- Extra information field
    notes TEXT,                 -- Optional notes/extra info (max 200 chars enforced in app)
    
    -- Metadata
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
    
    -- Foreign key for recurring instances
    FOREIGN KEY (parent_id) REFERENCES events(id) ON DELETE CASCADE
);

-- Critical indexes for performance (MVP - only 2 indexes)
-- This composite index speeds up conflict detection by 50-70%
CREATE INDEX IF NOT EXISTS idx_time_range ON events(start_time, end_time);

-- Type index for filtering recurring/floating events
CREATE INDEX IF NOT EXISTS idx_type ON events(type);
CREATE INDEX IF NOT EXISTS idx_events_series_id ON events(series_id)
    WHERE series_id IS NOT NULL;

-- Search indexes for event search functionality
CREATE INDEX IF NOT EXISTS idx_title ON events(title);
CREATE INDEX IF NOT EXISTS idx_category ON events(category);
CREATE INDEX IF NOT EXISTS idx_priority ON events(priority);
CREATE UNIQUE INDEX IF NOT EXISTS idx_events_task_id
    ON events(task_id) WHERE task_id IS NOT NULL;

-- Durable task identity is independent from calendar allocation.
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    notes TEXT NOT NULL DEFAULT '',
    priority TEXT NOT NULL DEFAULT 'medium'
        CHECK(priority IN ('high', 'medium', 'low')),
    category TEXT NOT NULL DEFAULT 'Personal'
        CHECK(category IN ('Work', 'Meeting', 'Personal', 'Recreational', 'Meal')),
    duration INTEGER NOT NULL CHECK(duration > 0),
    earliest_start TEXT,
    deadline TEXT,
    preferred_time TEXT,
    status TEXT NOT NULL DEFAULT 'open'
        CHECK(status IN ('open', 'completed', 'cancelled')),
    completed_at TEXT,
    actual_duration INTEGER CHECK(actual_duration IS NULL OR actual_duration > 0),
    legacy_event_id INTEGER UNIQUE,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_tasks_status_deadline ON tasks(status, deadline);

CREATE TABLE IF NOT EXISTS task_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id INTEGER NOT NULL,
    operation TEXT NOT NULL CHECK(operation IN ('create', 'update', 'schedule', 'unschedule', 'complete', 'reopen', 'cancel', 'delete')),
    snapshot TEXT NOT NULL,
    undone_at TEXT,
    timestamp TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (task_id) REFERENCES tasks(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_task_history_task ON task_history(task_id, timestamp);

-- Event history table for undo functionality
CREATE TABLE IF NOT EXISTS event_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id INTEGER NOT NULL,           -- ID of the affected event
    operation TEXT NOT NULL CHECK(operation IN ('create', 'update', 'delete', 'optimize', 'drag')),
    
    -- Snapshot of event state before operation
    snapshot TEXT NOT NULL,              -- JSON snapshot of event data
    
    -- Metadata
    timestamp TEXT DEFAULT CURRENT_TIMESTAMP,
    user_id INTEGER DEFAULT 1,           -- For future multi-user support
    
    -- Optional operation details
    operation_details TEXT               -- JSON with additional context (e.g., optimization parameters)
);

-- Index for quick history lookup (latest 50 operations)
CREATE INDEX IF NOT EXISTS idx_history_timestamp ON event_history(timestamp DESC);

-- Cleanup trigger to keep only last 50 history entries
CREATE TRIGGER IF NOT EXISTS cleanup_old_history
AFTER INSERT ON event_history
BEGIN
    DELETE FROM event_history
    WHERE id NOT IN (
        SELECT id FROM event_history
        ORDER BY timestamp DESC
        LIMIT 50
    );
END;

-- User preferences table for smart scheduling
CREATE TABLE IF NOT EXISTS user_preferences (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER DEFAULT 1,  -- For future multi-user support
    
    -- Sleep schedule (HH:MM format)
    sleep_start TEXT DEFAULT '23:00',  -- Bedtime
    sleep_end TEXT DEFAULT '07:00',    -- Wake time
    
    -- Work hours (HH:MM format)
    work_start TEXT DEFAULT '09:00',
    work_end TEXT DEFAULT '18:00',
    
    -- Scheduling preferences
    round_to_minutes INTEGER DEFAULT 5,  -- Round times to 5, 10, 15, or 30 minutes
    
    -- Score optimization priority (NEW for Phase 3)
    optimization_priority TEXT DEFAULT 'balanced' CHECK(optimization_priority IN ('health', 'productivity', 'balanced')),
    
    -- Metadata
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
);

-- Insert default preferences for user 1
INSERT OR IGNORE INTO user_preferences (id, user_id) VALUES (1, 1);

-- Score history table for tracking trends over time
CREATE TABLE IF NOT EXISTS score_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date TEXT NOT NULL UNIQUE,           -- Date in YYYY-MM-DD format
    health_score INTEGER NOT NULL,       -- Health score (0-100)
    productivity_score INTEGER NOT NULL, -- Productivity score (0-100)
    
    -- Score components for detailed analysis
    health_breakdown TEXT,               -- JSON with score breakdown
    productivity_breakdown TEXT,         -- JSON with score breakdown
    
    -- Metadata
    recorded_at TEXT DEFAULT CURRENT_TIMESTAMP,
    
    -- Index for date lookups
    CHECK(health_score >= 0 AND health_score <= 100),
    CHECK(productivity_score >= 0 AND productivity_score <= 100)
);

CREATE INDEX IF NOT EXISTS idx_score_date ON score_history(date DESC);

-- Goals table for user-defined targets
CREATE TABLE IF NOT EXISTS goals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER DEFAULT 1,
    
    -- Goal details
    type TEXT NOT NULL CHECK(type IN ('health', 'productivity', 'custom')),
    target_value INTEGER NOT NULL,       -- Target score (0-100)
    current_value INTEGER,               -- Current progress
    
    -- Time frame
    start_date TEXT NOT NULL,
    target_date TEXT NOT NULL,
    
    -- Goal metadata
    title TEXT NOT NULL,
    description TEXT,
    achieved INTEGER DEFAULT 0,          -- Boolean: 0 = in progress, 1 = achieved
    achieved_at TEXT,
    
    -- Timestamps
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_goals_user ON goals(user_id, achieved);
CREATE INDEX IF NOT EXISTS idx_goals_date ON goals(target_date);

-- Event templates table for quick event creation
CREATE TABLE IF NOT EXISTS event_templates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER DEFAULT 1,
    
    -- Template metadata
    name TEXT NOT NULL,                  -- Template name (e.g., "Daily Standup")
    description TEXT,                    -- Optional description
    
    -- Event properties
    title TEXT NOT NULL,                 -- Default event title
    priority TEXT NOT NULL DEFAULT 'medium' CHECK(priority IN ('high', 'medium', 'low')),
    category TEXT NOT NULL DEFAULT 'Personal' CHECK(category IN ('Work', 'Meeting', 'Personal', 'Recreational', 'Meal')),
    duration INTEGER NOT NULL,           -- Duration in minutes
    notes TEXT,                          -- Default notes
    
    -- Usage tracking
    use_count INTEGER DEFAULT 0,        -- How many times template has been used
    last_used TEXT,                     -- Last time template was used
    
    -- Metadata
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_templates_user ON event_templates(user_id);
CREATE INDEX IF NOT EXISTS idx_templates_name ON event_templates(name);

-- A preview is an explicit, one-time approval boundary for scheduled moves.
CREATE TABLE IF NOT EXISTS planning_previews (
    plan_id TEXT PRIMARY KEY,
    snapshot_id TEXT NOT NULL,
    moves_json TEXT NOT NULL
);
