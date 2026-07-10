import { useNavigate } from "react-router-dom";
import type { PriorityBranch } from "../api/types";
import { SIZE_LABEL } from "./band";
import HealthRing from "./HealthRing";

/** PRD §3.3 priority branches: 4 cards, ordered as given by the API (worst score first). */
export default function PriorityBranches({ branches }: { branches: PriorityBranch[] }) {
  const navigate = useNavigate();
  return (
    <section>
      <h3 className="mb-2 text-sm font-semibold text-slate-700">סניפים בעדיפות טיפול</h3>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {branches.map((branch) => (
          <button
            key={branch.id}
            type="button"
            data-testid={`priority-card-${branch.id}`}
            onClick={() => navigate(`/branch?id=${branch.id}`)}
            className="flex items-center gap-3 rounded-xl border border-slate-200 bg-white p-4 text-right shadow-sm"
          >
            <HealthRing score={branch.score} band={branch.band} size={56} />
            <div>
              <p className="font-medium">{branch.name}</p>
              <p className="text-xs text-slate-500">
                {branch.region} · {SIZE_LABEL[branch.size]}
              </p>
            </div>
          </button>
        ))}
      </div>
    </section>
  );
}
