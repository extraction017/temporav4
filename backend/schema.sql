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
    work_outcome TEXT NOT NULL DEFAULT 'planned'
        CHECK(work_outcome IN ('planned', 'completed', 'missed')),
    work_actual_minutes INTEGER CHECK(work_actual_minutes IS NULL OR
        (work_actual_minutes > 0 AND work_outcome = 'completed')),
    all_day INTEGER NOT NULL DEFAULT 0 CHECK(all_day IN (0, 1)),
    import_key TEXT,
    
    -- Extra information field
    notes TEXT,                 -- Optional notes/extra info (max 200 chars enforced in app)
    
    -- Metadata
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
    
    -- Foreign key for recurring instances
    FOREIGN KEY (parent_id) REFERENCES events(id) ON DELETE CASCADE,
    FOREIGN KEY (task_id) REFERENCES tasks(id) ON DELETE RESTRICT
);

-- Critical indexes for performance (MVP - only 2 indexes)
-- This composite index speeds up conflict detection by 50-70%
CREATE INDEX IF NOT EXISTS idx_time_range ON events(start_time, end_time);

-- Type index for filtering recurring/floating events
CREATE INDEX IF NOT EXISTS idx_type ON events(type);
CREATE INDEX IF NOT EXISTS idx_events_series_id ON events(series_id)
    WHERE series_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS idx_events_import_key ON events(import_key)
    WHERE import_key IS NOT NULL;

-- Search indexes for event search functionality
CREATE INDEX IF NOT EXISTS idx_title ON events(title);
CREATE INDEX IF NOT EXISTS idx_category ON events(category);
CREATE INDEX IF NOT EXISTS idx_priority ON events(priority);
CREATE INDEX IF NOT EXISTS idx_events_task_allocations
    ON events(task_id) WHERE task_id IS NOT NULL;

-- Durable task identity is independent from calendar allocation.
CREATE TABLE IF NOT EXISTS projects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    deadline TEXT,
    status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active', 'paused', 'completed'))
);

CREATE TABLE IF NOT EXISTS task_recurrences (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    settings TEXT NOT NULL CHECK(json_valid(settings))
);

CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    notes TEXT NOT NULL DEFAULT '',
    priority TEXT NOT NULL DEFAULT 'medium'
        CHECK(priority IN ('high', 'medium', 'low')),
    category TEXT NOT NULL DEFAULT 'Personal'
        CHECK(category IN ('Work', 'Meeting', 'Personal', 'Recreational', 'Meal')),
    duration INTEGER NOT NULL CHECK(duration > 0),
    original_duration INTEGER CHECK(original_duration IS NULL OR original_duration > 0),
    remaining_minutes INTEGER CHECK(remaining_minutes IS NULL OR remaining_minutes > 0),
    min_block_minutes INTEGER CHECK(min_block_minutes IS NULL OR min_block_minutes > 0),
    max_blocks INTEGER NOT NULL DEFAULT 1 CHECK(max_blocks BETWEEN 1 AND 12),
    earliest_start TEXT,
    deadline TEXT,
    project_id INTEGER REFERENCES projects(id) ON DELETE RESTRICT,
    is_milestone INTEGER NOT NULL DEFAULT 0 CHECK(is_milestone IN (0, 1) AND (is_milestone = 0 OR project_id IS NOT NULL)),
    recurrence_id INTEGER REFERENCES task_recurrences(id) ON DELETE RESTRICT,
    occurrence_key TEXT,
    occurrence_start TEXT,
    occurrence_end TEXT,
    preferred_time TEXT,
    status TEXT NOT NULL DEFAULT 'open'
        CHECK(status IN ('open', 'completed', 'cancelled')),
    completed_at TEXT,
    actual_duration INTEGER CHECK(actual_duration IS NULL OR actual_duration > 0),
    legacy_event_id INTEGER UNIQUE,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK((recurrence_id IS NULL AND occurrence_key IS NULL AND occurrence_start IS NULL AND occurrence_end IS NULL)
       OR (recurrence_id IS NOT NULL AND occurrence_key IS NOT NULL AND occurrence_start IS NOT NULL AND occurrence_end IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS idx_tasks_status_deadline ON tasks(status, deadline);
CREATE INDEX IF NOT EXISTS idx_tasks_project ON tasks(project_id) WHERE project_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS idx_tasks_occurrence_key ON tasks(occurrence_key) WHERE occurrence_key IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_tasks_recurrence_window ON tasks(recurrence_id, occurrence_end) WHERE recurrence_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS task_dependencies (
    task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    prerequisite_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE RESTRICT,
    CHECK(task_id <> prerequisite_id),
    PRIMARY KEY (task_id, prerequisite_id)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS idx_task_dependencies_prerequisite ON task_dependencies(prerequisite_id);

CREATE TABLE IF NOT EXISTS task_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id INTEGER NOT NULL,
    operation TEXT NOT NULL CHECK(operation IN ('create', 'update', 'schedule', 'unschedule', 'complete', 'reopen', 'cancel', 'delete')),
    snapshot TEXT NOT NULL,
    undone_at TEXT,
    timestamp TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_task_history_task ON task_history(task_id, timestamp);
CREATE INDEX IF NOT EXISTS idx_task_history_time_choice ON task_history(json_extract(snapshot, '$.time_choice.at'))
    WHERE undone_at IS NULL AND json_extract(snapshot, '$.time_choice.at') IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_task_history_block_learning ON task_history(json_extract(snapshot, '$.block_learning_at'))
    WHERE undone_at IS NULL AND json_extract(snapshot, '$.block_learning_at') IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_tasks_completed_effort ON tasks(completed_at)
    WHERE status = 'completed' AND actual_duration IS NOT NULL AND original_duration IS NOT NULL;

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
        ORDER BY id DESC
        LIMIT 50
    );
END;

CREATE TABLE IF NOT EXISTS scheduling_preferences (
    id INTEGER PRIMARY KEY CHECK(id = 1),
    availability TEXT NOT NULL DEFAULT '[[["09:00","17:00"]],[["09:00","17:00"]],[["09:00","17:00"]],[["09:00","17:00"]],[["09:00","17:00"]],[],[]]',
    sleep_start TEXT NOT NULL DEFAULT '23:00',
    sleep_end TEXT NOT NULL DEFAULT '07:00',
    round_to_minutes INTEGER NOT NULL DEFAULT 5 CHECK(round_to_minutes IN (5, 10, 15, 30)),
    daily_work_minutes INTEGER CHECK(daily_work_minutes BETWEEN 1 AND 1440),
    transition_minutes INTEGER NOT NULL DEFAULT 0 CHECK(transition_minutes BETWEEN 0 AND 120),
    group_context INTEGER NOT NULL DEFAULT 0 CHECK(group_context IN (0, 1)),
    balance_workload INTEGER NOT NULL DEFAULT 0 CHECK(balance_workload IN (0, 1)),
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

INSERT OR IGNORE INTO scheduling_preferences (id) VALUES (1);

CREATE TABLE IF NOT EXISTS personalization (
    id INTEGER PRIMARY KEY CHECK(id = 1),
    enabled INTEGER NOT NULL DEFAULT 0 CHECK(enabled IN (0, 1)),
    reset_at TEXT
);

INSERT OR IGNORE INTO personalization (id) VALUES (1);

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
