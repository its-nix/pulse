import type { Band, SnapshotOut } from "../api/types";
import { BAND_DOT_CLASS, BAND_TEXT_CLASS } from "../overview/band";

/**
 * Fleet snapshot — the density win for healthy aggregate (national/region) scopes, rendered below
 * the verdict banner. Where the action feed is empty (nothing "needs me"), this card keeps the
 * screen rich: a band-distribution bar, the region/system breakdown, coverage totals, and the
 * most-recent notable alerts. `null` at leaf scopes, so SituationView only mounts it when present.
 */
export default function FleetSnapshot({ snapshot }: { snapshot: SnapshotOut }) {
  const { band_distribution, breakdown, breakdown_title, recent_activity, coverage } = snapshot;
  const total = band_distribution.green + band_distribution.orange + band_distribution.red;

  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-sm font-semibold text-slate-500">תמונת מצב</h2>
        <CoverageStats coverage={coverage} />
      </div>

      {total > 0 && <BandBar dist={band_distribution} total={total} />}

      <div className="mt-4 grid grid-cols-1 gap-4 md:grid-cols-2">
        {breakdown.length > 0 && (
          <section>
            <div className="text-xs font-semibold text-slate-500">{breakdown_title}</div>
            <ul className="mt-2 divide-y divide-slate-100">
              {breakdown.map((row) => (
                <li key={row.label} className="flex items-center justify-between gap-2 py-1.5 text-sm">
                  <span className="flex min-w-0 items-center gap-2">
                    <span className={`h-2 w-2 flex-none rounded-full ${BAND_DOT_CLASS[row.band as Band]}`} />
                    <span className="truncate text-slate-700">{row.label}</span>
                  </span>
                  <span className="flex flex-none items-center gap-2">
                    {row.count > 0 && <span className="text-xs text-slate-400">{row.count}</span>}
                    <span className={`font-bold ${BAND_TEXT_CLASS[row.band as Band]}`}>{row.score}</span>
                  </span>
                </li>
              ))}
            </ul>
          </section>
        )}

        <section>
          <div className="text-xs font-semibold text-slate-500">פעילות אחרונה</div>
          {recent_activity.length > 0 ? (
            <ul className="mt-2 space-y-1.5">
              {recent_activity.map((item, i) => (
                <li key={`${item.title}-${i}`} className="text-sm">
                  <div className="flex items-center justify-between gap-2">
                    <span className="truncate text-slate-700">{item.title}</span>
                    <span className="flex-none text-xs text-slate-400">{item.when_label}</span>
                  </div>
                  <div className="text-xs text-slate-400">
                    {item.branch_name} · {item.kind}
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <p className="mt-2 text-sm text-slate-400">אין פעילות חדשה</p>
          )}
        </section>
      </div>
    </div>
  );
}

function BandBar({ dist, total }: { dist: SnapshotOut["band_distribution"]; total: number }) {
  const segments: { band: Band; value: number; label: string }[] = [
    { band: "green", value: dist.green, label: "תקין" },
    { band: "orange", value: dist.orange, label: "דורש טיפול" },
    { band: "red", value: dist.red, label: "קריטי" },
  ];
  return (
    <div className="mt-3">
      <div className="flex h-2.5 overflow-hidden rounded-full bg-slate-100">
        {segments.map(
          (seg) =>
            seg.value > 0 && (
              <div
                key={seg.band}
                className={BAND_DOT_CLASS[seg.band]}
                style={{ width: `${(seg.value / total) * 100}%` }}
              />
            ),
        )}
      </div>
      <div className="mt-1.5 flex flex-wrap gap-x-4 gap-y-1 text-xs text-slate-500">
        {segments.map((seg) => (
          <span key={seg.band} className="flex items-center gap-1.5">
            <span className={`h-2 w-2 rounded-full ${BAND_DOT_CLASS[seg.band]}`} />
            {seg.label}: <span className="font-semibold text-slate-700">{seg.value}</span>
          </span>
        ))}
      </div>
    </div>
  );
}

function CoverageStats({ coverage }: { coverage: SnapshotOut["coverage"] }) {
  return (
    <div className="flex flex-none gap-4 text-xs text-slate-500">
      <span>
        סניפים: <span className="font-semibold text-slate-700">{coverage.branches}</span>
      </span>
      <span>
        נקודות ניטור: <span className="font-semibold text-slate-700">{coverage.monitoring_points}</span>
      </span>
      <span>
        שערים מקוונים: <span className="font-semibold text-slate-700">{coverage.gateways_online}</span>
      </span>
    </div>
  );
}
