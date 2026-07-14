"""Priority-branch rollup helper, shared by the situation aggregate feed
(Plan 10 Task 4) and (in spirit — not wired in this task) `app.api.overview`.

`priority_branch_ids` is a verbatim extraction of the sort `app.api.overview
.get_overview` already inlines at `app/api/overview.py:148-162`
(`sorted(branch_ids, key=lambda bid: (scores[bid].score, branch_by_id[bid]
.name))[:4]`) — same ordering (ascending score = worst first, name
tiebreak), parametrized `limit` instead of the hardcoded `4`. `overview.py`
is deliberately NOT modified to call this helper in this task (Plan 10 Task
4 brief says implementer's call, out of scope here) — it keeps its own
inlined copy for now; a future cleanup task may dedupe it onto this one.
"""

from __future__ import annotations

from app.models.fleet import Branch
from app.scoring.health import BranchScore


def priority_branch_ids(
    scores: dict[int, BranchScore],
    branches: dict[int, Branch],
    limit: int,
) -> list[int]:
    """Worst-first branch ids: ascending `scores[bid].score`, name tiebreak,
    capped at `limit`.

    Iterates `scores`' own keys (not `branches`') — callers pass matching
    dicts (both keyed by the same branch id set), mirroring how
    `app.api.overview.get_overview` sorts its own `branch_ids` list against
    the two dicts it already built from the identical branch set.
    """
    return sorted(scores.keys(), key=lambda bid: (scores[bid].score, branches[bid].name))[:limit]
