import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { BranchTileOut } from "../api/types";
import BranchPicker from "./BranchPicker";

const BRANCHES: BranchTileOut[] = [
  { branch_id: 5, name: "רחובות ב'", region: "מרכז", score: 71, band: "orange" },
  { branch_id: 2, name: "אילת", region: "שפלה ודרום", score: 96, band: "green" },
];

describe("BranchPicker", () => {
  it("renders nothing when there are no branches", () => {
    const { container } = render(
      <BranchPicker branches={[]} currentBranchId={null} onDrill={vi.fn()} />,
    );
    expect(container).toBeEmptyDOMElement();
  });

  it("lists the branches sorted by Hebrew name", () => {
    render(<BranchPicker branches={BRANCHES} currentBranchId={null} onDrill={vi.fn()} />);
    const options = screen.getAllByRole("option").map((o) => o.textContent);
    // placeholder first, then א(ילת) before ר(חובות)
    expect(options).toEqual(["בחר סניף…", "אילת", "רחובות ב'"]);
  });

  it("drills into the picked branch scope on select", () => {
    const onDrill = vi.fn();
    render(<BranchPicker branches={BRANCHES} currentBranchId={null} onDrill={onDrill} />);
    fireEvent.change(screen.getByLabelText("מעבר לסניף"), { target: { value: "5" } });
    expect(onDrill).toHaveBeenCalledWith("branch:5");
  });
});
