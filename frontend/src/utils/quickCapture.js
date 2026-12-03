const weekdays = ['sunday', 'monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday'];
const dueSuffix = new RegExp(`^(.+?)\\s+by\\s+(today|tomorrow|${weekdays.join('|')})$`, 'i');
const durationSuffix = /^(.+?)\s+([1-9]\d{0,3})m$/i;

export function captureSuggestion(capture, today) {
  const text = capture.title.trim();
  const by = !capture.deadline && dueSuffix.exec(text);
  const tomorrow = !by && !capture.duration && !capture.earliest_start &&
    /^(.+?\s+[1-9]\d{0,3}m)\s+tomorrow$/i.exec(text);
  const candidate = by?.[1] || tomorrow?.[1] || text;
  const duration = !capture.duration && durationSuffix.exec(candidate);
  if (!by && !tomorrow && !duration) return null;
  const change = { title: duration?.[1] || candidate };
  const labels = [];
  if (duration) {
    change.duration = duration[2];
    labels.push(`Set duration to ${duration[2]} min`);
  }
  if (by || tomorrow) {
    const day = new Date(`${today}T00:00:00Z`);
    const word = by?.[2].toLowerCase() || 'tomorrow';
    const offset = word === 'today' ? 0 : word === 'tomorrow' ? 1 :
      (weekdays.indexOf(word) - day.getUTCDay() + 7) % 7;
    day.setUTCDate(day.getUTCDate() + offset);
    const value = day.toISOString().slice(0, 10);
    if (by) {
      day.setUTCDate(day.getUTCDate() + 1);
      change.deadline = `${day.toISOString().slice(0, 10)}T00:00`;
      labels.push(`Due by end of ${value}`);
    } else {
      change.earliest_start = `${value}T00:00`;
      labels.push(`Available from ${value}`);
    }
  }
  return { change, label: labels.join(' · ') };
}
