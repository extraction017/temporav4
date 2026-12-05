import React, { Suspense, lazy, useState, useEffect, useRef, useMemo } from 'react';
import FullCalendar from "@fullcalendar/react";
import "@fullcalendar/react/skeleton.css";
import dayGridPlugin from "@fullcalendar/react/daygrid";
import timeGridPlugin from "@fullcalendar/react/timegrid";
import listPlugin from "@fullcalendar/react/list";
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
import { useFocusSession, useWorkspace } from './hooks/useWorkspace';

// Components
const Analytics = lazy(() => import('./components/Analytics.jsx'));
const GuideModal = lazy(() => import('./components/GuideModal'));
const TemplateLibrary = lazy(() => import('./components/TemplateLibrary'));
const SettingsModal = lazy(() => import('./components/SettingsModal'));
const BackupDialog = lazy(() => import('./components/BackupDialog'));
const CalendarFilesDialog = lazy(() => import('./components/CalendarFilesDialog'));
const EventSearch = lazy(() => import('./components/EventSearch'));
const FocusDialog = lazy(() => import('./components/FocusDialog'));
const SetupDialog = lazy(() => import('./components/WorkspaceDialogs').then(module => ({ default: module.SetupDialog })));
const ReminderDialog = lazy(() => import('./components/WorkspaceDialogs').then(module => ({ default: module.ReminderDialog })));
const DayReview = lazy(() => import('./components/WorkspaceDialogs').then(module => ({ default: module.DayReview })));
const RuntimeDialog = lazy(() => import('./components/WorkspaceDialogs').then(module => ({ default: module.RuntimeDialog })));
import EventContextMenu from './components/EventContextMenu';
import EditEventModal from './components/EditEventModal';
import ConfirmDialog from './components/ConfirmDialog';
import PlanningPanel from './components/PlanningPanel';
import FixedEventForm from './components/EventForms/FixedEventForm';
import RecurringEventForm from './components/EventForms/RecurringEventForm';
import Dialog from './components/Dialog';
import MiniCalendar from './components/MiniCalendar';
import Icon from './components/Icon';
import { getCurrentDateTime } from './utils/eventHelpers';

// Utils
import { EVENT_TYPES, PRIORITY_OPTIONS, CATEGORY_OPTIONS, TIME_FORMAT, API_BASE_URL, SCHEDULE_TIME_ZONE } from './utils/constants';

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

const calendarViews = [
  ['listDay', 'Agenda'], ['timeGridDay', 'Day'], ['timeGridWeek', 'Week'],
  ['listUpcoming', 'Upcoming'], ['dayGridMonth', 'Month'],
];
const additionalViews = { listUpcoming: { type: 'list', duration: { days: 7 } } };

