import React, { Suspense, lazy, useCallback, useState, useEffect, useRef, useMemo } from 'react';
import FullCalendar from "@fullcalendar/react";
import "@fullcalendar/react/skeleton.css";
import dayGridPlugin from "@fullcalendar/react/daygrid";
import timeGridPlugin from "@fullcalendar/react/timegrid";
import interactionPlugin from "@fullcalendar/react/interaction";
import monarchTheme from '@fullcalendar/react/themes/monarch';
import '@fullcalendar/react/themes/monarch/theme.css';
import '@fullcalendar/react/themes/monarch/palettes/blue.css';
import axios from "axios";
import toast from 'react-hot-toast';

// Styles
import './Calendar.css';

// Custom Hooks
import { useEvents } from './hooks/useEvents';
import { usePreferences } from './hooks/usePreferences';
import { useEventForm } from './hooks/useEventForm';
import { useKeyboardShortcuts } from './hooks/useKeyboardShortcuts';
import { useUndo } from './hooks/useUndo';

// Components
const Analytics = lazy(() => import('./components/Analytics.jsx'));
import GuideModal from './components/GuideModal';
import TemplateLibrary from './components/TemplateLibrary';
import EventContextMenu from './components/EventContextMenu';
import EditEventModal from './components/EditEventModal';
import SettingsModal from './components/SettingsModal';
import EventSearch from './components/EventSearch';
import ConfirmDialog from './components/ConfirmDialog';
import PlanningPanel from './components/PlanningPanel';
import FixedEventForm from './components/EventForms/FixedEventForm';
import RecurringEventForm from './components/EventForms/RecurringEventForm';
import FloatingEventForm from './components/EventForms/FloatingEventForm';
import RescheduleForm from './components/EventForms/RescheduleForm';

// Utils
import { EVENT_TYPES, PRIORITY_OPTIONS, CATEGORY_OPTIONS, TIME_FORMAT, API_BASE_URL } from './utils/constants';

const ChevronIcon = ({ direction = 'right' }) => (
  <svg
    aria-hidden="true"
    className={`chevron-icon chevron-${direction}`}
    viewBox="0 0 16 16"
    fill="none"
  >
    <path d="m6 3 5 5-5 5" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" />
  </svg>
);

