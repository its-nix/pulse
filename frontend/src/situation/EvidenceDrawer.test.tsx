import { act, fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";
import type { BranchCharts } from "../api/types";
import EvidenceDrawer from "./EvidenceDrawer";

// jsdom has no canvas support (see branch.test.tsx's identical rationale) — stub the three chart
// components this drawer can mount so the test only asserts "the mapped chart mounted", not its
// internal rendering (that's options.test.ts's job).
vi.mock("../branch/charts/VibrationChart", () => ({
  default: () => <div data-testid="vibration-chart-stub" />,
}));
vi.mock("../branch/charts/PhaseBalanceChart", () => ({
  default: () => <div data-testid="phase-balance-chart-stub" />,
}));
vi.mock("../branch/charts/UpsImpedanceChart", () => ({
  default: () => <div data-testid="ups-impedance-chart-stub" />,
}));

const apiFetchMock = vi.hoisted(() => vi.fn());
vi.mock("../api/client", () => ({
  apiFetch: apiFetchMock,
}));

function makeCharts(overrides: Partial<BranchCharts> = {}): BranchCharts {
  return { vibration: [], ups_impedance: [], phase_balance: null, ...overrides };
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

test("electrical system mounts PhaseBalanceChart (not LiveCurrentChart)", async () => {
  apiFetchMock.mockResolvedValue(makeCharts());
  render(<EvidenceDrawer evidence={{ branch_id: 5, system: "electrical" }} onClose={vi.fn()} />);

  expect(await screen.findByTestId("phase-balance-chart-stub")).toBeInTheDocument();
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
