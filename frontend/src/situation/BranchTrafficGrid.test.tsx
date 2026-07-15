import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { BranchTileOut } from "../api/types";
import BranchTrafficGrid from "./BranchTrafficGrid";

const BRANCHES: BranchTileOut[] = [
  { branch_id: 2, name: "אילת", region: "שפלה ודרום", score: 96, band: "green" },
  { branch_id: 5, name: "רחובות ב'", region: "מרכז", score: 71, band: "orange" },
  { branch_id: 9, name: "חיפה ג'", region: "צפון", score: 55, band: "red" },
];

describe("BranchTrafficGrid", () => {
  it("renders nothing when empty", () => {
    const { container } = render(<BranchTrafficGrid branches={[]} onDrill={vi.fn()} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("shows all branches worst-first (red → orange → green) with the count", () => {
    render(<BranchTrafficGrid branches={BRANCHES} onDrill={vi.fn()} />);
    expect(screen.getByText("3 סניפים")).toBeInTheDocument();
    const names = screen.getAllByRole("button").map((b) => b.textContent);
    // red (חיפה) before orange (רחובות) before green (אילת)
    expect(names[0]).toContain("חיפה ג'");
    expect(names[1]).toContain("רחובות ב'");
    expect(names[2]).toContain("אילת");
  });

  it("drills into a branch scope on tile click", async () => {
    const onDrill = vi.fn();
    render(<BranchTrafficGrid branches={BRANCHES} onDrill={onDrill} />);
    await userEvent.click(screen.getByRole("button", { name: /חיפה ג'/ }));
    expect(onDrill).toHaveBeenCalledWith("branch:9");
  });
});
