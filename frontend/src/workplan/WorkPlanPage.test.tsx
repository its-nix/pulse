import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { AssigneeOut, BranchListItem, WorkOrderListOut, WorkOrderOut } from "../api/types";
import WorkPlanPage from "./WorkPlanPage";

const apiFetchMock = vi.hoisted(() => vi.fn());
vi.mock("../api/client", () => ({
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

const authMock = vi.hoisted(() => ({
  user: { username: "arik", display_name: "אריק", role: "national_manager", region: null as string | null },
}));
vi.mock("../auth/AuthContext", () => ({
  useAuth: () => authMock,
}));

async function flush(rounds = 6) {
  await act(async () => {
    for (let i = 0; i < rounds; i++) {
      await Promise.resolve();
    }
  });
}

function makeBranches(): BranchListItem[] {
  return [
    { id: 1, name: "סניף חיפה", region: "צפון", size: "medium", gateway_online: true, points: 12 },
    { id: 2, name: "סניף תל אביב", region: "מרכז", size: "large", gateway_online: true, points: 20 },
  ];
}

function makeAssignees(): AssigneeOut[] {
  return [
    { id: 10, name: "קבלן מיזוג צפון", kind: "contractor", disciplines: ["hvac"], regions: ["צפון"] },
    { id: 11, name: "קבלן תאורה מרכז", kind: "contractor", disciplines: ["lighting_building"], regions: ["מרכז"] },
  ];
}

function makeOrder(overrides: Partial<WorkOrderOut> = {}): WorkOrderOut {
  return {
    id: 100,
    branch_id: 1,
    branch_name: "סניף חיפה",
    day: "2026-07-15",
    discipline: "hvac",
    discipline_label: "מיזוג אוויר",
    type: "preventive",
    status: "planned",
    window_start: "09:00:00",
    window_end: "11:00:00",
    duration_est_min: 120,
    assignee_id: 10,
    assignee_name: "קבלן מיזוג צפון",
    supervisor: null,
    execution_notes: null,
    alert_id: null,
    alert_title: null,
    can_update: true,
    created_by: 1,
    created_at: "2026-07-15T06:00:00Z",
    closed_at: null,
    savings_ils: null,
    ...overrides,
  };
}

function makeList(items: WorkOrderOut[]): WorkOrderListOut {
  return { items, total: items.length };
}

/** Route apiFetch by path so the page's three concurrent loads (orders / branches / assignees)
 * each resolve. `ordersProvider` lets a test change what the list returns across refetches. */
function wireFetch(ordersProvider: () => WorkOrderListOut) {
  apiFetchMock.mockImplementation((path: string, init?: RequestInit) => {
    if (path.startsWith("/api/work-orders") && (!init || init.method === undefined)) {
      return Promise.resolve(ordersProvider());
    }
    if (path === "/api/branches") return Promise.resolve(makeBranches());
    if (path === "/api/assignees") return Promise.resolve(makeAssignees());
    if (path.startsWith("/api/work-orders") && init?.method === "POST") {
      return Promise.resolve(makeOrder());
    }
    if (path.startsWith("/api/work-orders/") && init?.method === "PATCH") {
      return Promise.resolve(makeOrder({ status: "in_progress" }));
    }
    return Promise.reject(new Error(`unexpected path ${path}`));
  });
}

function renderPage() {
  return render(
    <MemoryRouter>
      <WorkPlanPage />
    </MemoryRouter>,
  );
}

beforeEach(() => {
  apiFetchMock.mockReset();
  authMock.user = { username: "arik", display_name: "אריק", role: "national_manager", region: null };
});

afterEach(() => {
  vi.clearAllMocks();
});

test("denies a non-manager role", () => {
  authMock.user = { username: "t", display_name: "טכנאי", role: "technician", region: "מרכז" };
  renderPage();
  expect(screen.getByText("אין הרשאה לצפות בעמוד זה")).toBeInTheDocument();
  expect(apiFetchMock).not.toHaveBeenCalled();
});

test("renders the work-order list from the fixture", async () => {
  wireFetch(() => makeList([makeOrder(), makeOrder({ id: 101, branch_name: "סניף תל אביב", discipline_label: "אינסטלציה", status: "in_progress" })]));
  renderPage();
  await flush();

  expect(await screen.findByTestId("work-order-row-100")).toBeInTheDocument();
  const row = screen.getByTestId("work-order-row-100");
  expect(within(row).getByText("סניף חיפה")).toBeInTheDocument();
  expect(within(row).getByText("מיזוג אוויר")).toBeInTheDocument();
  expect(within(row).getByText("קבלן מיזוג צפון")).toBeInTheDocument();
  expect(screen.getByTestId("work-order-row-101")).toBeInTheDocument();
});

test("shows an empty state when there are no matching orders", async () => {
  wireFetch(() => makeList([]));
  renderPage();
  await flush();
  expect(await screen.findByText("אין עבודות התואמות את הסינון")).toBeInTheDocument();
});

test("a status filter is sent as a query param", async () => {
  wireFetch(() => makeList([makeOrder()]));
  renderPage();
  await flush();

  fireEvent.change(screen.getByLabelText("סינון לפי סטטוס"), { target: { value: "done" } });
  await flush();

  const listCalls = apiFetchMock.mock.calls.filter(
    ([path, init]) => typeof path === "string" && path.startsWith("/api/work-orders") && (!init || init.method === undefined),
  );
  expect(listCalls.some(([path]) => (path as string).includes("status=done"))).toBe(true);
});

test("creating a work order posts the right body and refreshes the list", async () => {
  const orders: WorkOrderOut[] = [];
  wireFetch(() => makeList(orders));
  renderPage();
  await flush();

  // open the create form
  fireEvent.click(screen.getByRole("button", { name: "צור עבודה" }));
  const form = screen.getByRole("form", { name: "יצירת עבודה" });

  fireEvent.change(within(form).getByLabelText("סניף"), { target: { value: "1" } });
  // branch 1 is region "צפון"; the hvac assignee (10) covers צפון → eligible
  fireEvent.change(within(form).getByLabelText("תחום"), { target: { value: "hvac" } });
  fireEvent.change(within(form).getByLabelText("יום"), { target: { value: "2026-07-20" } });
  fireEvent.change(within(form).getByLabelText("מבצע"), { target: { value: "10" } });

  // after creation the list will contain one order
  orders.push(makeOrder());
  fireEvent.click(within(form).getByRole("button", { name: "צור עבודה" }));
  await flush();

  const postCall = apiFetchMock.mock.calls.find(
    ([path, init]) => path === "/api/work-orders" && init?.method === "POST",
  );
  expect(postCall).toBeTruthy();
  const body = JSON.parse((postCall![1] as RequestInit).body as string);
  expect(body).toMatchObject({
    branch_id: 1,
    discipline: "hvac",
    type: "preventive",
    day: "2026-07-20",
    window_start: "09:00:00",
    window_end: "11:00:00",
    duration_est_min: 120,
    assignee_id: 10,
  });

  // list refetched → the new row appears
  await waitFor(() => expect(screen.getByTestId("work-order-row-100")).toBeInTheDocument());
});

test("advancing status calls PATCH with the next status", async () => {
  wireFetch(() => makeList([makeOrder({ status: "planned" })]));
  renderPage();
  await flush();

  fireEvent.click(await screen.findByRole("button", { name: "התחל ביצוע" }));
  await flush();

  const patchCall = apiFetchMock.mock.calls.find(
    ([path, init]) => path === "/api/work-orders/100" && init?.method === "PATCH",
  );
  expect(patchCall).toBeTruthy();
  expect(JSON.parse((patchCall![1] as RequestInit).body as string)).toEqual({ status: "in_progress" });
});