function AgendaBar({ date, preferences, events, onDate, onTasks, onEdit }) {
  const [now, setNow] = useState(getCurrentDateTime);
  useEffect(() => {
    const timer = window.setInterval(() => setNow(getCurrentDateTime()), 30000);
    return () => window.clearInterval(timer);
  }, []);
  const today = now.slice(0, 10);
  const tomorrow = new Date(`${today}T12:00Z`);
  tomorrow.setUTCDate(tomorrow.getUTCDate() + 1);
  const weekday = (new Date(`${date}T12:00Z`).getUTCDay() + 6) % 7;
  const windows = preferences?.availability?.[weekday];
  const next = date === today ? events
    .filter(event => event.start.slice(0, 10) <= today && event.end.slice(0, 16) > now
      && event.work_outcome !== 'missed' && event.task_status !== 'completed')
    .sort((a, b) => a.start.localeCompare(b.start))[0] : null;
  return <section className="agenda-bar" aria-label="Agenda navigation">
    <div className="agenda-actions">
      <button type="button" className="quiet-button" onClick={() => onDate('listDay', tomorrow.toISOString().slice(0, 10))}>Tomorrow</button>
      <button type="button" className="quiet-button" onClick={() => onDate('listWeek', today)}>This week</button>
      <button type="button" className="quiet-button" onClick={() => onTasks('attention')}>Needs attention</button>
    </div>
    <div className="agenda-availability">
      {date === today && <span>Now <time dateTime={now}>{now.slice(11)}</time></span>}
      {windows && <span>{windows.length ? `Planning hours ${windows.map(window => window.join('–')).join(', ')}` : 'Unavailable for planning'}</span>}
      {next && <button className="quiet-button agenda-next" type="button" onClick={() => onEdit(next)}>
        {next.start.slice(0, 16) <= now ? 'In progress' : `Next at ${next.start.slice(11, 16)}`} · {next.title}
      </button>}
    </div>
  </section>;
}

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
    getEventById
  } = useEvents();

  const {
    preferences,
    error: preferencesError,
    loading: preferencesLoading,
    fetchPreferences,
    discardChanges,
    savePreferences,
    updatePreference
  } = usePreferences();

  const { canUndo, isUndoing, performUndo } = useUndo(fetchEvents, events);
  const { settings, saveSettings, refreshSettings } = useWorkspace(events);
  const focus = useFocusSession();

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
  } = useEventForm(createEvent, updateEvent, getEventById);

  // ===== Keyboard Shortcuts =====
  const handleUndo = () => {
    if (canUndo && !isUndoing) {
      performUndo();
    }
  };



  // ===== Local State =====
  const [statistics, setStatistics] = useState(null);
  const [weekOffset, setWeekOffset] = useState(0);
  const [statsLoading, setStatsLoading] = useState(false);
  const [statsError, setStatsError] = useState('');
  const statsRequest = useRef(null);
  const [showSettings, setShowSettings] = useState(false);
  const [showBackup, setShowBackup] = useState(false);
  const [showCalendarFiles, setShowCalendarFiles] = useState(false);
  const [workspaceDialog, setWorkspaceDialog] = useState(null);
  const [focusTarget, setFocusTarget] = useState(null);
  const [settingUp, setSettingUp] = useState(false);
  const [savingSetup, setSavingSetup] = useState(false);
  const [guideOpen, setGuideOpen] = useState(false);
  const [showSearch, setShowSearch] = useState(false);
  const [showTemplates, setShowTemplates] = useState(false);
  const [pane, setPane] = useState(() => window.matchMedia('(min-width: 1050px)').matches ? 'tasks' : null);
  const [taskScope, setTaskScope] = useState('all');
  const [plan, setPlan] = useState(null);
  const [recoveryIds, setRecoveryIds] = useState(null);
  const proposal = pane === 'plan' && plan?.events === events ? plan.result : null;
  const planPreview = proposal?.alternatives.find(option => option.plan_id === plan.selectedId) || proposal;
  const [navCollapsed, setNavCollapsed] = useState(() => window.matchMedia('(max-width: 760px)').matches);
  const [editingTaskId, setEditingTaskId] = useState(null);
  const [hiddenCategories, setHiddenCategories] = useState([]);
  const [visibleDays, setVisibleDays] = useState(() => ({ date: getCurrentDateTime().slice(0, 10) }));
  const dismissPane = () => { setPlan(null); setPane(null); };
  const showTasks = (scope = 'all') => { setPlan(null); setTaskScope(scope); setPane('tasks'); };
  const showPlan = () => { setPlan(null); setRecoveryIds(null); setPane('plan'); };
  const showRecovery = ids => { setPlan(null); setRecoveryIds(ids); setPane('plan'); setEditingTaskId(null); };
  const toggleTasks = () => pane === 'tasks' ? dismissPane() : showTasks();
  const [contextMenu, setContextMenu] = useState({
    visible: false,
    x: 0,
    y: 0,
    event: null
  });
  const [pendingDelete, setPendingDelete] = useState(null);
  const [deletingEvent, setDeletingEvent] = useState(false);
  const [initialView] = useState(() => window.matchMedia('(max-width: 760px)').matches
    ? 'listDay' : 'timeGridWeek');
  const [currentView, setCurrentView] = useState(initialView);
  const [currentTitle, setCurrentTitle] = useState('');

  const calendarRef = useRef(null);
  const pendingTimeChanges = useRef(new Set());

  useKeyboardShortcuts({
    'f': () => openFixed(),
    'r': () => !activeForm && openForm(EVENT_TYPES.RECURRING),
    't': () => setEditingTaskId('new'),
    'b': () => { if (pane !== 'plan') showPlan(); },
    'g': () => calendarRef.current?.getApi().today(),
    's': () => !activeForm && setShowSettings(true),
    'ctrl+k': () => !activeForm && setShowSearch(true),
    'ctrl+z': () => !activeForm && handleUndo(),
    escape: () => {
      const menu = document.querySelector('.action-menu[open]');
      if (contextMenu.visible) handleCloseMenu();
      else if (menu) {
        menu.open = false;
        menu.querySelector('summary')?.focus();
      } else if (pane) dismissPane();
    }
  }, !isSubmitting && !activeForm && !editingEvent && editingTaskId == null && !pendingDelete && !showSettings &&
    !showBackup && !showCalendarFiles && !showSearch && !showTemplates && !statistics && !guideOpen && !workspaceDialog && !focusTarget);

  // ===== Effects =====
  useEffect(() => {
    void fetchEvents();
  }, [fetchEvents]);

  useEffect(() => {
    const narrow = window.matchMedia('(max-width: 760px)');
    const updateNavigation = event => setNavCollapsed(event.matches);
    narrow.addEventListener('change', updateNavigation);
    return () => narrow.removeEventListener('change', updateNavigation);
  }, []);


  useEffect(() => {
    // Close context menu when clicking outside
    const handleClickOutside = (event) => {
      for (const menu of document.querySelectorAll('.action-menu[open]')) {
        if (!menu.contains(event.target)) menu.open = false;
      }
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
    const date = new Intl.DateTimeFormat('sv-SE', {
      timeZone: SCHEDULE_TIME_ZONE, year: 'numeric', month: '2-digit', day: '2-digit',
    });
    setVisibleDays({
      date: date.format(viewInfo.view.calendar.getDate()), start: date.format(viewInfo.start), end: date.format(viewInfo.end),
    });

    if (['timeGridWeek', 'listWeek', 'listUpcoming'].includes(viewType)) {
      const end = new Date(viewInfo.end.getTime() - 1);
      const formatWeek = new Intl.DateTimeFormat(undefined, {
        timeZone: SCHEDULE_TIME_ZONE,
        month: 'short',
        day: 'numeric',
        year: 'numeric',
      });
      setCurrentTitle(formatWeek.formatRange(viewInfo.start, end));
    } else if (viewType === 'timeGridDay' || viewType === 'listDay') {
      setCurrentTitle(new Intl.DateTimeFormat(undefined, {
        timeZone: SCHEDULE_TIME_ZONE,
        weekday: 'short',
        month: 'short',
        day: 'numeric',
        year: 'numeric',
      }).format(viewInfo.start));
    } else {
      setCurrentTitle(viewInfo.view.title);
    }
  };

  const changeCalendarView = (view, date) => {
    calendarRef.current?.getApi().changeView(view, date || (view === 'listUpcoming' ? getCurrentDateTime().slice(0, 10) : undefined));
  };

  const handleEventTimeChange = async ({ event, oldEvent, revert }) => {
    if (!event.start || !event.end || pendingTimeChanges.current.has(event.id)) {
      revert();
      return;
    }
    pendingTimeChanges.current.add(event.id);
    try {
      const result = await updateEvent(event.id, {
        start: event.start.toISOString(),
        end: event.end.toISOString(),
        expected_start: oldEvent.start.toISOString(),
        expected_end: oldEvent.end.toISOString(),
      });
      if (result.success) {
        toast.success('Event time updated');
      } else {
        revert();
        toast.error(result.message);
      }
    } finally {
      pendingTimeChanges.current.delete(event.id);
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
        taskId: clickInfo.event.extendedProps.task_id,
        extendedProps: {
          type: clickInfo.event.extendedProps.type
        }
      }
    });
  };

  const handleEditEvent = async () => {
    try {
      if (contextMenu.event.taskId) {
        setEditingTaskId(contextMenu.event.taskId);
      } else {
        await loadEventForEdit(contextMenu.event.id);
      }
      setContextMenu({ visible: false, x: 0, y: 0, event: null });
    } catch {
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
    statsRequest.current?.abort();
    const controller = new AbortController();
    statsRequest.current = controller;
    setStatistics(previous => previous || {});
    setWeekOffset(offset);
    setStatsLoading(true);
    setStatsError('');
    try {
      const response = await axios.get(`${API_BASE_URL}/statistics`, {
        params: { week_offset: offset }, signal: controller.signal,
      });
      if (!controller.signal.aborted) setStatistics(response.data);
    } catch {
      if (!controller.signal.aborted) setStatsError('Weekly statistics could not be loaded.');
    } finally {
      if (!controller.signal.aborted) setStatsLoading(false);
    }
  };

  const closeStatistics = () => {
    statsRequest.current?.abort();
    setStatistics(null);
  };

  const handleWeekNavigation = direction => fetchStatistics(weekOffset + direction);

  const handleSavePreferences = async () => {
    const result = await savePreferences();
    if (result.success) {
      if (settingUp) await finishSetup('complete');
      toast.success(result.message);
      setShowSettings(false);
      setSettingUp(false);
      await fetchEvents();
    } else {
      toast.error(result.message);
    }
  };

  const selectPlan = option => {
    setPlan(previous => previous?.result === proposal ? { ...previous, selectedId: option.plan_id } : previous);
    const first = option.moves[0] || option.new_allocations[0];
    if (first) locate(first.new_start);
  };

  const runMoreAction = action => (event) => {
    const menu = event.currentTarget.closest('details');
    if (menu) {
      menu.open = false;
      menu.querySelector('summary')?.focus();
    }
    action();
  };

  // ===== Memoized Values =====
  const modifiedEvents = useMemo(() => {
    const moving = new Set(planPreview?.moves.map(move => move.id) || []);
    const now = getCurrentDateTime();
    return events.filter(event => !hiddenCategories.includes(event.category)).map(event => {
      const type = event.type || 'event';
      const className = type === 'floating'
        ? 'event-flexible'
        : type === 'recurring' || type === 'recurring_instance'
          ? 'event-recurring'
          : 'event-fixed';
      return {
        ...event,
        ...(event.all_day ? { allDay: true, start: event.start.slice(0, 10), end: event.end.slice(0, 10) } : {}),
        editable: !event.all_day && !event.locked && (!event.work_outcome || event.work_outcome === 'planned')
          && (!event.task_status || (event.task_status === 'open' && event.start.slice(0, 16) > now)),
        durationEditable: !event.locked && type !== 'floating',
        interactive: true,
        color: `var(--event-${event.category.toLowerCase()}-surface, var(--event-fixed))`,
        contrastColor: 'var(--event-ink)',
        className: [
          'tempora-event', className, `category-${event.category.toLowerCase()}`,
          event.locked && 'event-locked', moving.has(event.id) && 'previous-placement',
        ].filter(Boolean).join(' '),
      };
    });
  }, [events, hiddenCategories, planPreview]);

  const proposedEvents = useMemo(() => [
    ...(planPreview?.moves || []),
    ...(planPreview?.new_allocations || []),
  ].map(move => ({
    id: move.id == null ? `proposal-task-${move.task_id}-${move.new_start}` : `proposal-event-${move.id}`,
    title: move.title,
    start: move.new_start,
    end: move.new_end,
    editable: false,
    color: 'var(--cobalt-soft)',
    contrastColor: 'var(--ink-soft)',
    interactive: false,
    className: `tempora-event event-proposed ${move.id == null ? 'new-placement' : 'moved-placement'}`,
    extendedProps: {
      isProposal: true,
      moved: move.id != null,
      reason: move.reason,
    },
  })), [planPreview]);

  const calendarEvents = useMemo(
    () => [...modifiedEvents, ...proposedEvents],
    [modifiedEvents, proposedEvents],
  );

  const openFixed = (template = {}) => {
    const now = getCurrentDateTime();
    const day = visibleDays.date;
    const cursor = new Date(`${day > now.slice(0, 10) ? `${day}T09:00` : now}:00Z`);
    cursor.setUTCMinutes(Math.ceil(cursor.getUTCMinutes() / 30) * 30, 0, 0);
    const start = cursor.toISOString().slice(0, 16);
    cursor.setUTCMinutes(cursor.getUTCMinutes() + (template.duration || 60));
    const end = cursor.toISOString().slice(0, 16);
    openForm(EVENT_TYPES.FIXED, { ...template, start, end });
  };

  const locate = value => {
    const calendar = calendarRef.current?.getApi();
    calendar?.gotoDate(value);
    if (value.includes('T')) calendar?.scrollToTime(`${value.slice(11, 16)}:00`);
  };

  const finishSetup = async onboarding => {
    setSavingSetup(true);
    try {
      await saveSettings({ onboarding });
      setWorkspaceDialog(null);
    } catch {
      toast.error('Could not save your setup status. Check that Tempora is running and try again.');
    } finally {
      setSavingSetup(false);
    }
  };
  const showFocus = (target = {}) => {
    setEditingTaskId(null);
    setFocusTarget(target);
    void focus.refresh();
  };
  const showReviewTask = id => {
    setWorkspaceDialog(null);
    closeStatistics();
    setEditingTaskId(id);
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
          />
        );
      default:
        return null;
    }
  };

  // ===== Render =====
  return (
    <div className={`tempora-workspace${navCollapsed ? ' navigation-collapsed' : ''}`}>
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
          title={pendingDelete.event.taskId ? "Remove time block?" : "Delete event?"}
        confirmLabel={pendingDelete.event.taskId ? "Remove time block" : "Delete"}
          message={
            pendingDelete.event.taskId
              ? `“${pendingDelete.event.title}” will return to the inbox.`
              : pendingDelete.mode === 'this_instance'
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

      <Suspense fallback={<p className="calendar-status" role="status">Opening…</p>}>
      {workspaceDialog === 'setup' && <SetupDialog onClose={() => setWorkspaceDialog(null)}
        busy={savingSetup} onSkip={() => finishSetup('skipped')}
        onConfigure={() => { setWorkspaceDialog(null); setSettingUp(true); setShowSettings(true); }} />}
      {workspaceDialog === 'reminders' && <ReminderDialog settings={settings} saveSettings={saveSettings}
        onClose={() => setWorkspaceDialog(null)} />}
      {workspaceDialog === 'runtime' && <RuntimeDialog onClose={() => setWorkspaceDialog(null)} />}
      {workspaceDialog === 'daily' && <DayReview date={visibleDays.date} onClose={() => setWorkspaceDialog(null)}
        onTask={showReviewTask} onEvent={event => {
          setWorkspaceDialog(null);
          locate(event.start);
          if (event.task_id) setEditingTaskId(event.task_id);
          else loadEventForEdit(event.id);
        }} onPlan={() => { setWorkspaceDialog(null); showPlan(); }}
        onRemaining={() => { setWorkspaceDialog(null); showTasks('open'); }} />}
      {focusTarget && <FocusDialog focus={focus} target={focusTarget} onClose={() => setFocusTarget(null)}
        onReport={() => {
          setFocusTarget(null);
          toast.success('Effort recorded');
          void fetchEvents();
        }} onTasks={() => { setFocusTarget(null); showTasks(); }} />}
      {showSettings && <SettingsModal
        isOpen={showSettings}
        preferences={preferences}
        theme={theme}
        onThemeChange={onThemeChange}
        onPreferenceChange={updatePreference}
        onSave={handleSavePreferences}
        busy={preferencesLoading || savingSetup}
        onSetup={() => { discardChanges(); setShowSettings(false); setWorkspaceDialog('setup'); }}
        onClose={() => { discardChanges(); setSettingUp(false); setShowSettings(false); }}
      />}
      {showBackup && <BackupDialog onClose={() => setShowBackup(false)} />}
      {showCalendarFiles && <CalendarFilesDialog initialStart={visibleDays.start} initialEnd={visibleDays.end}
        onClose={() => setShowCalendarFiles(false)} onImport={fetchEvents} />}

      {/* Event Search */}
      {showSearch && (
        <EventSearch
          onSelectTask={id => { setShowSearch(false); setEditingTaskId(id); }}
          onSelectEvent={event => {
            locate(event.start);
            setShowSearch(false);
          }}
          onClose={() => {
            setShowSearch(false);
          }}
        />
      )}
      {guideOpen && <GuideModal isOpen={guideOpen} onClose={() => setGuideOpen(false)} />}
      {showTemplates && (
        <TemplateLibrary
          isOpen={showTemplates}
          onClose={() => setShowTemplates(false)}
          onSelectTemplate={templateData => {
            setShowTemplates(false);
            openFixed(templateData);
          }}
        />
      )}
      </Suspense>

      {/* Analytics Dashboard */}
      {statistics && (
        <Suspense fallback={null}>
          <Analytics
            statistics={statistics}
            onClose={closeStatistics}
            onWeekChange={handleWeekNavigation}
            onRetry={() => fetchStatistics(weekOffset)}
            onTask={showReviewTask}
            loading={statsLoading}
            error={statsError}
          />
        </Suspense>
      )}

      {activeForm && (
        <Dialog title={activeForm === EVENT_TYPES.RECURRING ? 'New repeating event' : 'New event'}
          onClose={() => !isSubmitting && resetForm()}>
          {renderForm()}
        </Dialog>
      )}

      {/* Calendar workspace */}
      <header className="workspace-header">
        <div className="wordmark">
          <button type="button" className="quiet-button square-button nav-toggle" onClick={() => setNavCollapsed(!navCollapsed)}
            aria-label={navCollapsed ? 'Expand navigation' : 'Collapse navigation'} aria-expanded={!navCollapsed}>
            <Icon name="navigation" />
          </button>
          <span className="brand-mark" aria-hidden="true"><i /><i /><i /></span>
          <span>Tempora</span>
        </div>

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
          <button type="button" className="quiet-button header-tasks" aria-expanded={pane === 'tasks'} onClick={toggleTasks}>Tasks</button>
          <div className="view-switch" role="group" aria-label="Calendar view">
            {calendarViews.map(([view, label]) => (
              <button
                key={view}
                type="button"
                aria-pressed={currentView === view}
                onClick={() => changeCalendarView(view)}
              >
                {label}
              </button>
            ))}
          </div>
          <select aria-label="Calendar view" className="mobile-view-switch" value={currentView}
            onChange={event => changeCalendarView(event.target.value)}>
            {currentView === 'listWeek' && <option value="listWeek">Week agenda</option>}
            {calendarViews.map(([view, label]) => <option key={view} value={view}>{label}</option>)}
          </select>

          <button type="button" className="primary-button plan-button" aria-expanded={pane === 'plan'}
            onClick={() => pane === 'plan' ? dismissPane() : showPlan()}>
            <Icon name="plan" /> Plan
          </button>

          <details className="action-menu new-menu" name="workspace-actions">
            <summary className="new-button">
              <svg viewBox="0 0 16 16" aria-hidden="true">
                <path d="M8 3v10M3 8h10" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
              </svg>
              New
            </summary>
            <div className="menu-popover">
              <button type="button" onClick={runMoreAction(() => setEditingTaskId('new'))}>
                <strong>Task</strong>
              </button>
              <button type="button" onClick={runMoreAction(() => openFixed())}>
                <strong>Event</strong>
              </button>
              <button type="button" onClick={runMoreAction(() => openForm(EVENT_TYPES.RECURRING))}>
                <strong>Repeating event</strong>
              </button>
            </div>
          </details>

          <details className="action-menu utility-menu" name="workspace-actions">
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
              <button type="button" onClick={runMoreAction(() => showFocus())}>{focus.session ? 'Current focus session' : 'Focus'}</button>
              <button type="button" onClick={runMoreAction(() => setWorkspaceDialog('daily'))}>Daily review</button>
              <button type="button" disabled={!settings} onClick={runMoreAction(() => setWorkspaceDialog('reminders'))}>Reminders</button>
              <button type="button" onClick={runMoreAction(() => setShowBackup(true))}>Backup and restore</button>
              <button type="button" onClick={runMoreAction(() => setShowCalendarFiles(true))}>Calendar files</button>
              <button type="button" onClick={runMoreAction(() => setShowTemplates(true))}>Templates</button>
              <button type="button" onClick={runMoreAction(() => fetchStatistics(0))}>Weekly statistics</button>
              <button type="button" onClick={runMoreAction(() => setGuideOpen(true))}>Keyboard shortcuts</button>
              {window.temporaRelease && <button type="button" onClick={runMoreAction(() => setWorkspaceDialog('runtime'))}>Application and exit</button>}
            </div>
          </details>
        </div>
      </header>

      <div className={`workspace-grid${pane ? ' planning-open' : ''}${navCollapsed ? ' nav-collapsed' : ''}`}>
        {!navCollapsed && <aside className="app-sidebar" aria-label="Primary navigation">
          <nav className="primary-nav">
            <button type="button" className="is-active" aria-current="page" onClick={() => {
              dismissPane();
              calendarRef.current?.getApi().changeView(initialView);
            }}><Icon name="calendar" /> Calendar</button>
            <button type="button" onClick={toggleTasks} aria-expanded={pane === 'tasks'}><Icon name="tasks" /> Tasks</button>
            <button type="button" onClick={() => fetchStatistics(0)}><Icon name="statistics" /> Statistics</button>
          </nav>
          <MiniCalendar {...visibleDays} view={currentView} onPick={locate} />
          <details className="calendar-filters">
            <summary>Categories</summary>
            {CATEGORY_OPTIONS.map(({ value }) => (
              <label className={`category-${value.toLowerCase()}`} key={value}>
                <input type="checkbox" checked={!hiddenCategories.includes(value)} onChange={() => {
                  setHiddenCategories(previous => previous.includes(value) ? previous.filter(item => item !== value) : [...previous, value]);
                }} />
                {value}
              </label>
            ))}
          </details>
          <div className="sidebar-utilities">
            <button type="button" disabled={!preferences} onClick={() => setShowSettings(true)}><Icon name="preferences" /> Preferences</button>
          </div>
        </aside>}
        <main className="calendar-stage" aria-label="Calendar workspace" aria-busy={eventsLoading}>
          <div className="calendar-status">
            {eventsLoading && <span role="status">Updating your week</span>}
          </div>
          {(eventsError || preferencesError) && (
            <div className="calendar-error" role="alert">
              {eventsError && <span>{eventsError}</span>}
              {preferencesError && <span>Preferences could not be loaded.</span>}
              <button type="button" onClick={() => {
                if (eventsError) void fetchEvents();
                if (preferencesError) void fetchPreferences();
                void refreshSettings();
                void focus.refresh();
              }}>Retry</button>
            </div>
          )}

          {settings?.onboarding === 'new' && preferences && !events.length && !eventsLoading && !eventsError && <section className="agenda-bar intro" aria-label="Getting started">
            <p>Add events at fixed times. Capture flexible tasks, then preview and apply a plan.</p>
            <div className="agenda-actions">
              <button type="button" className="quiet-button" onClick={() => setWorkspaceDialog('setup')}>Set up Tempora</button>
              <button type="button" className="quiet-button" onClick={() => showTasks()}>Capture a task</button>
              <button type="button" className="quiet-button" disabled={savingSetup} onClick={() => finishSetup('skipped')}>Skip for now</button>
            </div>
          </section>}
          {currentView.startsWith('list') &&
            <AgendaBar date={visibleDays.date} preferences={preferences} events={modifiedEvents} onDate={changeCalendarView}
              onTasks={showTasks} onEdit={event => event.task_id ? setEditingTaskId(event.task_id) : void loadEventForEdit(event.id)} />}
          <div className="calendar-canvas">
            <FullCalendar
              ref={calendarRef}
              plugins={[dayGridPlugin, timeGridPlugin, listPlugin, interactionPlugin, monarchTheme]}
              className="tempora-calendar"
              colorScheme={theme}
              initialView={initialView}
              views={additionalViews}
              firstDay={1}
              allDaySlot={modifiedEvents.some(event => event.allDay)}
              headerToolbar={false}
              scrollTime="07:00:00"
              slotDuration="00:30:00"
              slotMinHeight={27}
              slotHeaderFormat={TIME_FORMAT}
              slotHeaderClass="wall-time-slot"
              slotHeaderInnerClass="wall-time-label"
              nowIndicator={true}
              events={calendarEvents}
              datesSet={handleViewChange}
              eventClass={({ isShort }) => isShort ? 'event-short' : ''}
              eventAfterClass="tempora-event-resize"
              noEventsContent={eventsLoading ? 'Loading calendar…' : 'Nothing scheduled in this period.'}
              eventContent={({ event, timeText }) => {
                const { isProposal, locked, reason, moved, type, work_outcome } = event.extendedProps;
                const title = [event.title, isProposal ? reason : null, locked ? 'Locked' : null]
                  .filter(Boolean).join(' · ');
                return (
                  <div className={`event-copy${isProposal ? ' is-proposal' : ''}`} title={title}>
                    {isProposal && <span className="event-kind">{moved ? 'Moved' : 'Proposed'}</span>}
                    {timeText && <span className="event-clock">{timeText}</span>}
                    <strong className="event-name">
                      {type === 'floating' && <span className="event-glyph" title="Task"><Icon name="task" /></span>}
                      {type?.startsWith('recurring') && <span className="event-glyph" title="Repeating event"><Icon name="repeat" /></span>}
                      {event.title}
                    </strong>
                    {currentView.startsWith('list') && type === 'floating' && !isProposal && <span className="event-kind">
                      {work_outcome === 'completed' ? 'Work reported' : work_outcome === 'missed' ? 'Missed'
                        : event.end < new Date() ? 'Outcome unknown' : 'Work block'}
                    </span>}
                    {locked && <span className="event-lock" title="Locked"><Icon name="lock" /></span>}
                  </div>
                );
              }}
              editable={true}
              selectable={currentView.startsWith('timeGrid')}
              select={({ startStr, endStr, view }) => {
                view.calendar.unselect();
                if (startStr.includes('T')) openForm(EVENT_TYPES.FIXED, { start: startStr.slice(0, 16), end: endStr.slice(0, 16) });
              }}
              height="100%"
              eventClick={handleEventClick}
              eventDrop={handleEventTimeChange}
              eventResize={handleEventTimeChange}
              timeZone={SCHEDULE_TIME_ZONE}
              eventTimeFormat={TIME_FORMAT}
              eventOverlap={stillEvent => Boolean(stillEvent.extendedProps.isProposal)}
              eventAllow={(_, event) => !pendingTimeChanges.current.has(event.id)}
              slotEventOverlap={false}
            />
          </div>
        </main>

        {pane && <button type="button" className="task-lane-scrim" onClick={dismissPane} aria-label="Dismiss side panel" />}
        <PlanningPanel events={events} pane={pane} scope={taskScope} onScope={setTaskScope} onClose={dismissPane} onTasks={showTasks}
          recoveryIds={recoveryIds} onRecover={showRecovery}
          onRefresh={fetchEvents} proposal={proposal} preview={planPreview}
          onPreviewChange={setPlan} onSelectPlan={selectPlan}
          editingId={editingTaskId} onEdit={setEditingTaskId} onLocate={locate}
          onFocus={showFocus}
          onUndo={handleUndo} canUndo={canUndo && !isUndoing} />
      </div>

    </div>
  );
};

export default Calendar;
