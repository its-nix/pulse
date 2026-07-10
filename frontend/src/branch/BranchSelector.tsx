import { useNavigate } from "react-router-dom";
import type { BranchListItem } from "../api/types";

interface BranchSelectorProps {
  branches: BranchListItem[];
  currentId: number;
}

/** PRD §4.1 branch selector dropdown: navigates to `?id=` on change. */
export default function BranchSelector({ branches, currentId }: BranchSelectorProps) {
  const navigate = useNavigate();

  return (
    <label className="flex items-center gap-2 text-sm">
      <span className="font-medium text-slate-700">בחר סניף</span>
      <select
        value={currentId}
        onChange={(e) => navigate(`/branch?id=${e.target.value}`)}
        className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm"
      >
        {branches.map((branch) => (
          <option key={branch.id} value={branch.id}>
            {branch.name} — {branch.region}
          </option>
        ))}
      </select>
    </label>
  );
}
