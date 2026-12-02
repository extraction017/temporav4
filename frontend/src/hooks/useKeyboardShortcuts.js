/**
 * Keyboard Shortcuts Hook
 * Provides keyboard shortcut functionality for the application
 * 
 * @param {object} shortcuts - Map of key combinations to callback functions
 * @param {boolean} enabled - Whether shortcuts are currently enabled
 */
import { useEffect } from 'react';

export const useKeyboardShortcuts = (shortcuts, enabled = true) => {
  useEffect(() => {
    if (!enabled) return;

    const handleKeyPress = (e) => {
      if (document.querySelector('dialog[open]')) return;
      // Don't trigger if user is typing in an input/textarea
      if (
        e.target.tagName === 'INPUT' ||
        e.target.tagName === 'TEXTAREA' ||
        e.target.tagName === 'SELECT' ||
        e.target.isContentEditable
      ) {
        // Allow Escape, Ctrl+Enter, and Ctrl+Z even in inputs
        if (
          e.key !== 'Escape' && 
          !(e.ctrlKey && e.key === 'Enter') &&
          !(e.ctrlKey && e.key === 'z')
        ) {
          return;
        }
      }

      const key = e.key.toLowerCase();
      const modifier = e.ctrlKey || e.metaKey;
      const shiftKey = e.shiftKey;

      // Build shortcut key (e.g., "ctrl+s", "shift+f", or just "f")
      let shortcutKey = key;
      if (modifier) shortcutKey = `ctrl+${key}`;
      if (shiftKey && !modifier) shortcutKey = `shift+${key}`;

      // Execute callback if shortcut exists
      if (shortcuts[shortcutKey]) {
        e.preventDefault();
        shortcuts[shortcutKey]();
      }
    };

    window.addEventListener('keydown', handleKeyPress);
    return () => window.removeEventListener('keydown', handleKeyPress);
  }, [shortcuts, enabled]);
};

/**
 * Common keyboard shortcuts for the application
 * 
 * Usage:
 * const shortcuts = useKeyboardShortcuts({
 *   'f': () => openFixedEvent(),
 *   'ctrl+s': () => saveForm(),
 *   'Escape': () => closeModal()
 * });
 */
