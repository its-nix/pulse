import { act, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { BranchListItem, Insight, InsightsListResponse, SlaGroup } from "../api/types";
import InsightsPage from "./InsightsPage";

const apiFetchMock = vi.hoisted(() => vi.fn());
vi.mock("../api/client", () => ({
  apiFetch: apiFetchMock,
  triggerUnauthorized: vi.fn(),
  ApiError: class ApiError extends Error {
    constructor(
      public status: number,
      public detail: string,
    ) {
      super(`${status}: ${detail}`);
    }
  },
}));

// eslint-disable-next-line import/first -- must follow vi.mock so the mocked class is used
import { ApiError } from "../api/client";

const authMock = vi.hoisted(() => ({
  user: { username: "arik", display_name: "אריק", role: "national_manager", region: null as string | null },
}));
vi.mock("../auth/AuthContext", () => ({
  useAuth: () => authMock,
}));

function makeInsight(overrides: Partial<Insight> = {}): Insight {
  return {
    id: 1,
    category: "fleet_trend",
    category_label_he: "מגמת צי",
    icon: "trend",
    title: "רעידות עולות ב-3 סניפים",
    body: "מדחסים ב-3 סניפים מראים מגמת רעידות עולה בשבועיים האחרונים.",
    value_ils: 48900,
    value_label: null,
    figures: { count: 3, per_unit_ils: 16300 },
    branch_id: null,
    branch_name: null,
    linked_work_order_id: null,
    linked_branch_id: null,
    generated_at: "2026-07-10T20:00:00Z",
    ...overrides,
  };
}

function makeListResponse(cards: Insight[], overrides: Partial<InsightsListResponse["weekly_summary"]> = {}): InsightsListResponse {
  const actionable = cards.filter((c) => c.linked_work_order_id === null);
  return {
    weekly_summary: {
      actionable_count: actionable.length,
      total_potential_ils: actionable.reduce((sum, c) => sum + (c.value_ils ?? 0), 0),
      ...overrides,
    },
    cards,
  };
}

function mockApi({
  cards = [makeInsight()],
  sla = [],
  branches = [{ id: 5, name: "סניף חיפה", region: "north", size: "medium", gateway_online: true, points: 10 }],
  convertResponses = {},
}: {
  cards?: Insight[];
  sla?: SlaGroup[];
  branches?: BranchListItem[];
  convertResponses?: Record<number, "409" | { insight: Insight; work_order: { branch_id: number } }>;
} = {}) {
  apiFetchMock.mockImplementation((path: string, init?: RequestInit) => {
    if (path === "/api/insights") return Promise.resolve(makeListResponse(cards));
    if (path === "/api/insights/sla") return Promise.resolve(sla);
    if (path === "/api/branches") return Promise.resolve(branches);
    const convertMatch = path.match(/^\/api\/insights\/(\d+)\/convert$/);
    if (convertMatch && init?.method === "POST") {
      const id = Number(convertMatch[1]);
      const stub = convertResponses[id];
      if (stub === "409") return Promise.reject(new ApiError(409, "already_converted"));
      if (stub) return Promise.resolve(stub);
      return Promise.resolve({
        insight: { ...cards.find((c) => c.id === id)!, linked_work_order_id: 999 },
        work_order: { id: 999, branch_id: 5 },
      });
    }
    const dismissMatch = path.match(/^\/api\/insights\/(\d+)\/dismiss$/);
    if (dismissMatch && init?.method === "POST") {
      return Promise.resolve(cards.find((c) => c.id === Number(dismissMatch[1]))!);
    }
    return Promise.reject(new Error(`unexpected apiFetch path: ${path}`));
  });
}

async function flush(rounds = 4) {
  await act(async () => {
    for (let i = 0; i < rounds; i++) {
      await Promise.resolve();
    }
  });
}

function renderPage() {
  return render(
    <MemoryRouter>
      <InsightsPage />
    </MemoryRouter>,
  );
}

beforeEach(() => {
  vi.useFakeTimers();
  apiFetchMock.mockReset();
  authMock.user = { username: "arik", display_name: "אריק", role: "national_manager", region: null };
});

afterEach(() => {
  vi.useRealTimers();
});

test("weekly-summary hero shows actionable count + he-IL ₪ potential", async () => {
  mockApi({
    cards: [makeInsight({ id: 1, value_ils: 48900 }), makeInsight({ id: 2, value_ils: 15000 })],
  });
  renderPage();
  await flush();

  expect(screen.getByText("2 תובנות פעולה")).toBeInTheDocument();
  expect(screen.getByText(/פוטנציאל מצטבר ₪63,900/)).toBeInTheDocument();
});

test("card renders Hebrew category tag, title, body, and ₪-formatted value_ils", async () => {
  mockApi({ cards: [makeInsight({ id: 1, value_ils: 48900 })] });
  renderPage();
  await flush();

  const card = screen.getByTestId("insight-card-1");
  expect(within(card).getByText("מגמת צי")).toBeInTheDocument();
  expect(within(card).getByText("רעידות עולות ב-3 סניפים")).toBeInTheDocument();
  expect(within(card).getByText(/מדחסים ב-3 סניפים/)).toBeInTheDocument();
  expect(within(card).getByText("₪48,900")).toBeInTheDocument();
});

test("card with no value_ils renders value_label instead", async () => {
  mockApi({
    cards: [
      makeInsight({
        id: 1,
        category: "contractor_management",
        category_label_he: "ניהול קבלנים",
        value_ils: null,
        value_label: "70.0% עמידה ב-SLA",
      }),
    ],
  });
  renderPage();
  await flush();

  const card = screen.getByTestId("insight-card-1");
  expect(within(card).getByText("70.0% עמידה ב-SLA")).toBeInTheDocument();
});

test("empty card list shows the empty state", async () => {
  mockApi({ cards: [] });
  renderPage();
  await flush();

  expect(screen.getByText("אין תובנות פעולה כרגע")).toBeInTheDocument();
});

test("convert button is hidden for the executive role", async () => {
  authMock.user = { username: "dana", display_name: "דנה", role: "executive", region: null };
  mockApi({ cards: [makeInsight({ id: 1 })] });
  renderPage();
  await flush();

  const card = screen.getByTestId("insight-card-1");
  expect(within(card).queryByText("המר לעבודה")).not.toBeInTheDocument();
  expect(within(card).queryByText("התעלם")).not.toBeInTheDocument();
});

test("branch-scoped card: convert dialog opens with no branch/discipline picker, planned mode POST body", async () => {
  mockApi({ cards: [makeInsight({ id: 1, branch_id: 3, branch_name: "סניף תל אביב" })] });
  renderPage();
  await flush();

  const card = screen.getByTestId("insight-card-1");
  within(card).getByText("המר לעבודה").click();
  await flush();

  const dialog = within(card).getByRole("dialog", { name: "המרה לעבודה" });
  expect(within(dialog).queryByLabelText("בחר סניף")).not.toBeInTheDocument();

  within(dialog).getByText("המר").click();
  await flush();

  const convertCall = apiFetchMock.mock.calls.find(([path]) => path === "/api/insights/1/convert");
  expect(convertCall).toBeDefined();
  const body = JSON.parse((convertCall![1] as RequestInit).body as string);
  expect(body).toEqual({ mode: "planned" });
});

test("convert dialog: service_call mode sends mode=service_call in the POST body", async () => {
  mockApi({ cards: [makeInsight({ id: 1, branch_id: 3, branch_name: "סניף תל אביב" })] });
  renderPage();
  await flush();

  const card = screen.getByTestId("insight-card-1");
  within(card).getByText("המר לעבודה").click();
  await flush();
  const dialog = within(card).getByRole("dialog", { name: "המרה לעבודה" });
  within(dialog).getByText("קריאת שירות").click();
  await flush();
  within(dialog).getByText("המר").click();
  await flush();

  const convertCall = apiFetchMock.mock.calls.find(([path]) => path === "/api/insights/1/convert");
  const body = JSON.parse((convertCall![1] as RequestInit).body as string);
  expect(body).toEqual({ mode: "service_call" });
});

test("fleet-wide card requires a branch pick — no POST fires without one", async () => {
  mockApi({ cards: [makeInsight({ id: 1, branch_id: null })] });
  renderPage();
  await flush();

  const card = screen.getByTestId("insight-card-1");
  within(card).getByText("המר לעבודה").click();
  await flush();
  const dialog = within(card).getByRole("dialog", { name: "המרה לעבודה" });

  // Submit is disabled until a branch is chosen.
  const submitBtn = within(dialog).getByText("המר") as HTMLButtonElement;
  expect(submitBtn).toBeDisabled();
  submitBtn.click();
  await flush();
  expect(apiFetchMock.mock.calls.some(([path]) => path === "/api/insights/1/convert")).toBe(false);

  const select = within(dialog).getByLabelText("בחר סניף") as HTMLSelectElement;
  select.value = "5";
  select.dispatchEvent(new Event("change", { bubbles: true }));
  await flush();

  expect(submitBtn).not.toBeDisabled();
  submitBtn.click();
  await flush();

  const convertCall = apiFetchMock.mock.calls.find(([path]) => path === "/api/insights/1/convert");
  expect(convertCall).toBeDefined();
  const body = JSON.parse((convertCall![1] as RequestInit).body as string);
  expect(body).toEqual({ mode: "planned", branch_id: 5 });
});

test("category requiring a discipline shows the picker and includes it in the POST body", async () => {
  mockApi({
    cards: [
      makeInsight({
        id: 1,
        category: "budget_forecast",
        category_label_he: "חיזוי תקציב",
        branch_id: null,
      }),
    ],
  });
  renderPage();
  await flush();

  const card = screen.getByTestId("insight-card-1");
  within(card).getByText("המר לעבודה").click();
  await flush();
  const dialog = within(card).getByRole("dialog", { name: "המרה לעבודה" });

  const branchSelect = within(dialog).getByLabelText("בחר סניף") as HTMLSelectElement;
  branchSelect.value = "5";
  branchSelect.dispatchEvent(new Event("change", { bubbles: true }));

  const disciplineSelect = within(dialog).getByLabelText("תחום") as HTMLSelectElement;
  disciplineSelect.value = "electrical";
  disciplineSelect.dispatchEvent(new Event("change", { bubbles: true }));
  await flush();

  within(dialog).getByText("המר").click();
  await flush();

  const convertCall = apiFetchMock.mock.calls.find(([path]) => path === "/api/insights/1/convert");
  const body = JSON.parse((convertCall![1] as RequestInit).body as string);
  expect(body).toEqual({ mode: "planned", branch_id: 5, discipline: "electrical" });
});

test("successful convert shows the linked state and a link to the branch work plan", async () => {
  mockApi({ cards: [makeInsight({ id: 1, branch_id: 3 })] });
  renderPage();
  await flush();

  const card = screen.getByTestId("insight-card-1");
  within(card).getByText("המר לעבודה").click();
  await flush();
  const dialog = within(card).getByRole("dialog", { name: "המרה לעבודה" });
  within(dialog).getByText("המר").click();
  await flush();

  expect(within(card).getByText(/הומר לעבודה/)).toBeInTheDocument();
  const link = within(card).getByText("לתוכנית העבודה") as HTMLAnchorElement;
  expect(link.getAttribute("href")).toBe("/branch?id=3");
  expect(within(card).queryByText("המר לעבודה")).not.toBeInTheDocument();
});

test("fleet-wide card: successful convert links to the branch resolved from the convert response", async () => {
  mockApi({
    cards: [makeInsight({ id: 1, branch_id: null })],
    convertResponses: {
      1: { insight: makeInsight({ id: 1, branch_id: null, linked_work_order_id: 999 }), work_order: { branch_id: 5 } },
    },
  });
  renderPage();
  await flush();

  const card = screen.getByTestId("insight-card-1");
  within(card).getByText("המר לעבודה").click();
  await flush();
  const dialog = within(card).getByRole("dialog", { name: "המרה לעבודה" });
  const select = within(dialog).getByLabelText("בחר סניף") as HTMLSelectElement;
  select.value = "5";
  select.dispatchEvent(new Event("change", { bubbles: true }));
  await flush();
  within(dialog).getByText("המר").click();
  await flush();

  const link = within(card).getByText("לתוכנית העבודה") as HTMLAnchorElement;
  expect(link.getAttribute("href")).toBe("/branch?id=5");
});

test("reload survival: a fleet-wide card already linked from a prior session (no in-session convert) links via linked_branch_id", async () => {
  mockApi({
    cards: [
      makeInsight({ id: 1, branch_id: null, linked_work_order_id: 999, linked_branch_id: 5 }),
    ],
  });
  renderPage();
  await flush();

  const card = screen.getByTestId("insight-card-1");
  expect(within(card).getByText(/הומר לעבודה/)).toBeInTheDocument();
  const link = within(card).getByText("לתוכנית העבודה") as HTMLAnchorElement;
  expect(link.getAttribute("href")).toBe("/branch?id=5");
});

test("409 already-converted response shows an inline כבר הומר message", async () => {
  mockApi({ cards: [makeInsight({ id: 1, branch_id: 3 })], convertResponses: { 1: "409" } });
  renderPage();
  await flush();

  const card = screen.getByTestId("insight-card-1");
  within(card).getByText("המר לעבודה").click();
  await flush();
  const dialog = within(card).getByRole("dialog", { name: "המרה לעבודה" });
  within(dialog).getByText("המר").click();
  await flush();

  expect(within(card).getByText("כבר הומר")).toBeInTheDocument();
});

test("energy card renders a figures breakdown: branch count, kWh, and a named top branch", async () => {
  mockApi({
    cards: [
      makeInsight({
        id: 1,
        category: "energy",
        category_label_he: "אנרגיה",
        figures: {
          count: 2,
          total_off_hours_excess_kwh: 123.4,
          tariff_ils_per_kwh: 0.55,
          off_hours_excess_kwh_by_branch: { "5": 80.2, "7": 43.2 },
        },
      }),
    ],
    branches: [
      { id: 5, name: "סניף חיפה", region: "north", size: "medium", gateway_online: true, points: 10 },
      { id: 7, name: "סניף עכו", region: "north", size: "small", gateway_online: true, points: 8 },
    ],
  });
  renderPage();
  await flush();

  const fig = screen.getByTestId("insight-figures-1");
  expect(within(fig).getByText(/2 סניפים/)).toBeInTheDocument();
  expect(within(fig).getByText(/קוט"ש עודף/)).toBeInTheDocument();
  // Top branch by kWh (80.2) resolved to its Hebrew name via the branches prop.
  expect(within(fig).getByText("סניף חיפה")).toBeInTheDocument();
});

test("fleet_trend card renders a figures breakdown from count/per_unit_ils", async () => {
  mockApi({ cards: [makeInsight({ id: 1, figures: { count: 3, per_unit_ils: 16300 } })] });
  renderPage();
  await flush();

  const fig = screen.getByTestId("insight-figures-1");
  expect(within(fig).getByText("3 סניפים · ₪16,300 ליחידה")).toBeInTheDocument();
});

test("card with empty figures renders no breakdown block and does not crash", async () => {
  mockApi({
    cards: [makeInsight({ id: 1, category: "energy", category_label_he: "אנרגיה", figures: {} })],
  });
  renderPage();
  await flush();

  expect(screen.getByTestId("insight-card-1")).toBeInTheDocument();
  expect(screen.queryByTestId("insight-figures-1")).not.toBeInTheDocument();
});

test("card with malformed/undefined figures values renders defensively without crashing", async () => {
  mockApi({
    cards: [
      makeInsight({
        id: 1,
        category: "energy",
        category_label_he: "אנרגיה",
        // count is a wrong type; the whole map key is missing — every read must degrade to nothing.
        figures: { count: "oops" } as unknown as Record<string, unknown>,
      }),
    ],
  });
  renderPage();
  await flush();

  expect(screen.getByTestId("insight-card-1")).toBeInTheDocument();
  expect(screen.queryByTestId("insight-figures-1")).not.toBeInTheDocument();
});

test("generated_at renders a 'נוצר לפני' relative-time badge on the card", async () => {
  const oneHourAgo = new Date(Date.now() - 3_600_000).toISOString();
  mockApi({ cards: [makeInsight({ id: 1, generated_at: oneHourAgo })] });
  renderPage();
  await flush();

  const card = screen.getByTestId("insight-card-1");
  expect(within(card).getByText(/נוצר לפני/)).toBeInTheDocument();
});

test("hero category strip counts loaded cards by Hebrew category label, first-seen order", async () => {
  mockApi({
    cards: [
      makeInsight({ id: 1, category: "fleet_trend", category_label_he: "מגמת צי" }),
      makeInsight({ id: 2, category: "fleet_trend", category_label_he: "מגמת צי" }),
      makeInsight({ id: 3, category: "contractor_management", category_label_he: "ניהול קבלנים" }),
      makeInsight({ id: 4, category: "energy", category_label_he: "אנרגיה" }),
    ],
  });
  renderPage();
  await flush();

  const strip = screen.getByTestId("insights-category-strip");
  expect(strip).toHaveTextContent("2 מגמת צי · 1 ניהול קבלנים · 1 אנרגיה");
});

test("dismiss removes the card from the grid", async () => {
  mockApi({ cards: [makeInsight({ id: 1 }), makeInsight({ id: 2 })] });
  renderPage();
  await flush();

  expect(screen.getByTestId("insight-card-1")).toBeInTheDocument();
  const card1 = screen.getByTestId("insight-card-1");
  within(card1).getByText("התעלם").click();
  await flush();

  expect(screen.queryByTestId("insight-card-1")).not.toBeInTheDocument();
  expect(screen.getByTestId("insight-card-2")).toBeInTheDocument();
});
