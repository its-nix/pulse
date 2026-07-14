import { act, fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";
import type { BranchCharts, BranchPoint, BranchSummary } from "../api/types";
import EvidenceDrawer from "./EvidenceDrawer";

// jsdom has no canvas support (see branch.test.tsx's identical rationale) — stub the four chart
// components this drawer can mount so the test only asserts "the mapped chart(s) mounted", not
// their internal rendering (that's options.test.ts's job). LiveCurrentChart itself owns an
// EChart + a WebSocket (useLiveTelemetry) — stubbing the component (not just EChart) keeps this a
// pure render test with no socket in play.
vi.mock("../branch/charts/VibrationChart", () => ({
  default: () => <div data-testid="vibration-chart-stub" />,
}));
vi.mock("../branch/charts/PhaseBalanceChart", () => ({
  default: () => <div data-testid="phase-balance-chart-stub" />,
}));
vi.mock("../branch/charts/UpsImpedanceChart", () => ({
  default: () => <div data-testid="ups-impedance-chart-stub" />,
}));
vi.mock("../branch/charts/LiveCurrentChart", () => ({
  default: ({ branchId }: { branchId: number }) => (
    <div data-testid="live-current-chart-stub">{branchId}</div>
  ),
}));

const apiFetchMock = vi.hoisted(() => vi.fn());
vi.mock("../api/client", () => ({
  apiFetch: apiFetchMock,
}));

function makeCharts(overrides: Partial<BranchCharts> = {}): BranchCharts {
  return { vibration: [], ups_impedance: [], phase_balance: null, ...overrides };
}

function makePoints(): BranchPoint[] {
  return [
    { id: 1, parameter: "phase_load_l1", unit: "A", nominal: 40, equipment_label: "לוח ראשי", system: "electrical" },
    { id: 2, parameter: "phase_load_l2", unit: "A", nominal: 40, equipment_label: "לוח ראשי", system: "electrical" },
    { id: 3, parameter: "phase_load_l3", unit: "A", nominal: 40, equipment_label: "לוח ראשי", system: "electrical" },
    { id: 4, parameter: "vibration_rms", unit: "mm/s", nominal: 2, equipment_label: "מדחס 1", system: "hvac" },
  ];
}

function makeSummary(overrides: Partial<BranchSummary> = {}): BranchSummary {
  return {
    branch: { id: 5, name: "סניף חיפה", region: "צפון", size: "medium", gateway_online: true, address: "" },
    health: {
      score: 90,
      band: "green",
      systems: {
        hvac: { score: 90, band: "green", open_critical: 0, open_warning: 0, open_trend: 0 },
        electrical: { score: 90, band: "green", open_critical: 0, open_warning: 0, open_trend: 0 },
        ups: { score: 90, band: "green", open_critical: 0, open_warning: 0, open_trend: 0 },
        environment: { score: 90, band: "green", open_critical: 0, open_warning: 0, open_trend: 0 },
      },
    },
    meta: { points: 10, phase_nominal_amps: 40, last_reading_ts: null },
    system_notes: {},
    ...overrides,
  };
}

/** Routes the three fetches EvidenceDrawer can issue for a given branch id (charts/points/summary). */
function mockElectricalApi({
  charts = makeCharts(),
  points = makePoints(),
  summary = makeSummary(),
}: {
  charts?: BranchCharts | "error";
  points?: BranchPoint[] | "error";
  summary?: BranchSummary | "error";
} = {}) {
  apiFetchMock.mockImplementation((path: string) => {
    if (/\/charts$/.test(path)) return charts === "error" ? Promise.reject(new Error("x")) : Promise.resolve(charts);
    if (/\/points$/.test(path)) return points === "error" ? Promise.reject(new Error("x")) : Promise.resolve(points);
    if (/\/summary$/.test(path)) return summary === "error" ? Promise.reject(new Error("x")) : Promise.resolve(summary);
    return Promise.reject(new Error(`unexpected apiFetch path: ${path}`));
  });
}

async function flush() {
  await act(async () => {
    await Promise.resolve();
    await Promise.resolve();
  });
}

beforeEach(() => {
  apiFetchMock.mockReset();
});

test("evidence null renders nothing", () => {
  const { container } = render(<EvidenceDrawer evidence={null} onClose={vi.fn()} />);
  expect(container).toBeEmptyDOMElement();
});

test("evidence non-null fetches the branch's charts once and mounts the mapped hvac chart", async () => {
  apiFetchMock.mockResolvedValue(makeCharts());
  render(<EvidenceDrawer evidence={{ branch_id: 5, system: "hvac" }} onClose={vi.fn()} />);

  expect(await screen.findByTestId("vibration-chart-stub")).toBeInTheDocument();
  expect(apiFetchMock).toHaveBeenCalledTimes(1);
  expect(apiFetchMock).toHaveBeenCalledWith("/api/branches/5/charts");
});

test("shows טוען… while the fetch is in flight", async () => {
  apiFetchMock.mockImplementation(() => new Promise(() => {})); // never resolves
  render(<EvidenceDrawer evidence={{ branch_id: 5, system: "hvac" }} onClose={vi.fn()} />);

  await flush();
  expect(screen.getByRole("status").textContent).toBe("טוען…");
});

test("electrical system mounts BOTH PhaseBalanceChart and LiveCurrentChart, sourced from /points and /summary", async () => {
  mockElectricalApi();
  render(<EvidenceDrawer evidence={{ branch_id: 5, system: "electrical" }} onClose={vi.fn()} />);

  expect(await screen.findByTestId("phase-balance-chart-stub")).toBeInTheDocument();
  expect(await screen.findByTestId("live-current-chart-stub")).toHaveTextContent("5");
  expect(apiFetchMock).toHaveBeenCalledWith("/api/branches/5/charts");
  expect(apiFetchMock).toHaveBeenCalledWith("/api/branches/5/points");
  expect(apiFetchMock).toHaveBeenCalledWith("/api/branches/5/summary");
});

test("electrical system degrades to PhaseBalanceChart alone if /points fails", async () => {
  mockElectricalApi({ points: "error" });
  render(<EvidenceDrawer evidence={{ branch_id: 5, system: "electrical" }} onClose={vi.fn()} />);

  expect(await screen.findByTestId("phase-balance-chart-stub")).toBeInTheDocument();
  await flush();
  expect(screen.queryByTestId("live-current-chart-stub")).not.toBeInTheDocument();
});

test("electrical system degrades to PhaseBalanceChart alone if /summary fails", async () => {
  mockElectricalApi({ summary: "error" });
  render(<EvidenceDrawer evidence={{ branch_id: 5, system: "electrical" }} onClose={vi.fn()} />);

  expect(await screen.findByTestId("phase-balance-chart-stub")).toBeInTheDocument();
  await flush();
  expect(screen.queryByTestId("live-current-chart-stub")).not.toBeInTheDocument();
});

test("non-electrical systems never issue /points or /summary fetches", async () => {
  mockElectricalApi();
  render(<EvidenceDrawer evidence={{ branch_id: 5, system: "hvac" }} onClose={vi.fn()} />);

  await screen.findByTestId("vibration-chart-stub");
  await flush();
  expect(apiFetchMock).toHaveBeenCalledTimes(1);
  expect(apiFetchMock).toHaveBeenCalledWith("/api/branches/5/charts");
});

test("ups system mounts UpsImpedanceChart", async () => {
  apiFetchMock.mockResolvedValue(makeCharts());
  render(<EvidenceDrawer evidence={{ branch_id: 5, system: "ups" }} onClose={vi.fn()} />);

  expect(await screen.findByTestId("ups-impedance-chart-stub")).toBeInTheDocument();
});

test("environment/unknown system shows the fallback message", async () => {
  apiFetchMock.mockResolvedValue(makeCharts());
  render(<EvidenceDrawer evidence={{ branch_id: 5, system: "environment" }} onClose={vi.fn()} />);

  expect(await screen.findByText("אין תרשים זמין למערכת זו")).toBeInTheDocument();
});

test("close button calls onClose", async () => {
  apiFetchMock.mockResolvedValue(makeCharts());
  const onClose = vi.fn();
  render(<EvidenceDrawer evidence={{ branch_id: 5, system: "hvac" }} onClose={onClose} />);
  await screen.findByTestId("vibration-chart-stub");

  fireEvent.click(screen.getByLabelText("סגור"));
  expect(onClose).toHaveBeenCalledTimes(1);
});

test("backdrop click calls onClose", async () => {
  apiFetchMock.mockResolvedValue(makeCharts());
  const onClose = vi.fn();
  render(<EvidenceDrawer evidence={{ branch_id: 5, system: "hvac" }} onClose={onClose} />);
  await screen.findByTestId("vibration-chart-stub");

  fireEvent.click(screen.getByTestId("evidence-backdrop"));
  expect(onClose).toHaveBeenCalledTimes(1);
});

test("changing evidence to a different branch refetches", async () => {
  apiFetchMock.mockResolvedValue(makeCharts());
  const { rerender } = render(<EvidenceDrawer evidence={{ branch_id: 5, system: "hvac" }} onClose={vi.fn()} />);
  await screen.findByTestId("vibration-chart-stub");

  rerender(<EvidenceDrawer evidence={{ branch_id: 9, system: "ups" }} onClose={vi.fn()} />);
  expect(await screen.findByTestId("ups-impedance-chart-stub")).toBeInTheDocument();
  expect(apiFetchMock).toHaveBeenCalledTimes(2);
  expect(apiFetchMock).toHaveBeenLastCalledWith("/api/branches/9/charts");
});
