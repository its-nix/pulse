import { act, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, test, vi } from "vitest";
import { AuthProvider } from "../auth/AuthContext";
import Header from "./Header";

function stubFetch(role = "national_manager") {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          username: "arik",
          display_name: "אריק — מנהל אחזקה ארצי",
          role,
          region: role === "national_manager" ? null : "צפון",
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    ),
  );
}

function renderHeader(initialEntries: string[] = ["/"], role = "national_manager") {
  stubFetch(role);
  return render(
    <MemoryRouter initialEntries={initialEntries}>
      <AuthProvider>
        <Header />
      </AuthProvider>
    </MemoryRouter>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

test("renders the verbatim title, subtitle and security badge", () => {
  renderHeader();
  expect(
    screen.getByText("אחזקה חזויה — סניפי בנק הפועלים"),
  ).toBeInTheDocument();
  expect(screen.getByText("A-Unite · v0.1")).toBeInTheDocument();
  expect(
    screen.getByText("רשת סלולרית נפרדת (APN פרטי) — מנותק מרשת הבנק"),
  ).toBeInTheDocument();
});

test("live clock renders HH:MM:SS and ticks every second", () => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date("2026-07-08T10:00:00.500Z"));
  renderHeader();

  const clock = screen.getByLabelText("שעון");
  expect(clock.textContent).toMatch(/^\d{2}:\d{2}:\d{2}$/);
  const before = clock.textContent;

  act(() => {
    vi.advanceTimersByTime(1000);
  });

  expect(clock.textContent).toMatch(/^\d{2}:\d{2}:\d{2}$/);
  expect(clock.textContent).not.toBe(before);
});

test("active tab underline follows the current route", () => {
  renderHeader(["/insights"]);
  const active = screen.getByRole("link", { name: "תובנות AI" });
  const inactive = screen.getByRole("link", { name: "תמונת מצב" });
  expect(active.className).toMatch(/border-red-600/);
  expect(inactive.className).not.toMatch(/border-red-600/);
});

// Plan 7 Task 5 (spec §4.7): the demo panel's header entry point is national-manager-only.
test("shows the demo panel link for a national manager, pointing at /demo", async () => {
  renderHeader();
  const link = await screen.findByRole("link", { name: "פאנל הדגמה" });
  expect(link.getAttribute("href")).toBe("/demo");
});

test("hides the demo panel link for every other role", async () => {
  renderHeader(["/"], "regional_manager");
  // Wait for the auth fetch to resolve (some other, always-present element) before asserting absence.
  await screen.findByText("אריק — מנהל אחזקה ארצי");
  expect(screen.queryByRole("link", { name: "פאנל הדגמה" })).not.toBeInTheDocument();
});

// Plan 11 Task 6: the allowlist admin screen's header entry point is national-manager-only too.
test("shows the allowlist admin link for a national manager, pointing at /admin/allowlist", async () => {
  renderHeader();
  const link = await screen.findByRole("link", { name: "ניהול הרשאות" });
  expect(link.getAttribute("href")).toBe("/admin/allowlist");
});

test("hides the allowlist admin link for every other role", async () => {
  renderHeader(["/"], "regional_manager");
  await screen.findByText("אריק — מנהל אחזקה ארצי");
  expect(screen.queryByRole("link", { name: "ניהול הרשאות" })).not.toBeInTheDocument();
});
