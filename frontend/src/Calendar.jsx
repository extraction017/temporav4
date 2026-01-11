import React, { useState, useEffect, useRef, useMemo } from "react";
import FullCalendar from "@fullcalendar/react";
import dayGridPlugin from "@fullcalendar/daygrid";
import timeGridPlugin from "@fullcalendar/timegrid";
import interactionPlugin from "@fullcalendar/interaction";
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
import HealthScore from './components/HealthScore';
import ProductivityScore from './components/ProductivityScore';
import GuideModal from './components/GuideModal';
import TemplateLibrary from './components/TemplateLibrary';
import EventContextMenu from './components/EventContextMenu';
import EditEventModal from './components/EditEventModal';
import SettingsModal from './components/SettingsModal';
import LoadingSpinner from './components/LoadingSpinner';
import EventSearch from './components/EventSearch';
import TestDataGenerator from './components/TestDataGenerator';
import FixedEventForm from './components/EventForms/FixedEventForm';
import RecurringEventForm from './components/EventForms/RecurringEventForm';
import FloatingEventForm from './components/EventForms/FloatingEventForm';
import RescheduleForm from './components/EventForms/RescheduleForm';

// Utils
import { EVENT_TYPES, PRIORITY_OPTIONS, CATEGORY_OPTIONS, TIME_FORMAT, API_BASE_URL } from './utils/constants';
import { getEventColor } from './utils/eventHelpers';

ChartJS.register(ArcElement, BarElement, Tooltip, Legend);

