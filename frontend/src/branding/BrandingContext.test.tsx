import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { BrandingProvider, DEFAULT_BRANDING, useBranding } from "./BrandingContext";

const PUBLIC_DEMO_BRANDING = {
  product_name: "Pulse",
  org_name: "בנק לדוגמה",
  partner_logo: false,
  data_notice: "כל הנתונים בהדגמה זו מדומים",
};

function Probe() {
  const { branding, ready } = useBranding();
  return <pre data-testid="probe">{JSON.stringify({ ready, ...branding })}</pre>;
}

function probe() {
  return JSON.parse(screen.getByTestId("probe").textContent ?? "{}");
}

afterEach(() => {
  vi.unstubAllGlobals();
  document.title = "";
});

test("without a provider (every existing screen test): the current branding, ready at once", () => {
  render(<Probe />);
  expect(probe()).toEqual({ ready: true, ...DEFAULT_BRANDING });
  expect(DEFAULT_BRANDING).toEqual({
    product_name: "בניין חכם",
    org_name: "בנק הפועלים",
    partner_logo: true,
    data_notice: "",
  });
});

test("reads /api/branding once and sets the page title from it", async () => {
  const fetchMock = vi.fn().mockResolvedValue(
    new Response(JSON.stringify(PUBLIC_DEMO_BRANDING), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    }),
  );
  vi.stubGlobal("fetch", fetchMock);
  render(
    <BrandingProvider>
      <Probe />
    </BrandingProvider>,
  );
  expect(probe().ready).toBe(false);
  await waitFor(() => expect(probe().ready).toBe(true));
  expect(probe()).toEqual({ ready: true, ...PUBLIC_DEMO_BRANDING });
  expect(fetchMock).toHaveBeenCalledTimes(1);
  expect(fetchMock.mock.calls[0][0]).toBe("/api/branding");
  expect(document.title).toBe("Pulse — בנק לדוגמה");
});

test("an older backend or a failed request falls back to the current branding", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ detail: "Not Found" }), {
        status: 404,
        headers: { "Content-Type": "application/json" },
      }),
    ),
  );
  render(
    <BrandingProvider>
      <Probe />
    </BrandingProvider>,
  );
  await waitFor(() => expect(probe().ready).toBe(true));
  expect(probe()).toEqual({ ready: true, ...DEFAULT_BRANDING });
  expect(document.title).toBe("בניין חכם — בנק הפועלים");
});

test("fields of the wrong type are ignored, field by field", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ product_name: "Pulse", partner_logo: "no", username: "x" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    ),
  );
  render(
    <BrandingProvider>
      <Probe />
    </BrandingProvider>,
  );
  await waitFor(() => expect(probe().ready).toBe(true));
  expect(probe()).toEqual({ ready: true, ...DEFAULT_BRANDING, product_name: "Pulse" });
});
