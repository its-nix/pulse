import { act, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, test, vi } from "vitest";
import type { AuditListOut } from "../api/types";
import AuditPage from "./AuditPage";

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

async function flush(rounds = 4) {
  await act(async () => {
    for (let i = 0; i < rounds; i++) await Promise.resolve();
  });
}

function page(overrides: Partial<AuditListOut> = {}): AuditListOut {
  return {
    entries: [
      {
        id: 42,
        ts: "2026-09-08T10:30:00Z",
        actor: "arik",
        action: "threshold.update",
        entity: "vibration_rms",
        details: { from: 6.5, to: 7.1 },
      },
      {
        id: 41,
        ts: "2026-09-08T09:00:00Z",
        actor: null,
        action: "alert.auto_close",
        entity: null,
        details: {},
      },
    ],
    total: 2,
    limit: 100,
    offset: 0,
    ...overrides,
  };
}

function mockApi(body: AuditListOut = page(), actions: string[] = ["alert.auto_close", "threshold.update"]) {
  apiFetchMock.mockImplementation((path: string) => {
    if (path.startsWith("/api/audit/actions")) return Promise.resolve(actions);
    return Promise.resolve(body);
  });
}

function renderPage() {
  return render(
    <MemoryRouter>
      <AuditPage />
    </MemoryRouter>,
  );
}

beforeEach(() => {
  apiFetchMock.mockReset();
  authMock.user = { username: "arik", display_name: "אריק", role: "national_manager", region: null };
});

test("renders the log newest-first with actor, action and details", async () => {
  mockApi();
  renderPage();
  await flush();

  expect(screen.getByTestId("audit-row-42")).toHaveTextContent("עדכון סף");
  expect(screen.getByTestId("audit-row-42")).toHaveTextContent("arik");
  expect(screen.getByTestId("audit-row-42")).toHaveTextContent("to=7.1");
});

test("a system-originated row is labelled as the system, not left blank", async () => {
  mockApi();
  renderPage();
  await flush();

  // "Nobody did this, the system did" is itself an audit answer.
  expect(screen.getByTestId("audit-row-41")).toHaveTextContent("מערכת");
});

test("says how many rows it is NOT showing", async () => {
  mockApi(page({ total: 4213 }));
  renderPage();
  await flush();

  // A truncated audit view that does not admit it is worse than no audit view.
  expect(screen.getByTestId("audit-count")).toHaveTextContent("4,213");
});

test("offers an export whose link carries the active filter", async () => {
  mockApi();
  renderPage();
  await flush();

  expect(screen.getByTestId("audit-export")).toHaveAttribute("href", "/api/audit/export.csv");

  fireEvent.change(screen.getByRole("combobox"), { target: { value: "threshold.update" } });
  await flush();

  // Exporting what you are looking at, not everything — the committee pack is filtered.
  expect(screen.getByTestId("audit-export")).toHaveAttribute(
    "href",
    "/api/audit/export.csv?action=threshold.update",
  );
});

test("an unrecognised action renders its raw key rather than disappearing", async () => {
  mockApi(
    page({
      entries: [
        { id: 7, ts: "2026-09-08T10:00:00Z", actor: "x", action: "brand.new.action", entity: null, details: {} },
      ],
      total: 1,
    }),
  );
  renderPage();
  await flush();

  // A log that silently drops rows it does not recognise is the kind nobody should trust.
  expect(screen.getByTestId("audit-row-7")).toHaveTextContent("brand.new.action");
});

test("a non-national role is refused, matching the API's own gate", async () => {
  authMock.user = { username: "dana", display_name: "דנה", role: "regional_manager", region: "צפון" };
  mockApi();
  renderPage();
  await flush();

  expect(screen.getByText(/אין לך הרשאה/)).toBeInTheDocument();
  expect(apiFetchMock).not.toHaveBeenCalled();
});

test("surfaces a load failure instead of rendering an empty log", async () => {
  apiFetchMock.mockRejectedValue(new Error("boom"));
  renderPage();
  await flush();

  // An empty audit table and a broken one must not look the same.
  expect(screen.getByText(/שגיאה בטעינת יומן הביקורת/)).toBeInTheDocument();
});
