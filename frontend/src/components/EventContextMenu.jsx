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

  const isRecurring = contextMenu.event?.extendedProps?.type === 'recurring_instance';

  return (
    <div 
      className="context-menu" 
      style={{ top: `${contextMenu.y}px`, left: `${contextMenu.x}px` }}
    >
      <button onClick={onEdit}>
        ✏️ Edit Event
      </button>
      
      <button onClick={onLock}>
        {contextMenu.event?.locked ? '🔓 Unlock Event' : '🔒 Lock Event'}
      </button>
      
      {/* Show different delete options for recurring events */}
      {isRecurring ? (
        <>
          <button onClick={() => onDelete('this_instance')}>
            🗑️ Delete This Instance
          </button>
          <button onClick={() => onDelete('all_future')}>
            🗑️🔁 Delete This & Future Instances
          </button>
        </>
      ) : (
        <button onClick={() => onDelete('default')}>
          🗑️ Delete Event
        </button>
      )}
      
      <button onClick={onClose}>
        ❌ Cancel
      </button>
    </div>
  );
};

export default EventContextMenu;
