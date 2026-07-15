import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { AlertItem } from "../api/types";
import AlertsBell from "./AlertsBell";

const apiFetchMock = vi.hoisted(() => vi.fn());
vi.mock("../api/client", () => ({
  apiFetch: apiFetchMock,
}));

let seq = 0;
function makeAlert(overrides: Partial<AlertItem> = {}): AlertItem {
  seq += 1;
  return {
    id: seq,
    branch_id: 1,
    branch_name: "סניף חיפה",
    title: `התראה ${seq}`,
    severity: "critical",
    status: "open",
    explanation: null,
    recommended_action: null,
    repeat_count: 1,
    opened_at: "2026-07-10T12:00:00Z",
    last_seen_at: "2026-07-10T12:00:00Z",
    acknowledged_at: null,
    equipment_label: "מדחס 1",
    system: "hvac",
    is_new: true,
    ...overrides,
  };
}

function LocationProbe() {
  const location = useLocation();
  return <div data-testid="location">{location.pathname + location.search}</div>;
}

function renderBell(alertsCount = 0) {
  return render(
    <MemoryRouter initialEntries={["/"]}>
      <LocationProbe />
      <div data-testid="outside">outside</div>
      <Routes>
        <Route path="*" element={<AlertsBell alertsCount={alertsCount} />} />
      </Routes>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  seq = 0;
  apiFetchMock.mockReset();
});

afterEach(() => {
  vi.restoreAllMocks();
});

test("renders the bell button with the live count badge", () => {
  renderBell(3);
  expect(screen.getByRole("button", { name: "התראות" })).toBeInTheDocument();
  expect(screen.getByTestId("alerts-bell-badge").textContent).toBe("3");
});

test("no badge when the count is zero", () => {
  renderBell(0);
  expect(screen.queryByTestId("alerts-bell-badge")).not.toBeInTheDocument();
});

test("caps the badge at 99+", () => {
  renderBell(150);
  expect(screen.getByTestId("alerts-bell-badge").textContent).toBe("99+");
});

test("clicking the bell opens the panel and fetches the open-alerts list", async () => {
  apiFetchMock.mockResolvedValue({
    items: [
      makeAlert({
        branch_name: "סניף תל אביב",
        title: "עליית רעידות במדחס",
        severity: "warning",
        recommended_action: "לתאם ביקורת טכנאי",
      }),
    ],
    total: 1,
  });
  renderBell(1);

  fireEvent.click(screen.getByRole("button", { name: "התראות" }));

  expect(apiFetchMock).toHaveBeenCalledWith("/api/alerts?filter=open");
  const dialog = await screen.findByRole("dialog");
  expect(within(dialog).getByText("סניף תל אביב")).toBeInTheDocument();
  expect(within(dialog).getByText("עליית רעידות במדחס")).toBeInTheDocument();
  expect(within(dialog).getByText("לתאם ביקורת טכנאי")).toBeInTheDocument();
});

test("clicking a row navigates to that branch's situation scope and closes the panel", async () => {
  apiFetchMock.mockResolvedValue({
    items: [makeAlert({ branch_id: 9, title: "לחץ מפוח נמוך" })],
    total: 1,
  });
  renderBell(1);

  fireEvent.click(screen.getByRole("button", { name: "התראות" }));
  const row = await screen.findByText("לחץ מפוח נמוך");
  fireEvent.click(row);

  expect(screen.getByTestId("location").textContent).toBe(
    `/situation?scope=${encodeURIComponent("branch:9")}`,
  );
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
});

test("empty open-alerts list shows the empty state", async () => {
  apiFetchMock.mockResolvedValue({ items: [], total: 0 });
  renderBell(0);

  fireEvent.click(screen.getByRole("button", { name: "התראות" }));
  expect(await screen.findByText("אין התראות פתוחות")).toBeInTheDocument();
});

test("Escape closes the panel", async () => {
  apiFetchMock.mockResolvedValue({ items: [makeAlert()], total: 1 });
  renderBell(1);

  fireEvent.click(screen.getByRole("button", { name: "התראות" }));
  await screen.findByRole("dialog");

  fireEvent.keyDown(window, { key: "Escape" });
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
});

test("an outside click closes the panel", async () => {
  apiFetchMock.mockResolvedValue({ items: [makeAlert()], total: 1 });
  renderBell(1);

  fireEvent.click(screen.getByRole("button", { name: "התראות" }));
  await screen.findByRole("dialog");

  fireEvent.mouseDown(screen.getByTestId("outside"));
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
});

test("shows a count when the backlog exceeds the rendered cap", async () => {
  const items = Array.from({ length: 30 }, () => makeAlert());
  apiFetchMock.mockResolvedValue({ items, total: 42 });
  renderBell(42);

  fireEvent.click(screen.getByRole("button", { name: "התראות" }));
  await screen.findByRole("dialog");
  expect(screen.getByText("מוצגות 30 מתוך 42")).toBeInTheDocument();
});
