import { act, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, test, vi } from "vitest";
import type { WorkPlanOut } from "../../api/types";
import WorkPlanModule from "./WorkPlanModule";

const apiFetchMock = vi.hoisted(() => vi.fn());
vi.mock("../../api/client", () => ({
  apiFetch: apiFetchMock,
  ApiError: class ApiError extends Error {
    constructor(
      public status: number,
      public detail: string,
    ) {
      super(`${status}: ${detail}`);
    }
  },
}));

function makeStrip(selected: string) {
  const days = [
    "2026-07-05",
    "2026-07-06",
    "2026-07-07",
    "2026-07-08",
    "2026-07-09",
    "2026-07-10",
    "2026-07-11",
  ];
  const labels = ["יום א׳", "יום ב׳", "יום ג׳", "יום ד׳", "יום ה׳", "יום ו׳", "יום ש׳"];
  return days.map((day, i) => ({ day, weekday_he: labels[i], count: day === selected ? 2 : 0 }));
}

function makePlan(overrides: Partial<WorkPlanOut> = {}): WorkPlanOut {
  const day = overrides.day ?? "2026-07-08";
  return {
    day,
    strip: makeStrip(day),
    chips: { done: 1, in_progress: 1, planned: 2 },
    groups: [
      {
        discipline: "hvac",
        label_he: "מיזוג אוויר",
        orders: [
          {
            id: 1,
            type: "ai",
            status: "planned",
            window_start: "15:00:00",
            window_end: "17:00:00",
            duration_est_min: 120,
            assignee_name: "קבלן מיזוג אוויר ארצי",
            supervisor: null,
            execution_notes: null,
            alert_id: 42,
            alert_title: "עליית רעידות במדחס — חריגה מסף",
            can_update: false,
            savings_ils: null,
          },
        ],
      },
      {
        discipline: "electrical",
        label_he: "חשמל ולוחות",
        orders: [
          {
            id: 2,
            type: "inspection",
            status: "planned",
            window_start: "09:00:00",
            window_end: "10:00:00",
            duration_est_min: 60,
            assignee_name: "דנה לוי",
            supervisor: null,
            execution_notes: null,
            alert_id: null,
            alert_title: null,
            can_update: false,
            savings_ils: null,
          },
        ],
      },
    ],
    ...overrides,
  };
}

function mockApi(plans: Record<string, WorkPlanOut | "error">) {
  apiFetchMock.mockImplementation((path: string) => {
    const match = path.match(/^\/api\/branches\/(\d+)\/work-plan(?:\?day=(.+))?$/);
    if (match) {
      const day = match[2] ?? "default";
      const stub = plans[day];
      if (stub === "error") return Promise.reject(new Error("network error"));
      if (stub) return Promise.resolve(stub);
      return Promise.reject(new Error(`no work-plan stub for day=${day}`));
    }
    return Promise.reject(new Error(`unexpected apiFetch path: ${path}`));
  });
}

function renderModule(branchId = 1) {
  return render(
    <MemoryRouter>
      <WorkPlanModule branchId={branchId} />
    </MemoryRouter>,
  );
}

beforeEach(() => {
  apiFetchMock.mockReset();
});

test("fetches the default day on mount and renders the chips line in PRD order", async () => {
  mockApi({ default: makePlan() });
  renderModule();

  expect(await screen.findByText("1 בוצעו · 1 בביצוע · 2 מתוכננות")).toBeInTheDocument();
  expect(apiFetchMock).toHaveBeenCalledWith("/api/branches/1/work-plan");
});

test("renders discipline groups with their label_he headers, in API order", async () => {
  mockApi({ default: makePlan() });
  renderModule();

  await screen.findByTestId("work-card-1");
  const headings = screen.getAllByRole("heading", { level: 4 }).map((h) => h.textContent);
  expect(headings).toEqual(["מיזוג אוויר", "חשמל ולוחות"]);
});

