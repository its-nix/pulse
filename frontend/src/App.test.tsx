import { render, screen, waitFor } from "@testing-library/react";
import { vi } from "vitest";
import App from "./App";

test("renders the Hebrew app title", async () => {
  // App mounts AuthProvider, which calls GET /api/me — mock as unauthenticated.
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ detail: "not_authenticated" }), {
        status: 401,
        headers: { "Content-Type": "application/json" },
      }),
    ),
  );
  render(<App />);
  await waitFor(() =>
    expect(screen.getByText(/אחזקה חזויה/)).toBeInTheDocument(),
  );
});

test("document direction is RTL", () => {
  expect(document.documentElement.getAttribute("dir")).toBe("rtl");
});
