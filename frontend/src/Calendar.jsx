import React, { useState, useEffect, useRef, useMemo } from "react";
import FullCalendar from "@fullcalendar/react";
import "@fullcalendar/react/skeleton.css";
import dayGridPlugin from "@fullcalendar/react/daygrid";
import timeGridPlugin from "@fullcalendar/react/timegrid";
import interactionPlugin from "@fullcalendar/react/interaction";
import monarchTheme from "@fullcalendar/react/themes/monarch";
import "@fullcalendar/react/themes/monarch/theme.css";
import "@fullcalendar/react/themes/monarch/palettes/purple.css";
import axios from "axios";
import toast from 'react-hot-toast';
import { Chart as ChartJS, ArcElement, BarElement, Tooltip, Legend } from 'chart.js';

// Styles
import './Calendar.css';

// Custom Hooks
import { useEvents } from './hooks/useEvents';
import { usePreferences } from './hooks/usePreferences';
import { useEventForm } from './hooks/useEventForm';
import { useKeyboardShortcuts } from './hooks/useKeyboardShortcuts';
import { useUndo } from './hooks/useUndo';

// Components
import Analytics from './components/Analytics';
import GuideModal from './components/GuideModal';
import TemplateLibrary from './components/TemplateLibrary';
import EventContextMenu from './components/EventContextMenu';
import EditEventModal from './components/EditEventModal';
import SettingsModal from './components/SettingsModal';
import EventSearch from './components/EventSearch';
import PlanningPanel from './components/PlanningPanel';
import FixedEventForm from './components/EventForms/FixedEventForm';
import RecurringEventForm from './components/EventForms/RecurringEventForm';
import FloatingEventForm from './components/EventForms/FloatingEventForm';
import RescheduleForm from './components/EventForms/RescheduleForm';

// Utils
import { EVENT_TYPES, PRIORITY_OPTIONS, CATEGORY_OPTIONS, TIME_FORMAT, API_BASE_URL } from './utils/constants';

ChartJS.register(ArcElement, BarElement, Tooltip, Legend);