const Calendar = ({ theme, onThemeChange }) => {
  // ===== Custom Hooks =====
  const { 
    events, 
    loading: eventsLoading,
    error: eventsError,
    fetchEvents,
    createEvent,
    updateEvent,
    deleteEvent,
    toggleLock,
    getEventById,
    applyOptimization
  } = useEvents();

  const {
    preferences,
    error: preferencesError,
    savePreferences,
    updatePreference
  } = usePreferences();

  const { canUndo, isUndoing, performUndo, checkUndoAvailable } = useUndo(fetchEvents);

  const {
    formData,
    activeForm,
    editingEvent,
    validationResult,
    validating,
    isSubmitting,
    durationUnit,
    preferredTimeEnabled,
    preferredTimeStart,
    preferredTimeEnd,
    handleInputChange,
    resetForm,
    openForm,
    loadEventForEdit,
    handleSubmit,
    setDurationUnit,
    setPreferredTimeEnabled,
    setPreferredTimeStart,
    setPreferredTimeEnd
  } = useEventForm(createEvent, updateEvent, getEventById, applyOptimization);

  // ===== Keyboard Shortcuts =====
  const handleUndo = () => {
    if (canUndo && !isUndoing) {
      performUndo();
    }
  };

  useKeyboardShortcuts({
    'f': () => !activeForm && openForm(EVENT_TYPES.FIXED),
    'r': () => !activeForm && openForm(EVENT_TYPES.RECURRING),
    't': () => !activeForm && openForm(EVENT_TYPES.FLOATING),
    'b': () => !activeForm && openForm('reschedule'),
    's': () => !activeForm && setShowSettings(true),
    'ctrl+k': () => !activeForm && setShowSearch(true),
    'ctrl+z': () => !activeForm && handleUndo(),
    escape: () => {
      if (pendingDelete) {
        if (!deletingEvent) setPendingDelete(null);
      } else if (contextMenu.visible) setContextMenu({ visible: false, x: 0, y: 0, event: null });
      else if (showTemplates) setShowTemplates(false);
      else if (statistics) {
        setStatistics(null);
        setWeekOffset(0);
      } else if (showSettings) setShowSettings(false);
      else if (guideOpen) setGuideOpen(false);
      else if (showSearch) setShowSearch(false);
      else if (editingEvent) resetForm();
      else if (activeForm) resetForm();
      else if (showPlanning) setShowPlanning(false);
    }
  }, !isSubmitting);

  // ===== Local State =====
  const [statistics, setStatistics] = useState(null);
  const [weekOffset, setWeekOffset] = useState(0);
  const [showSettings, setShowSettings] = useState(false);
  const [guideOpen, setGuideOpen] = useState(false);
  const [showSearch, setShowSearch] = useState(false);
  const [showTemplates, setShowTemplates] = useState(false);
  const [showPlanning, setShowPlanning] = useState(
    () => window.matchMedia('(min-width: 901px)').matches,
  );
  const [planPreview, setPlanPreview] = useState(null);
  const [contextMenu, setContextMenu] = useState({
    visible: false,
    x: 0,
    y: 0,
    event: null
  });
  const [pendingDelete, setPendingDelete] = useState(null);
  const [deletingEvent, setDeletingEvent] = useState(false);
  const initialView = window.matchMedia('(max-width: 640px)').matches
    ? 'timeGridDay'
    : 'timeGridWeek';
  const [currentView, setCurrentView] = useState(initialView);
  const [currentTitle, setCurrentTitle] = useState('');

  const calendarRef = useRef(null);
  const handlePreviewChange = useCallback(preview => {
    setPlanPreview(preview);
  }, []);

  // ===== Effects =====
  useEffect(() => {
    fetchEvents();
  }, [fetchEvents]);

  useEffect(() => {
    void checkUndoAvailable();
  }, [events, checkUndoAvailable]);

  useEffect(() => {
    const planningRailBreakpoint = window.matchMedia('(min-width: 901px)');
    const syncPlanningRail = event => setShowPlanning(event.matches);
    planningRailBreakpoint.addEventListener('change', syncPlanningRail);
    return () => planningRailBreakpoint.removeEventListener('change', syncPlanningRail);
  }, []);

  useEffect(() => {
    // Close context menu when clicking outside
    const handleClickOutside = (event) => {
      if (contextMenu.visible) {
        const menuElement = document.querySelector('.context-menu');
        if (menuElement && !menuElement.contains(event.target)) {
          setContextMenu({ visible: false, x: 0, y: 0, event: null });
        }
      }
    };

    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, [contextMenu.visible]);

  // ===== Event Handlers =====
  const handleViewChange = (viewInfo) => {
    const viewType = viewInfo.view.type;
    setCurrentView(viewType);

    if (viewType === 'timeGridWeek') {
      const start = viewInfo.start;
      const end = new Date(viewInfo.end.getTime() - 1);
      const dayAndMonth = date => new Intl.DateTimeFormat(undefined, {
        month: 'short',
        day: 'numeric',
      }).format(date);
      const sameMonth = start.getMonth() === end.getMonth();
      const sameYear = start.getFullYear() === end.getFullYear();
      if (sameYear) {
        const range = sameMonth
          ? `${new Intl.DateTimeFormat(undefined, { month: 'short' }).format(start)} ${start.getDate()} – ${end.getDate()}`
          : `${dayAndMonth(start)} – ${dayAndMonth(end)}`;
        setCurrentTitle(`${range}, ${end.getFullYear()}`);
      } else {
        setCurrentTitle(`${dayAndMonth(start)}, ${start.getFullYear()} – ${dayAndMonth(end)}, ${end.getFullYear()}`);
      }
    } else if (viewType === 'timeGridDay') {
      setCurrentTitle(new Intl.DateTimeFormat(undefined, {
        weekday: 'short',
        month: 'short',
        day: 'numeric',
        year: 'numeric',
      }).format(viewInfo.start));
    } else {
      setCurrentTitle(viewInfo.view.title);
    }
  };

  const changeCalendarView = (view) => {
    calendarRef.current?.getApi().changeView(view);
  };

  const handleEventDrop = async (dropInfo) => {
    const { event } = dropInfo;
    
    // Check if event is locked
    if (event.extendedProps.locked) {
      toast.error('This event is locked and cannot be moved');
      dropInfo.revert();
      return;
    }

    // Calculate new start and end times
    const newStart = event.start;
    const newEnd = event.end || new Date(newStart.getTime() + 60 * 60 * 1000); // Default 1 hour if no end

    // Check for conflicts with other events (excluding the current event)
    const hasConflict = events.some(existingEvent => {
      if (String(existingEvent.id) === String(event.id)) return false; // Skip self
      
      const existingStart = new Date(existingEvent.start);
      const existingEnd = new Date(existingEvent.end || existingStart.getTime() + 60 * 60 * 1000);
      
      return (
        (newStart >= existingStart && newStart < existingEnd) ||
        (newEnd > existingStart && newEnd <= existingEnd) ||
        (newStart <= existingStart && newEnd >= existingEnd)
      );
    });

    if (hasConflict) {
      toast.error('Cannot move event: conflicts with existing event');
      dropInfo.revert();
      return;
    }

    // Update event via API
    try {
      const response = await axios.put(`${API_BASE_URL}/events/${event.id}`, {
        title: event.title,
        start: newStart.toISOString(),
        end: newEnd.toISOString(),
        category: event.extendedProps.category,
        priority: event.extendedProps.priority,
        notes: event.extendedProps.notes || '',
        locked: event.extendedProps.locked || false
      });

      if (response.data.success) {
        toast.success('Event rescheduled successfully');
        await fetchEvents(); // Refresh events
      } else {
        toast.error(response.data.message || 'Failed to reschedule event');
        dropInfo.revert();
      }
    } catch (error) {
      console.error('Error rescheduling event:', error);
      toast.error('Failed to reschedule event');
      dropInfo.revert();
    }
  };

  const handleEventClick = (clickInfo) => {
    if (clickInfo.event.extendedProps.isProposal) return;
    clickInfo.jsEvent.preventDefault();
    clickInfo.jsEvent.stopPropagation();
    
    const rect = clickInfo.el.getBoundingClientRect();
    setContextMenu({
      visible: true,
      x: rect.left,
      y: rect.bottom + 5,
      event: {
        id: clickInfo.event.id,
        title: clickInfo.event.title,
        locked: clickInfo.event.extendedProps.locked || false,
        extendedProps: {
          type: clickInfo.event.extendedProps.type
        }
      }
    });
  };

  const handleEditEvent = async () => {
    try {
      await loadEventForEdit(contextMenu.event.id);
      setContextMenu({ visible: false, x: 0, y: 0, event: null });
    } catch (error) {
      console.error("Error loading event for edit:", error);
      toast.error('Failed to load event data');
    }
  };

  const handleLockToggle = async () => {
    const result = await toggleLock(contextMenu.event.id);
    if (result.success) {
      toast.success(result.message);
      setContextMenu({ visible: false, x: 0, y: 0, event: null });
    } else {
      toast.error(`❌ ${result.message}`);
    }
  };

  const handleDelete = async (mode = 'default') => {
    const event = contextMenu.event;
    const isRecurring = event.extendedProps?.type === 'recurring_instance';

    if (isRecurring && mode === 'default') {
      return;
    }

    setPendingDelete({ event, mode });
    setContextMenu({ visible: false, x: 0, y: 0, event: null });
  };

  const confirmDelete = async () => {
    if (!pendingDelete || deletingEvent) return;

    setDeletingEvent(true);
    try {
      const result = await deleteEvent(pendingDelete.event.id, pendingDelete.mode);
      if (result.success) {
        toast.success(result.message);
        setPendingDelete(null);
      } else {
        toast.error(result.message);
      }
    } finally {
      setDeletingEvent(false);
    }
  };

  const handleCloseMenu = () => {
    setContextMenu({ visible: false, x: 0, y: 0, event: null });
  };

  const fetchStatistics = async (offset = 0) => {
    try {
      const response = await axios.get(`${API_BASE_URL}/statistics?week_offset=${offset}`);
      setStatistics(response.data);
      setWeekOffset(offset);
    } catch (error) {
      console.error("Error fetching statistics:", error);
      toast.error('Could not load insights');
    }
  };

  const handleWeekNavigation = (direction) => {
    const newOffset = weekOffset + direction;
    setWeekOffset(newOffset);
    fetchStatistics(newOffset);
  };

  const handleSavePreferences = async () => {
    const result = await savePreferences();
    if (result.success) {
      toast.success(result.message);
      setShowSettings(false);
    } else {
      toast.error(result.message);
    }
  };

  const runMoreAction = action => (event) => {
    const menu = event.currentTarget.closest('details');
    if (menu) menu.open = false;
    action();
  };

  // ===== Memoized Values =====
  const modifiedEvents = useMemo(() => events.map(event => {
    const isMultiDayMonthEvent = currentView === 'dayGridMonth'
      && event.end
      && new Date(event.start).toDateString() !== new Date(event.end).toDateString();
    const type = event.type || 'event';
    const className = type === 'floating'
      ? 'event-flexible'
      : type === 'recurring' || type === 'recurring_instance'
        ? 'event-recurring'
        : 'event-fixed';
    const colorTokens = type === 'floating'
      ? { background: 'event-flexible', border: 'cobalt' }
      : type === 'recurring' || type === 'recurring_instance'
        ? { background: 'event-recurring', border: 'jade' }
        : { background: 'event-fixed', border: 'coral' };

    return {
      ...event,
      ...(isMultiDayMonthEvent && {
        end: new Date(new Date(event.start).setHours(23, 59, 59, 999)).toISOString(),
      }),
      backgroundColor: `var(--${colorTokens.background})`,
      borderColor: `var(--${colorTokens.border})`,
      textColor: 'var(--event-ink)',
      classNames: [className, event.locked && 'event-locked'].filter(Boolean),
    };
  }), [events, currentView]);

  const proposedEvents = useMemo(() => (planPreview?.moves || []).map(move => ({
    id: `proposal-${move.id}`,
    title: move.title,
    start: move.new_start,
    end: move.new_end,
    editable: false,
    backgroundColor: 'var(--cobalt-soft)',
    borderColor: 'var(--cobalt)',
    textColor: 'var(--ink-soft)',
    classNames: ['event-proposed'],
    extendedProps: {
      isProposal: true,
      reason: move.reason,
    },
  })), [planPreview]);

  const calendarEvents = useMemo(
    () => [...modifiedEvents, ...proposedEvents],
    [modifiedEvents, proposedEvents],
  );

  const taskCount = events.filter(event => event.type === 'floating').length;

  // ===== Render Form Based on Active Type =====
  const renderForm = () => {
    if (!activeForm) return null;

    const formProps = {
      formData,
      handleInputChange,
      handleSubmit,
      onCancel: resetForm,
      isSubmitting
    };

    switch (activeForm) {
      case 'reschedule':
        return <RescheduleForm {...formProps} />;
      case EVENT_TYPES.FIXED:
        return (
          <FixedEventForm
            {...formProps}
            editingEvent={editingEvent}
            validationResult={validationResult}
            validating={validating}
          />
        );
      case EVENT_TYPES.RECURRING:
        return (
          <RecurringEventForm
            {...formProps}
            durationUnit={durationUnit}
            setDurationUnit={setDurationUnit}
            preferredTimeEnabled={preferredTimeEnabled}
            setPreferredTimeEnabled={setPreferredTimeEnabled}
            preferredTimeStart={preferredTimeStart}
            setPreferredTimeStart={setPreferredTimeStart}
            preferredTimeEnd={preferredTimeEnd}
            setPreferredTimeEnd={setPreferredTimeEnd}
            validationResult={validationResult}
            validating={validating}
          />
        );
      case EVENT_TYPES.FLOATING:
        return (
          <FloatingEventForm
            {...formProps}
            durationUnit={durationUnit}
            setDurationUnit={setDurationUnit}
            preferredTimeEnabled={preferredTimeEnabled}
            setPreferredTimeEnabled={setPreferredTimeEnabled}
            preferredTimeStart={preferredTimeStart}
            setPreferredTimeStart={setPreferredTimeStart}
            preferredTimeEnd={preferredTimeEnd}
            setPreferredTimeEnd={setPreferredTimeEnd}
            validationResult={validationResult}
            validating={validating}
          />
        );
      default:
        return null;
    }
  };

  // ===== Render =====
  return (
    <div className="tempora-workspace">
      {/* Context Menu */}
      <EventContextMenu
        contextMenu={contextMenu}
        onEdit={handleEditEvent}
        onLock={handleLockToggle}
        onDelete={handleDelete}
        onClose={handleCloseMenu}
      />
      {pendingDelete && (
        <ConfirmDialog
          title="Delete event?"
          message={
            pendingDelete.mode === 'this_instance'
              ? `Delete only this occurrence of "${pendingDelete.event.title}"?`
              : pendingDelete.mode === 'all_future'
                ? `Delete this occurrence and future occurrences of "${pendingDelete.event.title}"?`
                : `Delete "${pendingDelete.event.title}"?`
          }
          onConfirm={confirmDelete}
          onCancel={() => {
            if (!deletingEvent) setPendingDelete(null);
          }}
          busy={deletingEvent}
        />
      )}

      {/* Edit Event Modal */}
      {editingEvent && (
        <EditEventModal
          editingEvent={editingEvent}
          formData={formData}
          handleInputChange={handleInputChange}
          handleSubmit={handleSubmit}
          onCancel={resetForm}
          priorityOptions={PRIORITY_OPTIONS}
          categoryOptions={CATEGORY_OPTIONS}
          onEventsChange={fetchEvents}
        />
      )}

      {/* Settings Modal */}
      <SettingsModal
        isOpen={showSettings}
        preferences={preferences}
        theme={theme}
        onThemeChange={onThemeChange}
        onPreferenceChange={updatePreference}
        onSave={handleSavePreferences}
        onClose={() => setShowSettings(false)}
      />

      {/* Event Search */}
      {showSearch && (
        <EventSearch
          onSelectEvent={event => {
            calendarRef.current?.getApi().gotoDate(event.start);
            setShowSearch(false);
          }}
          onClose={() => {
            setShowSearch(false);
          }}
        />
      )}

      {/* Analytics Dashboard */}
      {statistics && (
        <Suspense fallback={null}>
          <Analytics
            statistics={statistics}
            theme={theme}
            onClose={() => {
              setStatistics(null);
              setWeekOffset(0);
            }}
            onWeekChange={handleWeekNavigation}
            weekOffset={weekOffset}
          />
        </Suspense>
      )}

      {activeForm && (
        <div
          className="event-form-overlay"
          onMouseDown={event => {
            if (event.target === event.currentTarget) resetForm();
          }}
        >
          {renderForm()}
        </div>
      )}

      {/* Calendar workspace */}
      <header className="workspace-header">
        <a className="brand" href="/" aria-label="Tempora weekly planner">
          <svg className="brand-mark" viewBox="0 0 34 34" aria-hidden="true">
            <rect x="1" y="1" width="32" height="32" rx="10" fill="currentColor" />
            <path d="M10 11h14M10 16.5h9M10 22h7" stroke="#fbfcf8" strokeWidth="2" strokeLinecap="round" />
            <circle cx="23" cy="22" r="2" fill="#e3b94c" />
          </svg>
          <span>Tempora</span>
        </a>

        <div className="header-divider" aria-hidden="true" />

        <div className="period-controls">
          <div className="date-navigation" aria-label="Calendar date navigation">
            <button type="button" onClick={() => calendarRef.current?.getApi().prev()} aria-label="Previous period">
              <ChevronIcon direction="left" />
            </button>
            <button type="button" className="today-button" onClick={() => calendarRef.current?.getApi().today()}>
              Today
            </button>
            <button type="button" onClick={() => calendarRef.current?.getApi().next()} aria-label="Next period">
              <ChevronIcon />
            </button>
          </div>
          <h1 className="calendar-title">{currentTitle || 'This week'}</h1>
        </div>

        <div className="header-actions">
          <button
            type="button"
            className={`planning-toggle${showPlanning ? ' is-active' : ''}`}
            aria-expanded={showPlanning}
            onClick={() => setShowPlanning(!showPlanning)}
          >
            Tasks{taskCount > 0 && <span className="task-count-badge">{taskCount}</span>}
          </button>

          <div className="view-switch" role="tablist" aria-label="Calendar view">
            {[
              ['timeGridDay', 'Day'],
              ['timeGridWeek', 'Week'],
              ['dayGridMonth', 'Month'],
            ].map(([view, label]) => (
              <button
                key={view}
                type="button"
                role="tab"
                aria-selected={currentView === view}
                onClick={() => changeCalendarView(view)}
              >
                {label}
              </button>
            ))}
          </div>

          <details className="action-menu new-menu">
            <summary className="new-button">
              <svg viewBox="0 0 16 16" aria-hidden="true">
                <path d="M8 3v10M3 8h10" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
              </svg>
              New
            </summary>
            <div className="menu-popover">
              <button type="button" onClick={runMoreAction(() => openForm(EVENT_TYPES.FLOATING))}>
                <strong>Task</strong>
                <span>Flexible work to place</span>
              </button>
              <button type="button" onClick={runMoreAction(() => openForm(EVENT_TYPES.FIXED))}>
                <strong>Event</strong>
                <span>A commitment at a set time</span>
              </button>
              <button type="button" onClick={runMoreAction(() => openForm(EVENT_TYPES.RECURRING))}>
                <strong>Repeating event</strong>
                <span>A routine that stays in place</span>
              </button>
            </div>
          </details>

          <details className="action-menu utility-menu">
            <summary aria-label="More actions" title="More actions">
              <svg viewBox="0 0 16 16" aria-hidden="true">
                <circle cx="3" cy="8" r="1.2" fill="currentColor" />
                <circle cx="8" cy="8" r="1.2" fill="currentColor" />
                <circle cx="13" cy="8" r="1.2" fill="currentColor" />
              </svg>
            </summary>
            <div className="menu-popover">
              <button type="button" onClick={runMoreAction(() => setShowSearch(true))}>Search <kbd>Ctrl K</kbd></button>
              <button type="button" onClick={runMoreAction(handleUndo)} disabled={!canUndo || isUndoing}>
                Undo last change <kbd>Ctrl Z</kbd>
              </button>
              <div className="menu-divider" />
              <button type="button" onClick={runMoreAction(() => setShowSettings(true))}>Preferences</button>
              <button type="button" onClick={runMoreAction(() => setShowTemplates(true))}>Templates</button>
              <button type="button" onClick={runMoreAction(() => fetchStatistics(0))}>Insights</button>
              <button type="button" onClick={runMoreAction(() => setGuideOpen(true))}>Guide</button>
            </div>
          </details>
        </div>
      </header>

      <div className={`workspace-grid${showPlanning ? ' planning-open' : ''}`}>
        <aside className="app-sidebar" aria-label="Primary navigation">
          <nav className="primary-nav">
            <button type="button" className="is-active" aria-current="page">
              <span className="nav-icon" aria-hidden="true">W</span>
              <span>Calendar</span>
            </button>
            <button type="button" aria-expanded={showPlanning} onClick={() => setShowPlanning(!showPlanning)}>
              <span className="nav-icon" aria-hidden="true">T</span>
              <span>Tasks</span>
              {taskCount > 0 && <span className="nav-count">{taskCount}</span>}
            </button>
          </nav>
          <div className="sidebar-utilities">
            <button type="button" onClick={() => setShowSettings(true)}>Preferences</button>
            <button type="button" onClick={() => setGuideOpen(true)}>Guide</button>
          </div>
        </aside>
        <main className="calendar-stage" aria-label="Calendar workspace" aria-busy={eventsLoading}>
          <div className="calendar-status">
            {eventsLoading && <span role="status">Updating your week</span>}
          </div>
          {(eventsError || preferencesError) && (
            <div className="calendar-error" role="alert">
              {eventsError && <span>Events could not be loaded.</span>}
              {preferencesError && <span>Preferences could not be loaded.</span>}
              <button type="button" onClick={() => {
                fetchEvents();
              }}>Retry</button>
            </div>
          )}

          <div className="calendar-canvas">
            <FullCalendar
              ref={calendarRef}
              plugins={[dayGridPlugin, timeGridPlugin, interactionPlugin, monarchTheme]}
              className="tempora-calendar"
              colorScheme={theme}
              initialView={initialView}
              firstDay={1}
              allDaySlot={false}
              headerToolbar={false}
              scrollTime="07:00:00"
              slotMinTime="07:00:00"
              slotMaxTime="21:00:00"
              slotDuration="00:30:00"
              nowIndicator={true}
              events={calendarEvents}
              datesSet={handleViewChange}
              eventDidMount={({ event, el }) => {
                if (event.extendedProps.isProposal) {
                  el.setAttribute('title', `${event.title} — proposed placement. ${event.extendedProps.reason}`);
                  return;
                }
                const kind = event.extendedProps.type === 'floating'
                  ? 'Flexible task'
                  : event.extendedProps.type === 'recurring' || event.extendedProps.type === 'recurring_instance'
                    ? 'Repeating commitment'
                    : 'Fixed commitment';
                el.setAttribute('title', `${event.title} — ${kind}${event.extendedProps.locked ? ', locked' : ''}`);
              }}
              eventContent={({ event, timeText }) => (
                <div className={`event-copy${event.extendedProps.isProposal ? ' is-proposal' : ''}`}>
                  {event.extendedProps.isProposal && <span className="event-kind">Suggested placement</span>}
                  <span className="event-clock">{timeText}</span>
                  <strong className="event-name">{event.title}</strong>
                  {event.extendedProps.locked && <span className="event-lock">Locked</span>}
                </div>
              )}
              editable={true}
              selectable={true}
              height="100%"
              eventClick={handleEventClick}
              eventDrop={handleEventDrop}
              eventTimeFormat={TIME_FORMAT}
              eventOverlap={false}
              slotEventOverlap={false}
            />
          </div>
        </main>

        {showPlanning && (
          <button type="button" className="task-lane-scrim" onClick={() => setShowPlanning(false)} aria-label="Close tasks" />
        )}
        <PlanningPanel
          events={events}
          open={showPlanning}
          onClose={() => setShowPlanning(false)}
          onRefresh={fetchEvents}
          onPreviewChange={handlePreviewChange}
        />
      </div>

      {/* User Guide Modal */}
      <GuideModal 
        isOpen={guideOpen}
        onClose={() => setGuideOpen(false)}
        guideType="general"
      />

      {/* Template Library */}
      {showTemplates && (
        <TemplateLibrary
          isOpen={showTemplates}
          onClose={() => setShowTemplates(false)}
          onSelectTemplate={(templateData) => {
            // Pre-fill form data with template
            handleInputChange({ target: { name: 'title', value: templateData.title } });
            handleInputChange({ target: { name: 'priority', value: templateData.priority } });
            handleInputChange({ target: { name: 'category', value: templateData.category } });
            handleInputChange({ target: { name: 'duration', value: templateData.duration } });
            handleInputChange({ target: { name: 'notes', value: templateData.notes } });
            // Open fixed event form to complete the event creation
            openForm(EVENT_TYPES.FIXED);
            toast.success('Template loaded! Complete the event details.');
          }}
        />
      )}

    </div>
  );
};

export default Calendar;
