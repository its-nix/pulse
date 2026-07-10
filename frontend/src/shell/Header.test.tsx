import { act, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, test, vi } from "vitest";
import { AuthProvider } from "../auth/AuthContext";
import Header from "./Header";

function stubFetch() {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          username: "arik",
          display_name: "אריק — מנהל אחזקה ארצי",
          role: "national_manager",
          region: null,
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    ),
  );
}

function renderHeader(initialEntries: string[] = ["/"]) {
  stubFetch();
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
  renderHeader(["/branch"]);
  const active = screen.getByRole("link", { name: "מסך סניף" });
  const inactive = screen.getByRole("link", { name: "תמונת מצב" });
  expect(active.className).toMatch(/border-red-600/);
  expect(inactive.className).not.toMatch(/border-red-600/);
});
