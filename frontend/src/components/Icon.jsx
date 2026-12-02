const paths = {
  navigation: 'M2.5 3.5h11v9h-11zM6 3.5v9',
  calendar: 'M2.5 4.5h11v9h-11zM5 2.5v4m6-4v4m-8.5 1h11',
  tasks: 'M6.5 4h7m-7 4h7m-7 4h7M2.5 4l1 1 1.5-2m-2.5 5h2m-2 4h2',
  statistics: 'M3.5 12.5v-4m4.5 4v-9m4.5 9v-6',
  preferences: 'M3 4h10M3 8h10M3 12h10M6 2.5v3m5 1v3m-6 1v3',
  plan: 'M2.5 12.5h3v-4h3v-4h5m-3-2.5 3 2.5-3 2.5',
  task: 'M3.5 3.5h9v9h-9z',
  repeat: 'M12.5 6V3.5L15 6l-2.5 2.5V6H5a2 2 0 0 0-2 2m.5 2v2.5L1 10l2.5-2.5V10H11a2 2 0 0 0 2-2',
  lock: 'M4 7h8v6H4zM5.5 7V5a2.5 2.5 0 0 1 5 0v2',
};

export default function Icon({ name }) {
  return <svg className="work-icon" viewBox="0 0 16 16" aria-hidden="true">
    <path d={paths[name]} fill="none" stroke="currentColor" strokeWidth="1.45" strokeLinecap="round" strokeLinejoin="round" />
  </svg>;
}
