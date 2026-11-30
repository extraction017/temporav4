import React from 'react';

/**
 * EventContextMenu Component
 * Right-click context menu for event actions (edit, lock, delete)
 * 
 * @param {object} contextMenu - Context menu state { visible, x, y, event }
 * @param {function} onEdit - Handler for edit action
 * @param {function} onLock - Handler for lock/unlock toggle
 * @param {function} onDelete - Handler for delete action
 * @param {function} onClose - Handler for closing the menu
 */
const EventContextMenu = ({
  contextMenu,
  onEdit,
  onLock,
  onDelete,
  onClose
}) => {
  if (!contextMenu.visible) return null;

  const isRecurring = ['recurring', 'recurring_instance'].includes(contextMenu.event?.extendedProps?.type);
  const isLocked = contextMenu.event?.extendedProps?.locked ?? contextMenu.event?.locked;

  return (
    <div
      className="context-menu"
      role="menu"
      aria-label={`Actions for ${contextMenu.event?.title || 'event'}`}
      style={{ top: `${contextMenu.y}px`, left: `${contextMenu.x}px` }}
    >
      <button type="button" role="menuitem" onClick={onEdit}>
        Edit event
      </button>
      
      <button type="button" role="menuitem" onClick={onLock}>
        {isLocked ? 'Unlock event' : 'Lock event'}
      </button>
      
      <div className="context-menu-divider" role="separator" />
      {isRecurring ? (
        <>
          <button type="button" role="menuitem" className="context-menu-danger" onClick={() => onDelete('this_instance')}>
            Delete this occurrence
          </button>
          <button type="button" role="menuitem" className="context-menu-danger" onClick={() => onDelete('all_future')}>
            Delete this and future
          </button>
        </>
      ) : (
        <button type="button" role="menuitem" className="context-menu-danger" onClick={() => onDelete('default')}>
          Delete event
        </button>
      )}

      <button type="button" role="menuitem" onClick={onClose}>Cancel</button>
    </div>
  );
};

export default EventContextMenu;