const Calendar = () => {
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

  const { canUndo, isUndoing, performUndo } = useUndo(() => {
    fetchEvents(); // Refresh events after undo
  });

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
    'Escape': () => {
      if (activeForm) resetForm();
      else if (showSearch) setShowSearch(false);
      else if (guideOpen) setGuideOpen(false);
      else if (showSettings) setShowSettings(false);
    }
  }, !isSubmitting); // Disable shortcuts during form submission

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
  const [contextMenu, setContextMenu] = useState({
    visible: false,
    x: 0,
    y: 0,
    event: null
  });
  const initialView = window.matchMedia('(max-width: 640px)').matches
    ? 'timeGridDay'
    : 'timeGridWeek';
  const [currentView, setCurrentView] = useState(initialView);
  const [currentTitle, setCurrentTitle] = useState('');

  const calendarRef = useRef(null);

  // ===== Effects =====
  useEffect(() => {
    fetchEvents();
  }, [fetchEvents]);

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
    setCurrentView(viewInfo.view.type);
    setCurrentTitle(viewInfo.view.title);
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
      if (existingEvent.id === event.id) return false; // Skip self
      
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
      return; // Handled by context menu showing delete options
    }
    
    let confirmMessage = '';
    if (mode === 'this_instance') {
      confirmMessage = `Delete only this instance of '${event.title}'?`;
    } else if (mode === 'all_future') {
      confirmMessage = `Delete this instance and all future instances of '${event.title}'?`;
    } else {
      confirmMessage = `Are you sure you want to delete '${event.title}'?`;
    }
    
    if (window.confirm(confirmMessage)) {
      const result = await deleteEvent(event.id, mode);
      if (result.success) {
        toast.success(result.message);
        setContextMenu({ visible: false, x: 0, y: 0, event: null });
      } else {
        toast.error(`❌ ${result.message}`);
      }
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
    const color = type === 'floating'
      ? '#9274d1'
      : type === 'recurring' || type === 'recurring_instance'
        ? '#5da78c'
        : '#7282a8';

    return {
      ...event,
      ...(isMultiDayMonthEvent && {
        end: new Date(new Date(event.start).setHours(23, 59, 59, 999)).toISOString(),
      }),
      color,
      classNames: [className, event.locked && 'event-locked'].filter(Boolean),
    };
  }), [events, currentView]);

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
    <div className="calendar-container">
      {/* Context Menu */}
      <EventContextMenu
        contextMenu={contextMenu}
        onEdit={handleEditEvent}
        onLock={handleLockToggle}
        onDelete={handleDelete}
        onClose={handleCloseMenu}
      />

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
        onPreferenceChange={updatePreference}
        onSave={handleSavePreferences}
        onClose={() => setShowSettings(false)}
      />

      {/* Event Search */}
      {showSearch && (
        <EventSearch
          onSearchResults={() => {}}
          onClose={() => {
            setShowSearch(false);
          }}
        />
      )}

      {/* Analytics Dashboard */}
      <Analytics 
        statistics={statistics} 
        onClose={() => {
          setStatistics(null);
          setWeekOffset(0);
        }}
        onWeekChange={handleWeekNavigation}
        weekOffset={weekOffset}
      />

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
      <div className="calendar-workspace">
        {showPlanning && (
          <button
            type="button"
            className="task-rail-scrim"
            onClick={() => setShowPlanning(false)}
            aria-label="Close tasks"
          />
        )}
        <PlanningPanel
          events={events}
          open={showPlanning}
          onClose={() => setShowPlanning(false)}
          onRefresh={fetchEvents}
        />
        <main className="calendar-main" aria-label="Calendar workspace" aria-busy={eventsLoading}>
          <div className="calendar-toolbar">
            <div className="toolbar-leading">
              <button
                type="button"
                className="rail-toggle"
                aria-expanded={showPlanning}
                onClick={() => setShowPlanning(!showPlanning)}
              >
                Tasks
              </button>
              <div className="date-navigation" aria-label="Calendar date navigation">
                <button type="button" onClick={() => calendarRef.current?.getApi().prev()} aria-label="Previous period">‹</button>
                <button type="button" className="today-button" onClick={() => calendarRef.current?.getApi().today()}>Today</button>
                <button type="button" onClick={() => calendarRef.current?.getApi().next()} aria-label="Next period">›</button>
              </div>
              <h2 className="calendar-title">{currentTitle || 'This week'}</h2>
            </div>

            <div className="toolbar-trailing">
              {eventsLoading && <span className="calendar-sync" role="status">Updating</span>}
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
              <button type="button" className="toolbar-action" onClick={() => openForm(EVENT_TYPES.FIXED)}>Event</button>
              <button type="button" className="toolbar-action recurring-action" onClick={() => openForm(EVENT_TYPES.RECURRING)}>Repeat</button>
              <button type="button" className="toolbar-action primary-action" onClick={() => openForm(EVENT_TYPES.FLOATING)}>Task</button>
              <button type="button" className="toolbar-action plan-action" onClick={() => setShowPlanning(true)}>Plan</button>
              <button type="button" className="toolbar-action utility-action" onClick={() => setShowSearch(true)} title="Search (Ctrl+K)">Search</button>
              <button
                type="button"
                className="toolbar-action utility-action"
                onClick={handleUndo}
                disabled={!canUndo || isUndoing}
                title={canUndo ? 'Undo last action (Ctrl+Z)' : 'No action to undo'}
              >
                Undo
              </button>
              <button type="button" className="toolbar-action utility-action settings-action" onClick={() => setShowSettings(true)}>Settings</button>
              <details className="more-menu">
                <summary className="toolbar-action">More</summary>
                <div className="more-menu-items">
                  <button type="button" onClick={runMoreAction(() => setShowTemplates(true))}>Templates</button>
                  <button type="button" onClick={runMoreAction(() => fetchStatistics(0))}>Insights</button>
                  <button type="button" onClick={runMoreAction(() => setGuideOpen(true))}>Guide</button>
                  <button type="button" className="mobile-menu-action" onClick={runMoreAction(() => openForm(EVENT_TYPES.RECURRING))}>Repeat</button>
                  <button type="button" className="mobile-menu-action" onClick={runMoreAction(() => setShowSearch(true))}>Search</button>
                  <button type="button" className="mobile-menu-action" onClick={runMoreAction(handleUndo)} disabled={!canUndo || isUndoing}>Undo</button>
                  <button type="button" className="mobile-menu-action settings-menu-action" onClick={runMoreAction(() => setShowSettings(true))}>Settings</button>
                </div>
              </details>
            </div>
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

          <div className="calendar">
            <FullCalendar
              ref={calendarRef}
              plugins={[dayGridPlugin, timeGridPlugin, interactionPlugin, monarchTheme]}
              initialView={initialView}
              firstDay={1}
              allDaySlot={false}
              headerToolbar={false}
              scrollTime="07:00:00"
              slotMinTime="07:00:00"
              slotMaxTime="21:00:00"
              slotDuration="00:30:00"
              nowIndicator={true}
              events={modifiedEvents}
              datesSet={handleViewChange}
              eventDidMount={({ event, el }) => {
                const type = event.extendedProps.type;
                const className = type === 'floating'
                  ? 'event-flexible'
                  : type === 'recurring' || type === 'recurring_instance'
                    ? 'event-recurring'
                    : 'event-fixed';
                el.classList.add(className);
                if (event.extendedProps.locked) el.classList.add('event-locked');
              }}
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
