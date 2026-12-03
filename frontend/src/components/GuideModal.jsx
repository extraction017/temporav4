import Dialog from './Dialog';

const commands = [
  ['New event', 'F'], ['New repeating event', 'R'], ['New task', 'T'],
  ['Plan', 'B'], ['Go to today', 'G'], ['Preferences', 'S'], ['Search', 'Ctrl / ⌘ K'], ['Undo', 'Ctrl / ⌘ Z'],
];

export default function GuideModal({ isOpen, onClose }) {
  if (!isOpen) return null;
  return (
    <Dialog title="Keyboard shortcuts" onClose={onClose}>
      <dl className="dialog-body shortcut-list">
        {commands.map(([label, shortcut]) => <div key={label}><dt>{label}</dt><dd><kbd>{shortcut}</kbd></dd></div>)}
      </dl>
    </Dialog>
  );
}
