/**
 * Coarse Hebrew relative-time formatting ("לפני 5 דק'", "לפני 2 שע'", ...), shared by the
 * alerts center card and the overview's recent-alerts feed (Plan 5 Task 8).
 */
export function relativeTimeHe(iso: string, now: Date): string {
  const diffMs = Math.max(0, now.getTime() - new Date(iso).getTime());
  const diffMin = Math.floor(diffMs / 60_000);
  if (diffMin < 1) return "עכשיו";
  if (diffMin < 60) return `לפני ${diffMin} דק׳`;
  const diffHour = Math.floor(diffMin / 60);
  if (diffHour < 24) return `לפני ${diffHour} שע׳`;
  const diffDay = Math.floor(diffHour / 24);
  return `לפני ${diffDay} ימים`;
}
