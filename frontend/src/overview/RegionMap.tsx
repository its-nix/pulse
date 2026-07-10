import { useNavigate } from "react-router-dom";
import type { RegionBranch, RegionEntry } from "../api/types";
import { BAND_DOT_CLASS, RED_HALO_CLASS } from "./band";

const LEGEND = [
  { dot: "bg-emerald-500", label: "ירוק — תקין" },
  { dot: "bg-orange-500", label: "כתום — במעקב" },
  { dot: "bg-red-500", label: "אדום — דורש טיפול" },
];

function BranchChip({ branch }: { branch: RegionBranch }) {
  const navigate = useNavigate();
  const halo = branch.band === "red" ? RED_HALO_CLASS : "";
  return (
    <button
      type="button"
      data-testid={`branch-chip-${branch.id}`}
      onClick={() => navigate(`/branch?id=${branch.id}`)}
      className={`flex items-center gap-2 rounded-full border border-slate-200 bg-white px-3 py-1.5 text-sm ${halo}`}
    >
      <span aria-hidden="true" className={`h-2.5 w-2.5 rounded-full ${BAND_DOT_CLASS[branch.band]}`} />
      <span>{branch.name}</span>
      <span className="font-mono text-xs text-slate-500">{branch.score.toFixed(1)}</span>
    </button>
  );
}

/** PRD §3.2 region map: legend + one section per region (API order), traffic-light branch chips. */
export default function RegionMap({ regions }: { regions: RegionEntry[] }) {
  return (
    <section>
      <div className="mb-3 flex flex-wrap gap-4 text-xs text-slate-600">
        {LEGEND.map((item) => (
          <span key={item.label} className="flex items-center gap-1.5">
            <span aria-hidden="true" className={`h-2.5 w-2.5 rounded-full ${item.dot}`} />
            {item.label}
          </span>
        ))}
      </div>
      {regions.map((region) => (
        <div key={region.region} data-testid={`region-${region.region}`} className="mb-4">
          <h3 className="mb-2 text-sm font-semibold text-slate-700">{region.region}</h3>
          <div className="flex flex-wrap gap-2">
            {region.branches.map((branch) => (
              <BranchChip key={branch.id} branch={branch} />
            ))}
          </div>
        </div>
      ))}
    </section>
  );
}