test("clicking a day-strip tile refetches with the explicit ?day= param and swaps the rendered plan", async () => {
  mockApi({
    default: makePlan({ day: "2026-07-08" }),
    "2026-07-06": makePlan({
      day: "2026-07-06",
      chips: { done: 0, in_progress: 0, planned: 0 },
      groups: [],
    }),
  });
  renderModule();

  await screen.findByTestId("work-card-1");

  await act(async () => {
    screen.getByTestId("day-strip-2026-07-06").click();
  });

  expect(apiFetchMock).toHaveBeenCalledWith("/api/branches/1/work-plan?day=2026-07-06");
  expect(await screen.findByText("אין עבודות ליום זה")).toBeInTheDocument();
});

test("empty state shows the message and a shortcut link back into the branch's situation view", async () => {
  mockApi({ default: makePlan({ groups: [] }) });
  renderModule();

  expect(await screen.findByText("אין עבודות ליום זה")).toBeInTheDocument();
  const link = screen.getByRole("link", { name: "תזמן עבודה" });
  expect(link.getAttribute("href")).toBe(`/situation?scope=${encodeURIComponent("branch:1")}`);
});

test("a card's status update triggers a refetch of the currently-selected day", async () => {
  const plan1 = makePlan();
  plan1.groups[0].orders[0].can_update = true;

  const updatedPlan = makePlan({ chips: { done: 2, in_progress: 0, planned: 1 } });
  updatedPlan.groups[0].orders[0].status = "in_progress";

  apiFetchMock.mockImplementation((path: string, init?: RequestInit) => {
    if (path === "/api/branches/1/work-plan") return Promise.resolve(plan1);
    if (path === "/api/branches/1/work-plan?day=2026-07-08") return Promise.resolve(updatedPlan);
    if (path === "/api/work-orders/1" && init?.method === "PATCH") {
      return Promise.resolve({ id: 1, status: "in_progress" });
    }
    return Promise.reject(new Error(`unexpected apiFetch path: ${path}`));
  });

  renderModule();
  const card = await screen.findByTestId("work-card-1");

  await act(async () => {
    within(card).getByRole("button", { name: "התחל ביצוע" }).click();
  });

  expect(apiFetchMock).toHaveBeenCalledWith("/api/branches/1/work-plan?day=2026-07-08");
  expect(await screen.findByText("2 בוצעו · 0 בביצוע · 1 מתוכננות")).toBeInTheDocument();
});

test("an old branch's slow response landing after a new branch's fast one does not overwrite the new branch's plan", async () => {
  // WorkPlanModule isn't remounted on a branch switch (BranchPage renders it with no `key`), so
  // a slow response for the old branch that resolves AFTER the new branch's fetch has already
  // landed must be discarded — the exact "stale-branch race" this guard defends against.
  let resolveBranch1!: (plan: WorkPlanOut) => void;
  const branch1Promise = new Promise<WorkPlanOut>((resolve) => {
    resolveBranch1 = resolve;
  });
  const branch2Plan = makePlan({ day: "2026-07-08", chips: { done: 9, in_progress: 9, planned: 9 } });

  apiFetchMock.mockImplementation((path: string) => {
    if (path === "/api/branches/1/work-plan") return branch1Promise;
    if (path === "/api/branches/2/work-plan") return Promise.resolve(branch2Plan);
    return Promise.reject(new Error(`unexpected apiFetch path: ${path}`));
  });

  const { rerender } = render(
    <MemoryRouter>
      <WorkPlanModule branchId={1} />
    </MemoryRouter>,
  );
  // Branch 1's initial fetch is now in flight (pending on branch1Promise).

  await act(async () => {
    rerender(
      <MemoryRouter>
        <WorkPlanModule branchId={2} />
      </MemoryRouter>,
    );
  });
  // Branch 2's fetch has resolved and rendered before the older branch-1 response arrives.
  expect(await screen.findByText("9 בוצעו · 9 בביצוע · 9 מתוכננות")).toBeInTheDocument();

  // Now let the stale branch-1 response land late.
  await act(async () => {
    resolveBranch1(makePlan({ day: "2026-07-08" }));
    await branch1Promise;
  });

  // The stale, old-branch response must not have overwritten branch 2's chips.
  expect(screen.getByText("9 בוצעו · 9 בביצוע · 9 מתוכננות")).toBeInTheDocument();
});

test("a failed fetch shows the error message instead of crashing", async () => {
  mockApi({ default: "error" });
  renderModule();

  expect(await screen.findByText("שגיאה בטעינת תוכנית העבודות")).toBeInTheDocument();
});
