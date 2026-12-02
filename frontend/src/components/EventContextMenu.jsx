import { useLayoutEffect, useRef } from 'react';

export default function EventContextMenu({ contextMenu, onEdit, onLock, onDelete, onClose }) {
  const panel = useRef(null);
  const event = contextMenu.event;

  useLayoutEffect(() => {
    if (!contextMenu.visible) return;
    const menu = panel.current;
    const previous = document.activeElement;
    const { width, height } = menu.getBoundingClientRect();
    menu.style.left = `${Math.max(8, Math.min(contextMenu.x, window.innerWidth - width - 8))}px`;
    menu.style.top = `${Math.max(8, Math.min(contextMenu.y, window.innerHeight - height - 8))}px`;
    menu.querySelector('button')?.focus();
    return () => {
      if (previous instanceof HTMLElement && previous.isConnected) previous.focus();
    };
  }, [contextMenu]);

  if (!contextMenu.visible) return null;
  const repeating = ['recurring', 'recurring_instance'].includes(event.extendedProps.type);
  const navigate = key => {
    const buttons = [...panel.current.querySelectorAll('button:not(:disabled)')];
    const current = buttons.indexOf(document.activeElement);
    const next = {
      Home: 0, End: buttons.length - 1,
      ArrowUp: (current - 1 + buttons.length) % buttons.length,
      ArrowDown: (current + 1) % buttons.length,
    }[key];
    if (next != null) buttons[next].focus();
  };
  return (
    <div ref={panel} className="context-menu" role="menu" aria-label={`Actions for ${event.title}`}
      onKeyDown={keyEvent => {
        if (keyEvent.key === 'Escape') {
          keyEvent.stopPropagation();
          onClose();
        } else if (['Home', 'End', 'ArrowUp', 'ArrowDown'].includes(keyEvent.key)) {
          keyEvent.preventDefault();
          navigate(keyEvent.key);
        }
      }}>
      <button type="button" role="menuitem" onClick={onEdit}>{event.taskId ? 'Edit task' : 'Edit event'}</button>
      <button type="button" role="menuitem" onClick={onLock}>{event.locked ? 'Unlock' : 'Lock'} {event.taskId ? 'time block' : 'event'}</button>
      <div className="context-menu-divider" role="separator" />
      {repeating ? <>
        <button type="button" role="menuitem" className="context-menu-danger" disabled={event.locked}
          onClick={() => onDelete('this_instance')}>Delete this occurrence</button>
        <button type="button" role="menuitem" className="context-menu-danger" disabled={event.locked}
          onClick={() => onDelete('all_future')}>Delete this and future</button>
      </> : <button type="button" role="menuitem" className="context-menu-danger" disabled={event.locked}
        onClick={() => onDelete('default')}>{event.taskId ? 'Remove time block' : 'Delete event'}</button>}
      <button type="button" role="menuitem" onClick={onClose}>Cancel</button>
    </div>
  );
}