const Calendar = () => {
  // ===== Custom Hooks =====
  const { 
    events, 
    loading: eventsLoading,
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
    loading: preferencesLoading,
    savePreferences,
    updatePreference
  } = usePreferences();

  const { canUndo, isUndoing, performUndo, trackOperation } = useUndo(() => {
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
      else if (showStatistics) setShowStatistics(false);
      else if (healthScoreOpen) setHealthScoreOpen(false);
      else if (productivityScoreOpen) setProductivityScoreOpen(false);
      else if (guideOpen) setGuideOpen(false);
      else if (showSettings) setShowSettings(false);
    }
  }, !isSubmitting); // Disable shortcuts during form submission

  // ===== Local State =====
  const [statistics, setStatistics] = useState(null);
  const [healthScoreOpen, setHealthScoreOpen] = useState(false);
  const [productivityScoreOpen, setProductivityScoreOpen] = useState(false);
  const [weekOffset, setWeekOffset] = useState(0);
  const [showSettings, setShowSettings] = useState(false);
  const [guideOpen, setGuideOpen] = useState(false);
  const [showSearch, setShowSearch] = useState(false);
  const [showTemplates, setShowTemplates] = useState(false);
  const [filteredEvents, setFilteredEvents] = useState([]);
  const [contextMenu, setContextMenu] = useState({
    visible: false,
    x: 0,
    y: 0,
    event: null
  });
  const [currentView, setCurrentView] = useState('timeGridWeek');

  const calendarRef = useRef(null);

  // ===== Effects =====
  useEffect(() => {
    fetchEvents();
  }, [fetchEvents]);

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

  // ===== Memoized Values =====
  const modifiedEvents = useMemo(() => {
    if (currentView !== 'dayGridMonth') {
      return events.map(event => ({
        ...event,
        color: getEventColor(event)
      }));
    }

    return events.map(event => {
      const startDate = new Date(event.start);
      const endDate = event.end ? new Date(event.end) : null;
      
      if (endDate && startDate.toDateString() !== endDate.toDateString()) {
        const sameDay = new Date(startDate);
        sameDay.setHours(23, 59, 59);
        
        return {
          ...event,
          end: sameDay.toISOString(),
          color: getEventColor(event)
        };
      }
      
      return {
        ...event,
        color: getEventColor(event)
      };
    });
  }, [events, currentView]);

  const renderEventContent = (eventInfo) => {
    return (
      <div className="fc-event-dot-container">
        <div 
          className="fc-event-dot" 
          style={{ backgroundColor: eventInfo.event.backgroundColor || eventInfo.event.color }}
        />
        <div className="fc-event-title">
          {eventInfo.timeText && <span className="fc-event-time">{eventInfo.timeText}</span>}
          <span>{eventInfo.event.title}</span>
        </div>
      </div>
    );
  };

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
  if (eventsLoading || preferencesLoading) {
    return (
      <div className="calendar-container">
        <LoadingSpinner size="large" text="Loading calendar..." />
      </div>
    );
  }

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
          onSearchResults={setFilteredEvents}
          onClose={() => {
            setShowSearch(false);
            setFilteredEvents([]);
          }}
        />
      )}

      {/* Top Controls */}
      <div className="top-controls">
        <div className="event-buttons">
          <button onClick={() => openForm(EVENT_TYPES.FIXED)}>
            📌 Fixed
          </button>
          <button onClick={() => openForm(EVENT_TYPES.RECURRING)}>
            🔄 Recurring
          </button>
          <button onClick={() => openForm(EVENT_TYPES.FLOATING)}>
            ⏱️ Floating
          </button>
        </div>
        
        <div className="utility-buttons">
          <button 
            onClick={handleUndo} 
            className={`utility-button ${canUndo ? '' : 'disabled'}`}
            disabled={!canUndo || isUndoing}
            title={canUndo ? 'Undo last action (Ctrl+Z)' : 'No action to undo'}
          >
            {isUndoing ? '⏳' : '↶'} Undo
          </button>
          <button onClick={() => openForm('reschedule')} className="utility-button">
            ⚖️ Balance
          </button>
          <button onClick={() => setShowTemplates(true)} className="utility-button">
            📚 Templates
          </button>
          <button onClick={() => setShowSearch(true)} className="utility-button">
            🔍 Search
          </button>
          <button onClick={() => fetchStatistics(0)} className="utility-button">
            📊 Analytics
          </button>
          <button onClick={() => setGuideOpen(true)} className="utility-button">
            ❓ Guide
          </button>
          <button onClick={() => setHealthScoreOpen(true)} className="utility-button">
            💚 Health
          </button>
          <button onClick={() => setProductivityScoreOpen(true)} className="utility-button">
            ⚡ Productivity
          </button>
          <button onClick={() => setShowSettings(true)} className="utility-button">
            ⚙️ Settings
          </button>
        </div>
      </div>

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

      {/* Score Modals */}
      <HealthScore 
        isOpen={healthScoreOpen}
        onClose={() => setHealthScoreOpen(false)}
        onEventsChange={fetchEvents}
      />

      <ProductivityScore 
        isOpen={productivityScoreOpen}
        onClose={() => setProductivityScoreOpen(false)}
        onEventsChange={fetchEvents}
      />

      {/* Form Section */}
      {renderForm()}

      {/* Calendar */}
      <div className="calendar">
        <FullCalendar
          ref={calendarRef}
          plugins={[dayGridPlugin, timeGridPlugin, interactionPlugin]}
          initialView="timeGridWeek"
          firstDay={1}
          allDaySlot={false}
          headerToolbar={{
            left: "prev,next today",
            center: "title",
            right: "dayGridMonth,timeGridWeek,timeGridDay",
          }}
          events={modifiedEvents}
          datesSet={handleViewChange}
          viewDidMount={handleViewChange}
          editable={true}
          selectable={true}
          height="100%"
          eventClick={handleEventClick}
          eventDrop={handleEventDrop}
          eventTimeFormat={TIME_FORMAT}
          slotLabelFormat={TIME_FORMAT}
          eventOverlap={false}
          slotEventOverlap={false}
          eventDidMount={(info) => {
            info.el.style.setProperty("width", "100%", "important");
            
            const harness = info.el.closest('.fc-timegrid-event-harness');
            if (harness) {
              harness.style.setProperty("width", "100%", "important");
            }
            
            if (info.event.extendedProps.locked) {
              info.el.style.outline = "2px solid white";
              info.el.style.outlineOffset = "-2px";
            }
            
            const bgColor = info.event.backgroundColor || info.event.color;
            if (bgColor) {
              const lightenColor = (hex, percent) => {
                const num = parseInt(hex.replace('#', ''), 16);
                const r = Math.min(255, ((num >> 16) + Math.floor((255 - (num >> 16)) * percent)));
                const g = Math.min(255, (((num >> 8) & 0x00FF) + Math.floor((255 - ((num >> 8) & 0x00FF)) * percent)));
                const b = Math.min(255, ((num & 0x0000FF) + Math.floor((255 - (num & 0x0000FF)) * percent)));
                return `rgb(${r}, ${g}, ${b})`;
              };
              
              const isMonthView = info.el.classList.contains('fc-daygrid-event');
              
              if (isMonthView) {
                info.el.style.boxShadow = `0 0 8px ${bgColor}60, 0 0 15px ${bgColor}30`;
              } else {
                info.el.style.boxShadow = `0 0 12px ${bgColor}70, 0 0 20px ${bgColor}35`;
              }
              
              const borderColor = lightenColor(bgColor, 0.5);
              const textColor = lightenColor(bgColor, 0.65);
              
              info.el.style.border = `1px solid ${borderColor}`;
              
              const titleEl = info.el.querySelector('.fc-event-title');
              if (titleEl) {
                titleEl.style.color = textColor;
                titleEl.style.textShadow = `0 0 8px ${bgColor}`;
              }
              
              const timeEl = info.el.querySelector('.fc-event-time');
              if (timeEl) {
                timeEl.style.color = textColor;
                timeEl.style.textShadow = `0 0 6px ${bgColor}`;
              }
            }
          }}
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

      {/* Test Data Generator (Dev Tool) */}
      <TestDataGenerator />
    </div>
  );
};

export default Calendar;
