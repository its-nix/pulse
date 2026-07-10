/** PRD §3.3 recent alerts; shape reserved for Plan 5's alert feed — renders [] until then. */
export default function RecentAlerts({ alerts }: { alerts: unknown[] }) {
  return (
    <section>
      <h3 className="mb-2 text-sm font-semibold text-slate-700">התראות אחרונות</h3>
      {alerts.length === 0 ? (
        <p className="text-sm text-slate-500">אין התראות פתוחות</p>
      ) : (
        <ul className="space-y-2">
          {alerts.map((alert, i) => (
            <li key={i} className="rounded-lg border border-slate-200 bg-white p-3 text-sm">
              {JSON.stringify(alert)}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
