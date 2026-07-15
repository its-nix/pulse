import { render, screen } from "@testing-library/react";
import { expect, test } from "vitest";
import type { EnergyOverview } from "../api/types";
import EnergyKpiRow from "./EnergyKpiRow";

function overview(overrides: Partial<EnergyOverview> = {}): EnergyOverview {
  return {
    today_kwh: 1234.5,
    vs_yesterday_pct: -3.2,
    ytd_savings_ils: 48000,
    pct_vs_baseline: 6.7,
    waste_branch_count: 4,
    waste_branches: [],
    correction_potential_ils_year: 15800,
    ...overrides,
  };
}

test("today_kwh is he-IL formatted with kWh suffix", () => {
  render(<EnergyKpiRow overview={overview({ today_kwh: 1234.5 })} />);
  expect(screen.getByText("1,235 kWh")).toBeInTheDocument();
});

test("negative vs_yesterday_pct (less energy — good) renders a green down arrow", () => {
  render(<EnergyKpiRow overview={overview({ vs_yesterday_pct: -3.2 })} />);
  const el = screen.getByText(/▼ 3.2% לעומת אתמול/);
  expect(el.className).toMatch(/text-emerald-700/);
});

test("positive vs_yesterday_pct (more energy — bad) renders a red up arrow", () => {
  render(<EnergyKpiRow overview={overview({ vs_yesterday_pct: 3.2 })} />);
  const el = screen.getByText(/▲ 3.2% לעומת אתמול/);
  expect(el.className).toMatch(/text-red-600/);
});

test("zero vs_yesterday_pct renders a neutral dash", () => {
  render(<EnergyKpiRow overview={overview({ vs_yesterday_pct: 0 })} />);
  expect(screen.getByText(/– 0% לעומת אתמול/)).toBeInTheDocument();
});

test("YTD savings render as a prominent ₪ hero labelled 'נחסך עד כה', with pct_vs_baseline", () => {
  render(<EnergyKpiRow overview={overview({ ytd_savings_ils: 48000, pct_vs_baseline: 6.7 })} />);
  expect(screen.getByText("נחסך עד כה")).toBeInTheDocument();
  const hero = screen.getByText("₪48,000");
  expect(hero).toBeInTheDocument();
  // The saved figure is the headline number — rendered large.
  expect(hero.className).toMatch(/text-4xl|text-5xl/);
  expect(screen.getByText(/6.7% מהבסיס/)).toBeInTheDocument();
});

test("waste_branch_count is emphasized orange when > 0, neutral when 0", () => {
  const { rerender } = render(<EnergyKpiRow overview={overview({ waste_branch_count: 4 })} />);
  expect(screen.getByText("4").className).toMatch(/text-orange-600/);

  rerender(<EnergyKpiRow overview={overview({ waste_branch_count: 0 })} />);
  expect(screen.getByText("0").className).not.toMatch(/text-orange-600/);
});

test("correction_potential_ils_year renders as ₪X/שנה", () => {
  render(<EnergyKpiRow overview={overview({ correction_potential_ils_year: 15800 })} />);
  expect(screen.getByText("₪15,800/שנה")).toBeInTheDocument();
});

test("zero overview renders zeros without crashing", () => {
  render(
    <EnergyKpiRow
      overview={overview({
        today_kwh: 0,
        vs_yesterday_pct: 0,
        ytd_savings_ils: 0,
        pct_vs_baseline: 0,
        waste_branch_count: 0,
        correction_potential_ils_year: 0,
      })}
    />,
  );
  expect(screen.getByText("0 kWh")).toBeInTheDocument();
  expect(screen.getByText("₪0")).toBeInTheDocument();
  expect(screen.getByText("₪0/שנה")).toBeInTheDocument();
});
